"""Short InnoDB transactions for group holds, release and expiry."""
import asyncio
import logging
import random
import time
from datetime import UTC, timedelta
from threading import Event as ThreadEvent
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text, update
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from .auth import digest, rate_limit, require_roles
from .database import engine
from .live import publish
from .models import Event, EventSeat, RequestKey, Reservation, ReservationItem, Seat, User

router = APIRouter(prefix="/api/reservations", tags=["reservations"])
WINDOW = timedelta(minutes=5)
FEE = 10000
log = logging.getLogger(__name__)
_new_hold = ThreadEvent()


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    event_seat_ids: list[Annotated[int, Field(strict=True, gt=0, le=2**63-1)]] = Field(
        min_length=1, max_length=100)


def customer_id(user: User = Depends(require_roles("CUSTOMER"))):
    return user.id


Customer = Annotated[int, Depends(customer_id)]


def clock(db):
    return db.scalar(text("SELECT UTC_TIMESTAMP(6)"))


def transaction(action):
    for attempt in range(4):
        try:
            with Session(engine) as db, db.begin():
                result = action(db)
                updates = db.info.get("updates", {})
        except OperationalError as exc:
            if exc.orig.args[0] not in (1205, 1213):
                raise
            if attempt == 3:
                raise HTTPException(503, "RETRY_LATER") from exc
            time.sleep(random.uniform(0.01, 0.04) * (2 ** attempt))
            continue
        # The transaction has committed. Delivery must never retry the write.
        for code, changes in updates.items():
            try:
                publish(code, changes)
            except Exception:
                log.exception("Seat update failed for %s", code)
        return result


def record_change(db, code, seat_id, status, version):
    changes = db.info.setdefault("updates", {}).setdefault(code, [])
    changes.append(dict(id=seat_id, status=status, version=version))


def lock_seats(db, event_id, ids):
    rows = []
    for seat_id in sorted(ids):
        row = db.scalar(select(EventSeat).where(
            EventSeat.id == seat_id, EventSeat.event_id == event_id).with_for_update())
        if row is None:
            raise HTTPException(422, "INVALID_SELECTION")
        rows.append(row)
    return rows


def describe(db, event, hold, timestamp):
    seats = db.execute(select(ReservationItem, Seat).join(
        EventSeat, EventSeat.id == ReservationItem.event_seat_id
    ).join(Seat, Seat.id == EventSeat.seat_id).where(
        ReservationItem.reservation_id == hold.id
    ).order_by(ReservationItem.event_seat_id)).all()
    return dict(id=hold.public_code, event_id=event.public_code, status=hold.status,
                seats=[s.row_label + str(s.seat_number) for _, s in seats],
                event_seat_ids=[item.event_seat_id for item, _ in seats],
                items=[dict(section=s.section, label=s.row_label + str(s.seat_number),
                            price_paise=item.locked_price_paise) for item, s in seats],
                server_time=timestamp.replace(tzinfo=UTC), expires_at=hold.expires_at.replace(tzinfo=UTC),
                subtotal_paise=hold.total_paise - hold.fee_paise, fee_paise=hold.fee_paise,
                total_paise=hold.total_paise, currency="INR")


def lock_hold(db, code, owner=None, release=False):
    # The event and item identities never change. Recheck mutable state under locks.
    lookup = select(Reservation.event_id).where(Reservation.public_code == code)
    if owner is not None:
        lookup = lookup.where(Reservation.customer_id == owner)
    event_id = db.scalar(lookup)
    if event_id is None:
        raise HTTPException(404, "HOLD_NOT_FOUND")
    event = db.scalar(select(Event).where(Event.id == event_id).with_for_update(read=True))
    hold = db.scalar(select(Reservation).where(Reservation.public_code == code).with_for_update())
    rows = []
    if hold.status == "ACTIVE":
        ids = db.scalars(select(ReservationItem.event_seat_id).where(
            ReservationItem.reservation_id == hold.id)).all()
        rows = lock_seats(db, event_id, ids)
        timestamp = clock(db)
        if timestamp >= hold.expires_at or release:
            for row in rows:
                if row.status == "RESERVED" and row.reservation_id == hold.id:
                    row.status = "AVAILABLE"
                    row.reservation_id = row.reserved_until = None
                    row.version += 1
                    record_change(db, event.public_code, row.id, row.status, row.version)
            hold.status = "EXPIRED" if timestamp >= hold.expires_at else "RELEASED"
    else:
        timestamp = clock(db)
    return event, hold, rows, timestamp


def inspect_hold(db, code, owner=None, release=False):
    event, hold, _, timestamp = lock_hold(db, code, owner, release)
    if owner is not None:
        return describe(db, event, hold, timestamp)


def expire_batch():
    with Session(engine) as db:
        codes = db.scalars(select(Reservation.public_code).where(
            Reservation.status == "ACTIVE", Reservation.expires_at <= text("UTC_TIMESTAMP(6)")
        ).order_by(Reservation.expires_at).limit(100)).all()
        pending = bool(codes) or db.scalar(select(Reservation.id).where(
            Reservation.status == "ACTIVE").limit(1)) is not None
    for code in codes:
        transaction(lambda session: inspect_hold(session, code))
    return pending


async def expiry_worker():
    # One API process owns all holds. Recover existing holds on startup, then
    # skip database traffic while idle so the demo can sleep between visits.
    pending = True
    while True:
        if pending or _new_hold.is_set():
            _new_hold.clear()
            try:
                pending = await asyncio.to_thread(expire_batch)
            except Exception:
                pending = True
                log.exception("Unable to process expired reservations")
        await asyncio.sleep(5)


class ExpiredGroups(Exception):
    pass


def claim_key(db, owner, operation, key, fingerprint):
    identity = dict(user_id=owner, operation=operation, key=key)
    claim = insert(RequestKey).values(**identity, payload_digest=fingerprint)
    db.execute(claim.on_duplicate_key_update(id=RequestKey.id))
    record = db.scalar(select(RequestKey).filter_by(**identity).with_for_update())
    if record.payload_digest != fingerprint:
        raise HTTPException(409, "KEY_REUSED")
    return record


def reserve(db, owner, code, ids, key):
    fingerprint = digest(code + ":" + ",".join(map(str, ids)))
    record = claim_key(db, owner, "HOLD", key, fingerprint)
    if record.result_reference:
        return inspect_hold(db, record.result_reference, owner)

    event = db.scalar(select(Event).where(Event.public_code == code).with_for_update(read=True))
    if not event or event.status != "PUBLISHED":
        raise HTTPException(404, "EVENT_NOT_FOUND")
    if clock(db) + WINDOW > event.sales_close_at:
        raise HTTPException(409, "SALES_CLOSED")
    rows = lock_seats(db, event.id, ids)
    timestamp = clock(db)
    if timestamp + WINDOW > event.sales_close_at:
        raise HTTPException(409, "SALES_CLOSED")
    expired = {r.reservation_id for r in rows if r.status == "RESERVED" and r.reserved_until <= timestamp}
    if expired:
        codes = db.scalars(select(Reservation.public_code).where(Reservation.id.in_(expired))).all()
        raise ExpiredGroups(codes)
    conflicts = [r for r in rows if r.status != "AVAILABLE"]
    if conflicts:
        raise HTTPException(409, {"code": "SEAT_TAKEN", "ids": [r.id for r in conflicts],
                                  "seats": [r.seat.row_label + str(r.seat.seat_number) for r in conflicts]})
    hold = Reservation(event_id=event.id, customer_id=owner, created_at=timestamp,
                       expires_at=timestamp + WINDOW, fee_paise=FEE,
                       total_paise=sum(r.price_paise for r in rows) + FEE)
    db.add(hold)
    db.flush()
    db.add_all(ReservationItem(reservation_id=hold.id, event_id=event.id, event_seat_id=r.id,
                               locked_price_paise=r.price_paise) for r in rows)
    changed = db.execute(update(EventSeat).where(
        EventSeat.event_id == event.id, EventSeat.id.in_(ids), EventSeat.status == "AVAILABLE"
    ).values(status="RESERVED", reservation_id=hold.id, reserved_until=hold.expires_at,
             version=EventSeat.version + 1).execution_options(synchronize_session=False))
    if changed.rowcount != len(ids):
        raise HTTPException(503, "RETRY_LATER")
    record.result_reference = hold.public_code
    # The bulk update leaves the locked ORM objects at their original versions.
    for row in rows:
        record_change(db, event.public_code, row.id, "RESERVED", row.version + 1)
    return describe(db, event, hold, timestamp)


@router.post("", status_code=201)
def create(data: Selection, owner: Customer,
           idempotency_key: Annotated[str, Header(pattern=r"^[!-~]{1,128}$")]):
    rate_limit(("hold", owner))
    ids = sorted(data.event_seat_ids)
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "INVALID_SELECTION")
    for _ in range(3):
        try:
            result = transaction(lambda db: reserve(db, owner, data.event_id, ids, idempotency_key))
            _new_hold.set()
            return result
        except ExpiredGroups as exc:
            # Drop the seat locks first. Group release starts with the event and hold.
            for code in exc.args[0]:
                transaction(lambda db: inspect_hold(db, code))
    raise HTTPException(503, "RETRY_LATER")


@router.get("/{code}")
def fetch(code: str, owner: Customer):
    return transaction(lambda db: inspect_hold(db, code, owner))


@router.delete("/{code}")
def release(code: str, owner: Customer):
    return transaction(lambda db: inspect_hold(db, code, owner, release=True))

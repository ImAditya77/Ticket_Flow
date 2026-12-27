"""Whole-booking cancellation, event reporting and single-use admission."""
from datetime import UTC, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update

from .auth import DB, digest, rate_limit
from .events import Staff
from .models import Booking, Event, EventSeat, Payment, Reservation, Ticket
from .reservations import Customer, clock, lock_hold, lock_seats, record_change, transaction

router = APIRouter(prefix="/api", tags=["operations"])


def cancel(db, owner, code):
    reference = db.scalar(select(Reservation.public_code).join(
        Booking, Booking.reservation_id == Reservation.id).where(
        Booking.public_code == code, Reservation.customer_id == owner))
    if not reference:
        raise HTTPException(404, "Booking not found")
    event, hold, _, _ = lock_hold(db, reference, owner)
    seats = lock_seats(db, event.id, [item.event_seat_id for item in hold.items])
    booking = db.scalars(select(Booking).where(
        Booking.reservation_id == hold.id).with_for_update()).one()
    if booking.status != "CANCELLED":
        tickets = db.scalars(select(Ticket).where(Ticket.booking_id == booking.id)
                             .order_by(Ticket.event_seat_id).with_for_update()).all()
        payment = db.get(Payment, booking.payment_id, with_for_update=True)
        now = clock(db)
        if now >= event.starts_at:
            raise HTTPException(409, "The event has already started.")
        if any(t.status != "VALID" for t in tickets):
            raise HTTPException(409, "All tickets must be unused to cancel this booking.")
        if (not seats or [s.id for s in seats] != [t.event_seat_id for t in tickets]
                or any(s.booking_id != booking.id or s.status != "BOOKED" for s in seats)
                or payment.status != "SUCCESS"):
            raise HTTPException(409, "Booking allocation could not be verified.")
        booking.status, booking.cancelled_at = "CANCELLED", now
        payment.status = "REVERSED"
        for ticket in tickets:
            ticket.status = "VOID"
        for seat in seats:
            seat.booking_id = None
            seat.status = "AVAILABLE"
            seat.version += 1
            record_change(db, event.public_code, seat.id, seat.status, seat.version)
    return dict(booking_id=booking.public_code, status=booking.status,
                cancelled_at=booking.cancelled_at.replace(tzinfo=UTC))


@router.post("/bookings/{code}/cancel")
def cancel_booking(code: str, owner: Customer):
    return transaction(lambda db: cancel(db, owner, code))


def staff_event(db, code, actor, admin, *, lock=False):
    query = select(Event).where(Event.public_code == code)
    if not admin:
        query = query.where(Event.organiser_id == actor)
    event = db.scalar(query.with_for_update(read=True) if lock else query)
    if not event:
        raise HTTPException(404, "Event not found")
    return event


def entry_window(event):
    return event.starts_at - timedelta(hours=2), event.starts_at + timedelta(hours=4)


@router.get("/events/{code}/stats")
def stats(code: str, db: DB, user: Staff):
    event = staff_event(db, code, user.id, user.role == "ADMIN")
    capacity = db.scalar(select(func.count(EventSeat.id)).where(
        EventSeat.event_id == event.id, EventSeat.status != "UNAVAILABLE"))
    confirmed = (Booking.event_id == event.id, Booking.status == "CONFIRMED")
    sold, admitted = db.execute(select(func.count(Ticket.id),
        func.count(Ticket.used_at)).join(Booking, Ticket.booking_id == Booking.id)
        .where(*confirmed, Ticket.status != "VOID")).one()
    sales, fees = db.execute(select(func.sum(Reservation.total_paise - Reservation.fee_paise),
        func.sum(Reservation.fee_paise)).join(Booking, Booking.reservation_id == Reservation.id)
        .where(*confirmed)).one()
    opens, closes = entry_window(event)
    return dict(capacity=capacity, sold=sold, admitted=admitted,
                occupancy=round(100 * sold / capacity, 1) if capacity else None,
                sales_paise=int(sales or 0), fees_paise=int(fees or 0),
                opens_at=opens.replace(tzinfo=UTC), closes_at=closes.replace(tzinfo=UTC))


class Scan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    token: str = Field(pattern=r"^[0-9a-f]{64}$", repr=False)


def admit(db, data, actor, admin):
    event = staff_event(db, data.event_id, actor, admin, lock=True)
    if event.status != "PUBLISHED":
        raise HTTPException(409, "Event is not open for admission.")
    match = db.execute(select(Ticket.id, Ticket.booking_id)
                       .join(Booking, Booking.id == Ticket.booking_id).where(
                           Ticket.token_digest == digest(data.token), Booking.event_id == event.id)).first()
    if not match:
        raise HTTPException(404, "Ticket not recognised for this event.")
    booking = db.get(Booking, match.booking_id, with_for_update=True)
    ticket = db.get(Ticket, match.id, with_for_update=True)
    opens, closes = entry_window(event)
    now = clock(db)
    if booking.status != "CONFIRMED" or ticket.status == "VOID":
        raise HTTPException(409, "Ticket cancelled.")
    if ticket.status == "USED":
        raise HTTPException(409, "Ticket already used.")
    if not opens <= now < closes:
        raise HTTPException(409, "Outside the entry window.")
    changed = db.execute(update(Ticket).where(Ticket.id == match.id, Ticket.status == "VALID")
                         .values(status="USED", used_at=now, verified_by=actor))
    if changed.rowcount != 1:
        raise HTTPException(409, "Ticket unavailable.")
    seat = db.get(EventSeat, ticket.event_seat_id).seat
    return dict(status="ADMIT", section=seat.section, label=seat.row_label + str(seat.seat_number),
                used_at=now.replace(tzinfo=UTC))


@router.post("/tickets/validate")
def validate(data: Scan, db: DB, user: Staff):
    actor, admin = user.id, user.role == "ADMIN"
    db.close()
    rate_limit(("scan", actor), limit=120)
    return transaction(lambda session: admit(session, data, actor, admin))

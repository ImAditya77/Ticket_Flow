"""Simulated checkout. Only committed reservations can issue tickets."""
import hmac
from datetime import UTC
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from .auth import DB, SECRET, digest, rate_limit
from .models import Booking, Event, EventSeat, Payment, Reservation, Seat, Ticket
from .reservations import Customer, claim_key, lock_hold, record_change, transaction

router = APIRouter(prefix="/api", tags=["bookings"])


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reservation_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    simulation: Literal["SUCCESS", "FAILED"]


def credential(code):
    # Reproduce a private credential from each random ticket ID for owner reprints.
    return hmac.digest(SECRET.encode(), b"ticketflow:ticket:v1:" + code.encode(), "sha256").hex()


def receipt(booking, tickets, total):
    return dict(booking_id=booking.public_code, status=booking.status, total_paise=total,
                ticket_ids=[t.public_code for t in tickets])


def checkout(db, owner, data, key):
    code = data.reservation_id
    record = claim_key(db, owner, "CHECKOUT", key, digest(code + ":" + data.simulation))
    event, hold, rows, timestamp = lock_hold(db, code, owner)
    if record.result_reference == "FAILED":
        return dict(status="FAILED", total_paise=hold.total_paise)
    if hold.status == "CONFIRMED":
        # Use current reads when a concurrent checkout committed after our first read.
        booking = db.scalars(select(Booking).where(
            Booking.reservation_id == hold.id).with_for_update(read=True)).one()
        tickets = db.scalars(select(Ticket).where(Ticket.booking_id == booking.id)
                             .order_by(Ticket.event_seat_id).with_for_update(read=True)).all()
        record.result_reference = booking.public_code
        return receipt(booking, tickets, hold.total_paise)
    if hold.status == "EXPIRED":
        return None  # Commit the guarded release before returning 410.
    if hold.status != "ACTIVE" or event.status != "PUBLISHED" or timestamp >= event.sales_close_at:
        raise HTTPException(409, "CHECKOUT_CLOSED")
    if (not rows or len(rows) != len(hold.items)
            or sum(i.locked_price_paise for i in hold.items) + hold.fee_paise != hold.total_paise
            or any(r.status != "RESERVED" or r.reservation_id != hold.id
                   or r.reserved_until != hold.expires_at for r in rows)):
        raise HTTPException(409, "INVALID_HOLD")

    payment = Payment(reservation_id=hold.id, amount_paise=hold.total_paise,
                      attempted_at=timestamp, status=data.simulation, simulation_reference=uuid4().hex)
    db.add(payment)
    if data.simulation == "FAILED":
        record.result_reference = "FAILED"
        return dict(status="FAILED", total_paise=hold.total_paise)

    db.flush()
    booking = Booking(event_id=event.id, reservation_id=hold.id, payment_id=payment.id,
                      confirmed_at=timestamp, status="CONFIRMED")
    db.add(booking)
    db.flush()
    tickets = []
    for row in rows:
        ticket_code = uuid4().hex
        tickets.append(Ticket(public_code=ticket_code, booking_id=booking.id,
                              reservation_id=hold.id, event_seat_id=row.id,
                              token_digest=digest(credential(ticket_code))))
        row.reservation_id = row.reserved_until = None
        row.booking_id = booking.id
        row.status = "BOOKED"
        row.version += 1
        record_change(db, event.public_code, row.id, row.status, row.version)
    db.add_all(tickets)
    hold.status = "CONFIRMED"
    record.result_reference = booking.public_code
    return receipt(booking, tickets, hold.total_paise)


@router.post("/bookings/confirm", status_code=201)
def confirm(data: Confirmation, owner: Customer,
            idempotency_key: Annotated[str, Header(pattern=r"^[!-~]{1,128}$")]):
    rate_limit(("checkout", owner))
    result = transaction(lambda db: checkout(db, owner, data, idempotency_key))
    if result is None:
        raise HTTPException(410, "HOLD_EXPIRED")
    return result


@router.get("/bookings/me")
def history(owner: Customer, db: DB, response: Response, before: int | None = Query(None, gt=0)):
    response.headers["Cache-Control"] = "no-store"
    query = (select(Booking, Reservation, Event).join(Reservation, Booking.reservation_id == Reservation.id)
             .join(Event, Booking.event_id == Event.id).where(Reservation.customer_id == owner))
    if before:
        query = query.where(Booking.id < before)
    rows = db.execute(query.order_by(Booking.id.desc()).limit(11)).all()
    items = []
    for booking, hold, event in rows[:10]:
        seats = db.execute(select(Ticket, Seat).join(EventSeat, Ticket.event_seat_id == EventSeat.id)
                           .join(Seat, EventSeat.seat_id == Seat.id).where(Ticket.booking_id == booking.id)
                           .order_by(Ticket.event_seat_id))
        items.append(dict(booking_id=booking.public_code, status=booking.status, title=event.title,
                          venue=event.venue.name, timezone=event.venue.timezone,
                          starts_at=event.starts_at.replace(tzinfo=UTC), total_paise=hold.total_paise,
                          tickets=[dict(id=t.public_code, section=s.section,
                                        label=s.row_label + str(s.seat_number), status=t.status)
                                   for t, s in seats]))
    return dict(items=items, next=rows[9][0].id if len(rows) > 10 else None)


def ticket_details(db, owner, code):
    result = db.execute(select(Ticket, Booking, Event, EventSeat, Seat)
                        .join(Booking, Ticket.booking_id == Booking.id)
                        .join(Reservation, Booking.reservation_id == Reservation.id)
                        .join(Event, Booking.event_id == Event.id)
                        .join(EventSeat, Ticket.event_seat_id == EventSeat.id)
                        .join(Seat, EventSeat.seat_id == Seat.id)
                        .where(Ticket.public_code == code, Reservation.customer_id == owner)).one_or_none()
    if not result:
        raise HTTPException(404, "TICKET_NOT_FOUND")
    ticket, booking, event, row, seat = result
    info = dict(id=ticket.public_code, booking_id=booking.public_code, status=ticket.status,
                title=event.title, venue=event.venue.name, city=event.venue.city,
                starts_at=event.starts_at.replace(tzinfo=UTC), timezone=event.venue.timezone,
                section=seat.section, label=seat.row_label + str(seat.seat_number), tier=row.tier)
    token = None
    if ticket.status == "VALID" and booking.status == "CONFIRMED" and event.status == "PUBLISHED":
        token = credential(ticket.public_code)
        if digest(token) != ticket.token_digest:
            raise HTTPException(503, "TICKET_KEY_UNAVAILABLE")
    db.close()
    return info, token


@router.get("/tickets/{code}")
def view_ticket(code: str, owner: Customer, db: DB, response: Response):
    from .ticket_output import svg
    info, token = ticket_details(db, owner, code)
    response.headers["Cache-Control"] = "private, no-store"
    return dict(**info, qr_svg=svg(token) if token else None)


@router.get("/tickets/{code}/download")
def download_ticket(code: str, owner: Customer, db: DB):
    from .ticket_output import printable
    info, token = ticket_details(db, owner, code)
    if not token:
        raise HTTPException(409, "TICKET_INACTIVE")
    return Response(printable(info, token), media_type="application/pdf", headers={
        "Cache-Control": "private, no-store",
        "Content-Disposition": f'attachment; filename="TicketFlow-{info["id"]}.pdf"',
    })

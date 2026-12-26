"""Integration tests for a migrated and seeded disposable MySQL schema."""
import os
from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models import (
    Booking, Event, EventSeat, Payment, Reservation, ReservationItem,
    Seat, Ticket, User, Venue,
)
from app.seed import SHOWS, seed
from app.database import engine

pytestmark = pytest.mark.skipif(
    not os.getenv("MYSQL_DATABASE", "").endswith("_test")
    or not engine.url.database.endswith("_test"),
    reason="Set MYSQL_DATABASE to a migrated and seeded *_test database",
)


@pytest.fixture
def db():
    with Session(engine) as session:
        yield session
        session.rollback()


def shows(db):
    return db.scalars(select(Event).where(Event.public_code.in_(SHOWS.keys()))
                      .order_by(Event.starts_at)).all()


def reject(db, statement, error_number):
    with pytest.raises(DBAPIError) as caught, db.begin_nested():
        db.execute(statement)
    assert caught.value.orig.args[0] == error_number


def test_seed_and_independent_inventory(db):
    assert not seed(db)
    first, second = shows(db)
    assert first.venue_id == second.venue_id
    assert len(first.inventory) == len(second.inventory) == 24
    assert {s.tier for s in first.inventory} == {"Gold", "Silver"}
    assert {s.status for s in first.inventory} == {"AVAILABLE", "UNAVAILABLE"}
    assert {s.seat_id for s in first.inventory} == {s.seat_id for s in second.inventory}
    assert db.scalar(text("SELECT @@session.time_zone")) == "+00:00"


def test_inventory_integrity(db):
    event, _ = shows(db)
    row = event.inventory[0]
    reject(db, EventSeat.__table__.insert().values(
        event_id=event.id, seat_id=row.seat_id, venue_id=event.venue_id,
        tier=row.tier, price_paise=0), 1062)
    update = EventSeat.__table__.update().where(EventSeat.id == row.id)
    reject(db, update.values(price_paise=-1), 3819)
    reject(db, update.values(status="RESERVED"), 3819)
    reject(db, update.values(status="BOOKED"), 3819)
    other = Venue(name="Elsewhere", city="Delhi", timezone="Asia/Kolkata")
    seat = Seat(venue=other, row_label="C", section="Hall", seat_number=1, aisle_block="A")
    db.add(seat)
    db.flush()
    reject(db, update.values(seat_id=seat.id), 1452)


def test_booking_relationships(db):
    first, second = shows(db)
    customer = db.scalar(select(User).where(User.email == "customer1@ticketflow.example"))
    seat, extra = [s for s in first.inventory if s.status == "AVAILABLE"][:2]
    now = db.scalar(text("SELECT UTC_TIMESTAMP(6)"))
    hold = Reservation(customer_id=customer.id, event_id=first.id, created_at=now,
                       expires_at=now + timedelta(minutes=5), fee_paise=0,
                       total_paise=seat.price_paise)
    db.add(hold)
    db.flush()
    reject(db, EventSeat.__table__.update().where(EventSeat.id == second.inventory[0].id)
           .values(status="RESERVED", reservation_id=hold.id, reserved_until=hold.expires_at), 1452)
    seat.status, seat.reservation_id, seat.reserved_until = "RESERVED", hold.id, hold.expires_at
    db.add(ReservationItem(reservation_id=hold.id, event_id=first.id, event_seat_id=seat.id,
                           locked_price_paise=seat.price_paise))
    payment = Payment(reservation_id=hold.id, status="SUCCESS", amount_paise=hold.total_paise,
                      simulation_reference=hold.public_code)
    db.add(payment)
    db.flush()
    booking = Booking(reservation_id=hold.id, event_id=first.id, payment_id=payment.id)
    db.add(booking)
    db.flush()
    hold.status = "CONFIRMED"
    seat.status, seat.booking_id = "BOOKED", booking.id
    seat.reservation_id = seat.reserved_until = None
    db.flush()
    ticket = Ticket.__table__.insert().values(booking_id=booking.id, reservation_id=hold.id)
    reject(db, ticket.values(event_seat_id=extra.id, token_digest=os.urandom(32)), 1452)
    db.execute(ticket.values(event_seat_id=seat.id, token_digest=os.urandom(32)))
    reject(db, ticket.values(event_seat_id=seat.id, token_digest=os.urandom(32)), 1062)
    assert len(booking.tickets) == 1

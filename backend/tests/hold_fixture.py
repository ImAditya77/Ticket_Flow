"""Committed, isolated fixtures for tests spanning multiple database connections."""
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

from fastapi import Response
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.auth import issue
from app.database import engine
from app.models import (Booking, Payment, Ticket, Event, EventSeat, RefreshSession, RequestKey, Reservation,
                        ReservationItem, Seat, User)
from app.reservations import clock


@contextmanager
def scenario(count=2):
    if not engine.url.database.endswith("_test"):
        raise RuntimeError("A disposable *_test database is required")
    prefix = uuid4().hex
    with Session(engine, expire_on_commit=False) as db, db.begin():
        organiser = db.scalar(select(User).where(User.email == "organiser@ticketflow.example"))
        demo = db.scalar(select(Event).where(Event.title.like("Lucknow Live%")))
        seats = db.scalars(select(Seat).where(Seat.venue_id == demo.venue_id,
                           Seat.row_label == "A").order_by(Seat.seat_number)).all()
        start = clock(db) + timedelta(days=10)
        event = Event(organiser_id=organiser.id, venue_id=demo.venue_id, title="Hold test " + prefix,
                      category="Test", description="Temporary", starts_at=start,
                      sales_close_at=start - timedelta(hours=1), status="PUBLISHED")
        users = [User(name="Test customer", email=f"{prefix}-{i}@example.com",
                      password_hash="disabled", role="CUSTOMER", account_status="ACTIVE")
                 for i in range(count)]
        db.add_all([event, *users])
        db.flush()
        rows = [EventSeat(event_id=event.id, venue_id=demo.venue_id, seat_id=s.id,
                          price_paise=250000, tier="Gold") for s in seats]
        db.add_all(rows)
        db.flush()
        ids = [u.id for u in users]
    try:
        headers = []
        with Session(engine, expire_on_commit=False) as db:
            for user in users:
                session = RefreshSession(user_id=user.id, expires_at=start)
                db.add(session)
                token = issue(db, user, session, Response())["access_token"]
                headers.append({"Authorization": "Bearer " + token, "Idempotency-Key": uuid4().hex})
        yield SimpleNamespace(code=event.public_code, event_id=event.id, users=ids, headers=headers,
                              seats={s.seat_number: r.id for s, r in zip(seats, rows)})
    finally:
        with Session(engine) as db, db.begin():
            for table in (RequestKey, RefreshSession):
                db.execute(delete(table).where(table.user_id.in_(ids)))
            holds = select(Reservation.id).where(Reservation.event_id == event.id)
            db.execute(delete(Ticket).where(Ticket.reservation_id.in_(holds)))
            for table in (ReservationItem, EventSeat, Booking):
                db.execute(delete(table).where(table.event_id == event.id))
            db.execute(delete(Payment).where(Payment.reservation_id.in_(holds)))
            db.execute(delete(Reservation).where(Reservation.event_id == event.id))
            db.execute(delete(Event).where(Event.id == event.id))
            db.execute(delete(User).where(User.id.in_(ids)))


def gate(sale, *, owns=True, hours=1):
    with Session(engine) as db, db.begin():
        db.get(User, sale.users[1]).role = "ORGANISER"
        event = db.get(Event, sale.event_id)
        if owns:
            event.organiser_id = sale.users[1]
        event.starts_at = clock(db) + timedelta(hours=hours)
        event.sales_close_at = event.starts_at


def overdue(code):
    with Session(engine) as db, db.begin():
        hold = db.scalar(select(Reservation).where(Reservation.public_code == code))
        hold.expires_at = clock(db) - timedelta(seconds=1)
        hold.created_at = hold.expires_at - timedelta(minutes=5)
        db.execute(update(EventSeat).where(EventSeat.reservation_id == hold.id)
                   .values(reserved_until=hold.expires_at))

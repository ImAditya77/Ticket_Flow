"""Install synthetic development data once without overwriting existing records."""
import os
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe

from argon2 import PasswordHasher
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import engine
from .models import Event, EventSeat, Seat, User, Venue

ACCOUNTS = {
    "admin": "ADMIN", "organiser": "ORGANISER",
    "customer1": "CUSTOMER", "customer2": "CUSTOMER",
}
SHOWS = {
    "5cf60c8cbca54413a07547c8f422526b": "Lucknow Live • Opening Night",
    "8ac91462eb9843519d0bef0692c893c1": "Lucknow Live • Encore",
}


def seed(session: Session, password: str | None = None) -> bool:
    existing = session.scalars(select(Event.public_code).where(Event.public_code.in_(SHOWS.keys()))).all()
    if len(existing) == len(SHOWS):
        return False
    emails = [f"{name}@ticketflow.example" for name in ACCOUNTS]
    if existing or session.scalar(select(User.id).where(User.email.in_(emails))):
        raise ValueError("Partial demo data or email collision. Existing records left untouched.")

    hasher = PasswordHasher()
    users = {
        name: User(name=name.title(), email=f"{name}@ticketflow.example", role=role,
                   account_status="ACTIVE", password_hash=hasher.hash(password or token_urlsafe(32)))
        for name, role in ACCOUNTS.items()
    }
    session.add_all(users.values())
    venue = Venue(name="Gomti Demo Hall", city="Lucknow", timezone="Asia/Kolkata")
    session.add(venue)
    for row in ("A", "B"):
        for number in range(1, 13):
            venue.seats.append(Seat(
                section="Main", row_label=row, seat_number=number,
                aisle_block="Left" if number <= 6 else "Right",
            ))

    start = (datetime.now(UTC) + timedelta(days=30)).replace(
        hour=13, minute=30, second=0, microsecond=0, tzinfo=None
    )
    for offset, (code, title) in enumerate(SHOWS.items()):
        showtime = start + timedelta(days=offset)
        event = Event(
            public_code=code, title=title, organiser=users["organiser"], venue=venue,
            category="Music", description="A fictional concert for local development.",
            starts_at=showtime, sales_close_at=showtime - timedelta(hours=1), status="PUBLISHED",
        )
        session.add(event)
        session.flush()
        for seat in venue.seats:
            gold = seat.row_label == "A"
            session.add(EventSeat(
                event_id=event.id, seat_id=seat.id, venue_id=venue.id,
                tier="Gold" if gold else "Silver", price_paise=250000 if gold else 100000,
                status="UNAVAILABLE" if not gold and seat.seat_number == 12 else "AVAILABLE",
            ))
    session.flush()
    return True


if __name__ == "__main__":
    with Session(engine) as session, session.begin():
        created = seed(session, os.getenv("TICKETFLOW_DEMO_PASSWORD"))
    print("Created demo data." if created else "Demo events already exist. No changes.")

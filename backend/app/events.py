"""Published catalogue, venue layouts and moderated event management."""
from datetime import UTC, date as Day, datetime, timedelta
from typing import Annotated, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, model_validator
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import joinedload

from .auth import DB, now, require_roles
from .models import AuditLog, Event, EventSeat, Reservation, Seat, User, Venue

router = APIRouter(prefix="/api", tags=["events"])
Staff = Annotated[User, Depends(require_roles("ORGANISER", "ADMIN"))]
Admin = Annotated[User, Depends(require_roles("ADMIN"))]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Row(Input):
    section: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=16)
    count: int = Field(ge=1, le=200)
    aisle_after: int | None = Field(default=None, ge=1)


class Layout(Input):
    name: str = Field(min_length=1, max_length=160)
    city: str = Field(min_length=1, max_length=100)
    timezone: str = Field(default="Asia/Kolkata", max_length=64)
    rows: list[Row] = Field(min_length=1, max_length=200)


class Draft(Input):
    venue_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=8000)
    banner_url: HttpUrl | None = None
    starts_at: AwareDatetime
    sales_close_at: AwareDatetime

    @model_validator(mode="after")
    def validate_event(self):
        if not datetime.now(UTC) < self.sales_close_at <= self.starts_at:
            raise ValueError("Sales must close in the future, at or before showtime")
        if self.banner_url and (self.banner_url.scheme != "https" or self.banner_url.username):
            raise ValueError("Use an HTTPS banner without credentials")
        return self


class Allocation(Input):
    seat_id: int = Field(gt=0)
    tier: str = Field(min_length=1, max_length=48)
    price_paise: int = Field(ge=0, le=100_000_000)
    blocked: bool = False


class Decision(Input):
    decision: Literal["PUBLISH", "REJECT"]
    reason: str = Field(min_length=1, max_length=1000)


def summary(event):
    venue = event.venue
    return dict(id=event.public_code, title=event.title, category=event.category,
                description=event.description, banner_url=event.banner_url,
                venue=venue.name, city=venue.city, timezone=venue.timezone,
                starts_at=event.starts_at.replace(tzinfo=UTC),
                sales_close_at=event.sales_close_at.replace(tzinfo=UTC),
                on_sale=event.status == "PUBLISHED" and event.sales_close_at > now(),
                holds_open=event.status == "PUBLISHED" and event.sales_close_at >= now() + timedelta(minutes=5))


def published(db, code):
    event = db.scalar(select(Event).where(Event.public_code == code, Event.status == "PUBLISHED"))
    if not event:
        raise HTTPException(404, "Event not found")
    return event


def physical(seat):
    return dict(seat_id=seat.id, section=seat.section, row=seat.row_label,
                number=seat.seat_number, aisle=seat.aisle_block)


def inventory(db, event, section=None):
    query = select(EventSeat, Seat).join(Seat, Seat.id == EventSeat.seat_id).where(
        EventSeat.event_id == event.id)
    if section:
        query = query.where(Seat.section == section)
    return [dict(**physical(seat), id=item.id, tier=item.tier, price_paise=item.price_paise,
                 status=item.status, version=item.version)
            for item, seat in db.execute(query.order_by(Seat.section, Seat.row_label, Seat.seat_number))]


@router.get("/events")
def browse(db: DB, q: str = "", city: str = "", category: str = "", date: Day | None = None,
           max_price_paise: int | None = Query(None, ge=0), cursor: str | None = None,
           limit: int = Query(12, ge=1, le=50)):
    stock = select(EventSeat.event_id, func.min(EventSeat.price_paise).label("price"),
                   func.count().label("available")).where(
        EventSeat.status == "AVAILABLE").group_by(EventSeat.event_id).subquery()
    query = select(Event, stock.c.price, stock.c.available).join(Event.venue).options(
        joinedload(Event.venue)).outerjoin(stock, stock.c.event_id == Event.id).where(
        Event.status == "PUBLISHED", Event.starts_at > now())
    if q.strip():
        query = query.where(or_(*(col.contains(q.strip(), autoescape=True)
                                for col in (Event.title, Venue.name, Venue.city, Event.category))))
    if city:
        query = query.where(Venue.city == city.strip())
    if category:
        query = query.where(Event.category == category.strip())
    if max_price_paise is not None:
        query = query.where(stock.c.price <= max_price_paise)
    if date:
        if not 1001 <= date.year <= 9998:
            raise HTTPException(422, "Invalid event date")
        windows = []
        for name in db.scalars(select(Venue.timezone).distinct()):
            local = datetime.combine(date, datetime.min.time(), tzinfo=ZoneInfo(name))
            windows.append(and_(Venue.timezone == name, Event.starts_at >= utc(local),
                                Event.starts_at < utc(local + timedelta(days=1))))
        query = query.where(or_(False, *windows))
    if cursor:
        last = published(db, cursor)
        query = query.where(or_(Event.starts_at > last.starts_at,
                                and_(Event.starts_at == last.starts_at, Event.id > last.id)))
    rows = db.execute(query.order_by(Event.starts_at, Event.id).limit(limit + 1)).all()
    items = [dict(**summary(event), from_paise=price, available=available or 0)
             for event, price, available in rows[:limit]]
    return {"items": items, "next_cursor": items[-1]["id"] if len(rows) > limit else None}


@router.get("/events/{code}")
def details(code: str, db: DB):
    event = published(db, code)
    bands = db.execute(select(EventSeat.tier, EventSeat.price_paise).where(
        EventSeat.event_id == event.id, EventSeat.status != "UNAVAILABLE"
    ).distinct().order_by(EventSeat.price_paise))
    return dict(**summary(event), tiers=[dict(tier=t, price_paise=p) for t, p in bands])


@router.get("/events/{code}/seats")
def public_map(code: str, db: DB, section: str | None = None):
    event = published(db, code)
    if event.sales_close_at <= now():
        raise HTTPException(409, "Sales have closed")
    return inventory(db, event, section)


@router.get("/venues")
def venues(db: DB, user: Staff):
    return [dict(id=v.id, name=v.name, city=v.city, timezone=v.timezone)
            for v in db.scalars(select(Venue).order_by(Venue.name))]


@router.get("/venues/{venue_id}/seats")
def layout(venue_id: int, db: DB, user: Staff):
    return [physical(s) for s in db.scalars(select(Seat).where(Seat.venue_id == venue_id)
            .order_by(Seat.section, Seat.row_label, Seat.seat_number))]


@router.post("/venues", status_code=201)
def create_venue(data: Layout, db: DB, user: Staff):
    try:
        ZoneInfo(data.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(422, "Unknown venue timezone") from None
    labels = {(row.section.casefold(), row.label.casefold()) for row in data.rows}
    if len(labels) != len(data.rows) or sum(row.count for row in data.rows) > 10000:
        raise HTTPException(422, "Use unique rows with at most 10,000 seats in total")
    venue = Venue(name=data.name, city=data.city, timezone=data.timezone)
    for row in data.rows:
        if row.aisle_after and row.aisle_after >= row.count:
            raise HTTPException(422, "Aisles must fall between seats")
        for n in range(1, row.count + 1):
            venue.seats.append(Seat(section=row.section, row_label=row.label, seat_number=n,
                                    aisle_block="Right" if row.aisle_after and n > row.aisle_after else "Left"))
    db.add(venue)
    db.commit()
    return {"id": venue.id}


def utc(value):
    return value.astimezone(UTC).replace(tzinfo=None)


def owned(db, code, user, *, editable=False):
    query = select(Event).where(Event.public_code == code)
    if user.role != "ADMIN":
        query = query.where(Event.organiser_id == user.id)
    event = db.scalar(query.with_for_update())
    if not event:
        raise HTTPException(404, "Event not found")
    if editable and (event.status not in ("DRAFT", "REJECTED") or db.scalar(
            select(Reservation.id).where(Reservation.event_id == event.id).limit(1))):
        raise HTTPException(409, "Only unpublished drafts can be changed")
    return event


@router.get("/manage/events")
def manage(db: DB, user: Staff):
    query = select(Event).options(joinedload(Event.venue)).order_by(Event.id.desc())
    if user.role != "ADMIN":
        query = query.where(Event.organiser_id == user.id)
    return [dict(**summary(e), status=e.status, venue_id=e.venue_id,
                 reason=db.scalar(select(AuditLog.reason).where(
                     AuditLog.resource_type == "event", AuditLog.resource_id == e.id,
                     AuditLog.action == "REJECT").order_by(AuditLog.id.desc()).limit(1))
                 if e.status == "REJECTED" else None) for e in db.scalars(query)]


@router.get("/manage/events/{code}/inventory")
def preview(code: str, db: DB, user: Staff):
    return inventory(db, owned(db, code, user))


def save(db, event, data):
    if not db.get(Venue, data.venue_id):
        raise HTTPException(422, "Unknown venue")
    if event.id and event.venue_id != data.venue_id:
        db.execute(delete(EventSeat).where(EventSeat.event_id == event.id))
    event.venue_id = data.venue_id
    event.title, event.category = data.title, data.category
    event.description = data.description
    event.banner_url = str(data.banner_url) if data.banner_url else None
    event.starts_at, event.sales_close_at = utc(data.starts_at), utc(data.sales_close_at)
    event.status = "DRAFT"
    db.add(event)
    db.commit()
    return {"id": event.public_code, "status": event.status}


@router.post("/events", status_code=201)
def create(data: Draft, db: DB, user: Staff):
    return save(db, Event(organiser_id=user.id), data)


@router.put("/events/{code}")
def edit(code: str, data: Draft, db: DB, user: Staff):
    return save(db, owned(db, code, user, editable=True), data)


@router.put("/events/{code}/inventory")
def configure(code: str, data: Annotated[list[Allocation], Field(min_length=1, max_length=10000)],
              db: DB, user: Staff):
    event = owned(db, code, user, editable=True)
    ids = {item.seat_id for item in data}
    valid = set(db.scalars(select(Seat.id).where(Seat.venue_id == event.venue_id)))
    if len(ids) != len(data) or not ids <= valid:
        raise HTTPException(422, "Duplicate or foreign seat")
    db.execute(delete(EventSeat).where(EventSeat.event_id == event.id))
    db.add_all(EventSeat(event_id=event.id, venue_id=event.venue_id, seat_id=item.seat_id,
                         tier=item.tier, price_paise=item.price_paise,
                         status="UNAVAILABLE" if item.blocked else "AVAILABLE") for item in data)
    event.status = "DRAFT"
    db.commit()
    return {"capacity": sum(not item.blocked for item in data)}


def ready(db, event):
    if event.sales_close_at <= now() or not db.scalar(select(EventSeat.id).where(
            EventSeat.event_id == event.id, EventSeat.status == "AVAILABLE").limit(1)):
        raise HTTPException(409, "Set future sales dates and at least one available seat")


@router.post("/events/{code}/submit")
def submit(code: str, db: DB, user: Staff):
    event = owned(db, code, user, editable=True)
    ready(db, event)
    event.status = "SUBMITTED"
    db.commit()
    return {"status": event.status}


@router.post("/admin/events/{code}/review")
def review(code: str, data: Decision, db: DB, user: Admin):
    event = owned(db, code, user)
    if event.status != "SUBMITTED":
        raise HTTPException(409, "Submit the draft before review")
    if data.decision == "PUBLISH":
        ready(db, event)
        event.status = "PUBLISHED"
    else:
        event.status = "REJECTED"
    db.add(AuditLog(actor_id=user.id, action=data.decision, reason=data.reason,
                    resource_type="event", resource_id=event.id, request_id=uuid4().hex))
    db.commit()
    return {"status": event.status}

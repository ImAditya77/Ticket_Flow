"""TicketFlow's relational model. All DATETIME values represent UTC."""
from datetime import datetime
from typing import Annotated
from uuid import uuid4

from sqlalchemy import (
    BigInteger, CheckConstraint, ForeignKey, ForeignKeyConstraint, Index,
    JSON, MetaData, String, Text, UniqueConstraint, text,
)
from sqlalchemy.dialects.mysql import BINARY, DATETIME, ENUM
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

Time = Annotated[datetime, mapped_column(DATETIME(fsp=6))]
Money = Annotated[int, mapped_column(BigInteger)]
Digest = Annotated[bytes, mapped_column(BINARY(32))]


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    })
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)


class PublicRecord:
    public_code: Mapped[str] = mapped_column(String(32), unique=True, default=lambda: uuid4().hex)


class User(Base):
    __tablename__ = "users"
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(24))
    city: Mapped[str | None] = mapped_column(String(80))
    bio: Mapped[str | None] = mapped_column(String(240))
    interests: Mapped[list[str] | None] = mapped_column(JSON)
    role: Mapped[str] = mapped_column(ENUM("CUSTOMER", "ORGANISER", "ADMIN"))
    account_status: Mapped[str] = mapped_column(
        ENUM("PENDING", "ACTIVE", "SUSPENDED"), server_default="PENDING"
    )
    created_at: Mapped[Time] = mapped_column(server_default=text("CURRENT_TIMESTAMP(6)"))


class RefreshSession(PublicRecord, Base):
    __tablename__ = "refresh_sessions"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_digest: Mapped[Digest] = mapped_column(unique=True)
    expires_at: Mapped[Time] = mapped_column(index=True)
    revoked_at: Mapped[Time | None]


class Venue(Base):
    __tablename__ = "venues"
    name: Mapped[str] = mapped_column(String(160))
    city: Mapped[str] = mapped_column(String(100), index=True)
    timezone: Mapped[str] = mapped_column(String(64))
    seats: Mapped[list["Seat"]] = relationship(back_populates="venue")


class Seat(Base):
    __tablename__ = "seats"
    __table_args__ = (
        UniqueConstraint("venue_id", "section", "row_label", "seat_number"),
        UniqueConstraint("id", "venue_id"),
        CheckConstraint("seat_number > 0", name="positive_number"),
    )
    venue_id: Mapped[int] = mapped_column(ForeignKey("venues.id"))
    section: Mapped[str] = mapped_column(String(64))
    row_label: Mapped[str] = mapped_column(String(16))
    seat_number: Mapped[int]
    aisle_block: Mapped[str] = mapped_column(String(32))
    venue: Mapped[Venue] = relationship(back_populates="seats")


class Event(PublicRecord, Base):
    __tablename__ = "events"
    __table_args__ = (
        UniqueConstraint("id", "venue_id"),
        Index(None, "status", "starts_at"),
        CheckConstraint("sales_close_at <= starts_at", name="sales_cutoff"),
    )
    organiser_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    venue_id: Mapped[int] = mapped_column(ForeignKey("venues.id"))
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text)
    banner_url: Mapped[str | None] = mapped_column(String(2048))
    starts_at: Mapped[Time]
    sales_close_at: Mapped[Time]
    status: Mapped[str] = mapped_column(
        ENUM("DRAFT", "SUBMITTED", "PUBLISHED", "REJECTED", "CANCELLED"), server_default="DRAFT"
    )
    organiser: Mapped[User] = relationship()
    venue: Mapped[Venue] = relationship()
    inventory: Mapped[list["EventSeat"]] = relationship(viewonly=True)


class Reservation(PublicRecord, Base):
    __tablename__ = "reservations"
    __table_args__ = (
        UniqueConstraint("id", "event_id"),
        Index(None, "status", "expires_at"),
        CheckConstraint("fee_paise >= 0 AND total_paise >= fee_paise", name="amount"),
        CheckConstraint("expires_at > created_at", name="expiry"),
    )
    customer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"))
    status: Mapped[str] = mapped_column(
        ENUM("ACTIVE", "CONFIRMED", "EXPIRED", "RELEASED"), server_default="ACTIVE"
    )
    created_at: Mapped[Time] = mapped_column(server_default=text("CURRENT_TIMESTAMP(6)"))
    expires_at: Mapped[Time]
    fee_paise: Mapped[Money]
    total_paise: Mapped[Money]
    items: Mapped[list["ReservationItem"]] = relationship(viewonly=True)
    payments: Mapped[list["Payment"]] = relationship()


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("id", "reservation_id"),
        CheckConstraint("amount_paise >= 0", name="amount"),
    )
    reservation_id: Mapped[int] = mapped_column(ForeignKey("reservations.id"))
    amount_paise: Mapped[Money]
    status: Mapped[str] = mapped_column(ENUM("SUCCESS", "FAILED", "REVERSED"))
    attempted_at: Mapped[Time] = mapped_column(server_default=text("CURRENT_TIMESTAMP(6)"))
    simulation_reference: Mapped[str] = mapped_column(String(80), unique=True)


class Booking(PublicRecord, Base):
    __tablename__ = "bookings"
    __table_args__ = (
        ForeignKeyConstraint(["payment_id", "reservation_id"], ["payments.id", "payments.reservation_id"]),
        ForeignKeyConstraint(["reservation_id", "event_id"], ["reservations.id", "reservations.event_id"]),
        UniqueConstraint("id", "event_id"),
        UniqueConstraint("id", "reservation_id"),
        CheckConstraint("(status = 'CANCELLED') = (cancelled_at IS NOT NULL)", name="cancellation"),
    )
    reservation_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    payment_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    event_id: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(ENUM("CONFIRMED", "CANCELLED"), server_default="CONFIRMED")
    confirmed_at: Mapped[Time] = mapped_column(server_default=text("CURRENT_TIMESTAMP(6)"))
    cancelled_at: Mapped[Time | None]
    tickets: Mapped[list["Ticket"]] = relationship(viewonly=True)


class EventSeat(Base):
    __tablename__ = "event_seats"
    # Shared venue and event columns make mismatched allocations fail in MySQL.
    __table_args__ = (
        UniqueConstraint("event_id", "seat_id"),
        UniqueConstraint("id", "event_id"),
        Index(None, "event_id", "status", "tier"),
        ForeignKeyConstraint(["event_id", "venue_id"], ["events.id", "events.venue_id"]),
        ForeignKeyConstraint(["seat_id", "venue_id"], ["seats.id", "seats.venue_id"]),
        ForeignKeyConstraint(["reservation_id", "event_id"], ["reservations.id", "reservations.event_id"]),
        ForeignKeyConstraint(["booking_id", "event_id"], ["bookings.id", "bookings.event_id"]),
        CheckConstraint("price_paise >= 0 AND version >= 0", name="values"),
        CheckConstraint(
            "(status = 'RESERVED') = (reservation_id IS NOT NULL) AND "
            "(status = 'RESERVED') = (reserved_until IS NOT NULL) AND "
            "(status = 'BOOKED') = (booking_id IS NOT NULL)", name="allocation"
        ),
    )
    event_id: Mapped[int] = mapped_column(BigInteger)
    venue_id: Mapped[int] = mapped_column(BigInteger)
    seat_id: Mapped[int] = mapped_column(BigInteger)
    tier: Mapped[str] = mapped_column(String(48))
    price_paise: Mapped[Money]
    status: Mapped[str] = mapped_column(
        ENUM("AVAILABLE", "RESERVED", "BOOKED", "UNAVAILABLE"), server_default="AVAILABLE"
    )
    reservation_id: Mapped[int | None] = mapped_column(BigInteger)
    reserved_until: Mapped[Time | None]
    booking_id: Mapped[int | None] = mapped_column(BigInteger)
    version: Mapped[int] = mapped_column(BigInteger, server_default="0")
    seat: Mapped[Seat] = relationship(viewonly=True)


class ReservationItem(Base):
    __tablename__ = "reservation_items"
    __table_args__ = (
        UniqueConstraint("reservation_id", "event_seat_id"),
        ForeignKeyConstraint(["reservation_id", "event_id"], ["reservations.id", "reservations.event_id"]),
        ForeignKeyConstraint(["event_seat_id", "event_id"], ["event_seats.id", "event_seats.event_id"]),
        CheckConstraint("locked_price_paise >= 0", name="price"),
    )
    reservation_id: Mapped[int] = mapped_column(BigInteger)
    event_seat_id: Mapped[int] = mapped_column(BigInteger)
    event_id: Mapped[int] = mapped_column(BigInteger)
    locked_price_paise: Mapped[Money]


class Ticket(PublicRecord, Base):
    __tablename__ = "tickets"
    __table_args__ = (
        UniqueConstraint("booking_id", "event_seat_id"),
        ForeignKeyConstraint(["booking_id", "reservation_id"], ["bookings.id", "bookings.reservation_id"]),
        ForeignKeyConstraint(["reservation_id", "event_seat_id"],
                             ["reservation_items.reservation_id", "reservation_items.event_seat_id"]),
        CheckConstraint("(status = 'USED') = (used_at IS NOT NULL) AND "
                        "(status = 'USED') = (verified_by IS NOT NULL)", name="scan"),
    )
    booking_id: Mapped[int] = mapped_column(BigInteger)
    reservation_id: Mapped[int] = mapped_column(BigInteger)
    event_seat_id: Mapped[int] = mapped_column(BigInteger)
    token_digest: Mapped[Digest] = mapped_column(unique=True)
    status: Mapped[str] = mapped_column(ENUM("VALID", "USED", "VOID"), server_default="VALID")
    used_at: Mapped[Time | None]
    verified_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class RequestKey(Base):
    __tablename__ = "request_keys"
    __table_args__ = (UniqueConstraint("user_id", "operation", "key"),)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    operation: Mapped[str] = mapped_column(String(64))
    key: Mapped[str] = mapped_column(String(128, collation="utf8mb4_bin"))
    payload_digest: Mapped[Digest]
    result_reference: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[Time] = mapped_column(server_default=text("CURRENT_TIMESTAMP(6)"))


class AuditLog(Base):
    __tablename__ = "audit_logs"
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(64))
    resource_type: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[int] = mapped_column(BigInteger)
    reason: Mapped[str | None] = mapped_column(Text)
    request_id: Mapped[str] = mapped_column(String(64), index=True)
    timestamp: Mapped[Time] = mapped_column(server_default=text("CURRENT_TIMESTAMP(6)"))

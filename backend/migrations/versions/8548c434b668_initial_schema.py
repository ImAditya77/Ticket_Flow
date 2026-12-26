"""initial_schema

Revision ID: 8548c434b668
Revises:
Create Date: 2026-12-26 23:55:20.279524

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = '8548c434b668'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('users',
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('email', sa.String(length=254), nullable=False),
        sa.Column('password_hash', sa.String(length=255), nullable=False),
        sa.Column('phone', sa.String(length=24), nullable=True),
        sa.Column('role', mysql.ENUM('CUSTOMER', 'ORGANISER', 'ADMIN'), nullable=False),
        sa.Column('account_status', mysql.ENUM('PENDING', 'ACTIVE', 'SUSPENDED'), server_default='PENDING', nullable=False),
        sa.Column('created_at', mysql.DATETIME(fsp=6), server_default=sa.text('CURRENT_TIMESTAMP(6)'), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('email', name=op.f('uq_users_email')),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_table('venues',
        sa.Column('name', sa.String(length=160), nullable=False),
        sa.Column('city', sa.String(length=100), nullable=False),
        sa.Column('timezone', sa.String(length=64), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_index(op.f('ix_venues_city'), 'venues', ['city'], unique=False)
    op.create_table('audit_logs',
        sa.Column('actor_id', sa.BigInteger(), nullable=True),
        sa.Column('action', sa.String(length=64), nullable=False),
        sa.Column('resource_type', sa.String(length=64), nullable=False),
        sa.Column('resource_id', sa.BigInteger(), nullable=False),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('request_id', sa.String(length=64), nullable=False),
        sa.Column('timestamp', mysql.DATETIME(fsp=6), server_default=sa.text('CURRENT_TIMESTAMP(6)'), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['actor_id'], ['users.id'], name=op.f('fk_audit_logs_actor_id_users')),
        sa.PrimaryKeyConstraint('id'),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_index(op.f('ix_audit_logs_request_id'), 'audit_logs', ['request_id'], unique=False)
    op.create_table('events',
        sa.Column('organiser_id', sa.BigInteger(), nullable=False),
        sa.Column('venue_id', sa.BigInteger(), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('category', sa.String(length=64), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('banner_url', sa.String(length=2048), nullable=True),
        sa.Column('starts_at', mysql.DATETIME(fsp=6), nullable=False),
        sa.Column('sales_close_at', mysql.DATETIME(fsp=6), nullable=False),
        sa.Column('status', mysql.ENUM('DRAFT', 'SUBMITTED', 'PUBLISHED', 'REJECTED', 'CANCELLED'), server_default='DRAFT', nullable=False),
        sa.Column('public_code', sa.String(length=32), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.CheckConstraint('sales_close_at <= starts_at', name=op.f('ck_events_sales_cutoff')),
        sa.ForeignKeyConstraint(['organiser_id'], ['users.id'], name=op.f('fk_events_organiser_id_users')),
        sa.ForeignKeyConstraint(['venue_id'], ['venues.id'], name=op.f('fk_events_venue_id_venues')),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'venue_id', name=op.f('uq_events_id_venue_id')),
        sa.UniqueConstraint('public_code', name=op.f('uq_events_public_code')),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_index(op.f('ix_events_status_starts_at'), 'events', ['status', 'starts_at'], unique=False)
    op.create_table('request_keys',
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('operation', sa.String(length=64), nullable=False),
        sa.Column('key', sa.String(length=128, collation='utf8mb4_bin'), nullable=False),
        sa.Column('payload_digest', sa.BINARY(length=32), nullable=False),
        sa.Column('result_reference', sa.String(length=128), nullable=True),
        sa.Column('created_at', mysql.DATETIME(fsp=6), server_default=sa.text('CURRENT_TIMESTAMP(6)'), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_request_keys_user_id_users')),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'operation', 'key', name=op.f('uq_request_keys_user_id_operation_key')),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_table('seats',
        sa.Column('venue_id', sa.BigInteger(), nullable=False),
        sa.Column('section', sa.String(length=64), nullable=False),
        sa.Column('row_label', sa.String(length=16), nullable=False),
        sa.Column('seat_number', sa.Integer(), nullable=False),
        sa.Column('aisle_block', sa.String(length=32), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.CheckConstraint('seat_number > 0', name=op.f('ck_seats_positive_number')),
        sa.ForeignKeyConstraint(['venue_id'], ['venues.id'], name=op.f('fk_seats_venue_id_venues')),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'venue_id', name=op.f('uq_seats_id_venue_id')),
        sa.UniqueConstraint('venue_id', 'section', 'row_label', 'seat_number', name=op.f('uq_seats_venue_id_section_row_label_seat_number')),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_table('reservations',
        sa.Column('customer_id', sa.BigInteger(), nullable=False),
        sa.Column('event_id', sa.BigInteger(), nullable=False),
        sa.Column('status', mysql.ENUM('ACTIVE', 'CONFIRMED', 'EXPIRED', 'RELEASED'), server_default='ACTIVE', nullable=False),
        sa.Column('created_at', mysql.DATETIME(fsp=6), server_default=sa.text('CURRENT_TIMESTAMP(6)'), nullable=False),
        sa.Column('expires_at', mysql.DATETIME(fsp=6), nullable=False),
        sa.Column('fee_paise', sa.BigInteger(), nullable=False),
        sa.Column('total_paise', sa.BigInteger(), nullable=False),
        sa.Column('public_code', sa.String(length=32), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.CheckConstraint('expires_at > created_at', name=op.f('ck_reservations_expiry')),
        sa.CheckConstraint('fee_paise >= 0 AND total_paise >= fee_paise', name=op.f('ck_reservations_amount')),
        sa.ForeignKeyConstraint(['customer_id'], ['users.id'], name=op.f('fk_reservations_customer_id_users')),
        sa.ForeignKeyConstraint(['event_id'], ['events.id'], name=op.f('fk_reservations_event_id_events')),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'event_id', name=op.f('uq_reservations_id_event_id')),
        sa.UniqueConstraint('public_code', name=op.f('uq_reservations_public_code')),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_index(op.f('ix_reservations_status_expires_at'), 'reservations', ['status', 'expires_at'], unique=False)
    op.create_table('payments',
        sa.Column('reservation_id', sa.BigInteger(), nullable=False),
        sa.Column('amount_paise', sa.BigInteger(), nullable=False),
        sa.Column('status', mysql.ENUM('SUCCESS', 'FAILED', 'REVERSED'), nullable=False),
        sa.Column('attempted_at', mysql.DATETIME(fsp=6), server_default=sa.text('CURRENT_TIMESTAMP(6)'), nullable=False),
        sa.Column('simulation_reference', sa.String(length=80), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.CheckConstraint('amount_paise >= 0', name=op.f('ck_payments_amount')),
        sa.ForeignKeyConstraint(['reservation_id'], ['reservations.id'], name=op.f('fk_payments_reservation_id_reservations')),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'reservation_id', name=op.f('uq_payments_id_reservation_id')),
        sa.UniqueConstraint('simulation_reference', name=op.f('uq_payments_simulation_reference')),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_table('bookings',
        sa.Column('reservation_id', sa.BigInteger(), nullable=False),
        sa.Column('payment_id', sa.BigInteger(), nullable=False),
        sa.Column('event_id', sa.BigInteger(), nullable=False),
        sa.Column('status', mysql.ENUM('CONFIRMED', 'CANCELLED'), server_default='CONFIRMED', nullable=False),
        sa.Column('confirmed_at', mysql.DATETIME(fsp=6), server_default=sa.text('CURRENT_TIMESTAMP(6)'), nullable=False),
        sa.Column('cancelled_at', mysql.DATETIME(fsp=6), nullable=True),
        sa.Column('public_code', sa.String(length=32), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.CheckConstraint("(status = 'CANCELLED') = (cancelled_at IS NOT NULL)", name=op.f('ck_bookings_cancellation')),
        sa.ForeignKeyConstraint(['payment_id', 'reservation_id'], ['payments.id', 'payments.reservation_id'], name=op.f('fk_bookings_payment_id_payments')),
        sa.ForeignKeyConstraint(['reservation_id', 'event_id'], ['reservations.id', 'reservations.event_id'], name=op.f('fk_bookings_reservation_id_reservations')),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'event_id', name=op.f('uq_bookings_id_event_id')),
        sa.UniqueConstraint('id', 'reservation_id', name=op.f('uq_bookings_id_reservation_id')),
        sa.UniqueConstraint('payment_id', name=op.f('uq_bookings_payment_id')),
        sa.UniqueConstraint('public_code', name=op.f('uq_bookings_public_code')),
        sa.UniqueConstraint('reservation_id', name=op.f('uq_bookings_reservation_id')),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_table('event_seats',
        sa.Column('event_id', sa.BigInteger(), nullable=False),
        sa.Column('venue_id', sa.BigInteger(), nullable=False),
        sa.Column('seat_id', sa.BigInteger(), nullable=False),
        sa.Column('tier', sa.String(length=48), nullable=False),
        sa.Column('price_paise', sa.BigInteger(), nullable=False),
        sa.Column('status', mysql.ENUM('AVAILABLE', 'RESERVED', 'BOOKED', 'UNAVAILABLE'), server_default='AVAILABLE', nullable=False),
        sa.Column('reservation_id', sa.BigInteger(), nullable=True),
        sa.Column('reserved_until', mysql.DATETIME(fsp=6), nullable=True),
        sa.Column('booking_id', sa.BigInteger(), nullable=True),
        sa.Column('version', sa.BigInteger(), server_default='0', nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.CheckConstraint("(status = 'RESERVED') = (reservation_id IS NOT NULL) AND (status = 'RESERVED') = (reserved_until IS NOT NULL) AND (status = 'BOOKED') = (booking_id IS NOT NULL)", name=op.f('ck_event_seats_allocation')),
        sa.CheckConstraint('price_paise >= 0 AND version >= 0', name=op.f('ck_event_seats_values')),
        sa.ForeignKeyConstraint(['booking_id', 'event_id'], ['bookings.id', 'bookings.event_id'], name=op.f('fk_event_seats_booking_id_bookings')),
        sa.ForeignKeyConstraint(['event_id', 'venue_id'], ['events.id', 'events.venue_id'], name=op.f('fk_event_seats_event_id_events')),
        sa.ForeignKeyConstraint(['reservation_id', 'event_id'], ['reservations.id', 'reservations.event_id'], name=op.f('fk_event_seats_reservation_id_reservations')),
        sa.ForeignKeyConstraint(['seat_id', 'venue_id'], ['seats.id', 'seats.venue_id'], name=op.f('fk_event_seats_seat_id_seats')),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('event_id', 'seat_id', name=op.f('uq_event_seats_event_id_seat_id')),
        sa.UniqueConstraint('id', 'event_id', name=op.f('uq_event_seats_id_event_id')),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_index(op.f('ix_event_seats_event_id_status_tier'), 'event_seats', ['event_id', 'status', 'tier'], unique=False)
    op.create_table('reservation_items',
        sa.Column('reservation_id', sa.BigInteger(), nullable=False),
        sa.Column('event_seat_id', sa.BigInteger(), nullable=False),
        sa.Column('event_id', sa.BigInteger(), nullable=False),
        sa.Column('locked_price_paise', sa.BigInteger(), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.CheckConstraint('locked_price_paise >= 0', name=op.f('ck_reservation_items_price')),
        sa.ForeignKeyConstraint(['event_seat_id', 'event_id'], ['event_seats.id', 'event_seats.event_id'], name=op.f('fk_reservation_items_event_seat_id_event_seats')),
        sa.ForeignKeyConstraint(['reservation_id', 'event_id'], ['reservations.id', 'reservations.event_id'], name=op.f('fk_reservation_items_reservation_id_reservations')),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('reservation_id', 'event_seat_id', name=op.f('uq_reservation_items_reservation_id_event_seat_id')),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )
    op.create_table('tickets',
        sa.Column('booking_id', sa.BigInteger(), nullable=False),
        sa.Column('reservation_id', sa.BigInteger(), nullable=False),
        sa.Column('event_seat_id', sa.BigInteger(), nullable=False),
        sa.Column('token_digest', sa.BINARY(length=32), nullable=False),
        sa.Column('status', mysql.ENUM('VALID', 'USED', 'VOID'), server_default='VALID', nullable=False),
        sa.Column('used_at', mysql.DATETIME(fsp=6), nullable=True),
        sa.Column('verified_by', sa.BigInteger(), nullable=True),
        sa.Column('public_code', sa.String(length=32), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.CheckConstraint("(status = 'USED') = (used_at IS NOT NULL) AND (status = 'USED') = (verified_by IS NOT NULL)", name=op.f('ck_tickets_scan')),
        sa.ForeignKeyConstraint(['booking_id', 'reservation_id'], ['bookings.id', 'bookings.reservation_id'], name=op.f('fk_tickets_booking_id_bookings')),
        sa.ForeignKeyConstraint(['reservation_id', 'event_seat_id'], ['reservation_items.reservation_id', 'reservation_items.event_seat_id'], name=op.f('fk_tickets_reservation_id_reservation_items')),
        sa.ForeignKeyConstraint(['verified_by'], ['users.id'], name=op.f('fk_tickets_verified_by_users')),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('booking_id', 'event_seat_id', name=op.f('uq_tickets_booking_id_event_seat_id')),
        sa.UniqueConstraint('public_code', name=op.f('uq_tickets_public_code')),
        sa.UniqueConstraint('token_digest', name=op.f('uq_tickets_token_digest')),
        mysql_engine="InnoDB", mysql_charset="utf8mb4",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('tickets')
    op.drop_table('reservation_items')
    op.drop_index(op.f('ix_event_seats_event_id_status_tier'), table_name='event_seats')
    op.drop_table('event_seats')
    op.drop_table('bookings')
    op.drop_table('payments')
    op.drop_index(op.f('ix_reservations_status_expires_at'), table_name='reservations')
    op.drop_table('reservations')
    op.drop_table('seats')
    op.drop_table('request_keys')
    op.drop_index(op.f('ix_events_status_starts_at'), table_name='events')
    op.drop_table('events')
    op.drop_index(op.f('ix_audit_logs_request_id'), table_name='audit_logs')
    op.drop_table('audit_logs')
    op.drop_index(op.f('ix_venues_city'), table_name='venues')
    op.drop_table('venues')
    op.drop_table('users')

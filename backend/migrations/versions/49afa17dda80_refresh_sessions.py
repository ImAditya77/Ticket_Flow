"""refresh_sessions

Revision ID: 49afa17dda80
Revises: 8548c434b668
Create Date: 2026-12-27 00:01:49.233717

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = '49afa17dda80'
down_revision: Union[str, Sequence[str], None] = '8548c434b668'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('refresh_sessions',
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('token_digest', sa.BINARY(length=32), nullable=False),
        sa.Column('expires_at', mysql.DATETIME(fsp=6), nullable=False),
        sa.Column('revoked_at', mysql.DATETIME(fsp=6), nullable=True),
        sa.Column('public_code', sa.String(length=32), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_refresh_sessions_user_id_users')),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('public_code', name=op.f('uq_refresh_sessions_public_code')),
        sa.UniqueConstraint('token_digest', name=op.f('uq_refresh_sessions_token_digest'))
    )
    op.create_index(op.f('ix_refresh_sessions_expires_at'), 'refresh_sessions', ['expires_at'], unique=False)
    op.create_index(op.f('ix_refresh_sessions_user_id'), 'refresh_sessions', ['user_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('refresh_sessions')

"""Optional account details for existing and new members."""
from alembic import op
import sqlalchemy as sa

revision = "afbb934fe612"
down_revision = "49afa17dda80"


def upgrade():
    op.add_column("users", sa.Column("city", sa.String(80)))
    op.add_column("users", sa.Column("bio", sa.String(240)))
    op.add_column("users", sa.Column("interests", sa.JSON()))


def downgrade():
    for column in ("interests", "bio", "city"):
        op.drop_column("users", column)

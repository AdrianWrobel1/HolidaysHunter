"""Hotel guest-rating history (Hotele tab: ranking + "rating is dropping" warnings).

Numbered 017 because 016 is reserved for the accounts work that is still uncommitted;
that migration must be chained after this one (down_revision = "017_hotel_ratings").

Revision ID: 017_hotel_ratings
Revises: 015_together_swipes
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "017_hotel_ratings"
down_revision = "015_together_swipes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hotel_rating_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("hotel_key", sa.String(500), nullable=False),
        sa.Column("country", sa.String(100), nullable=False),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("rating", sa.Numeric(3, 1), nullable=False),
        sa.Column("review_count", sa.Integer(), nullable=True),
        sa.Column("positive_pct", sa.Integer(), nullable=True),
        sa.Column("categories", postgresql.JSONB(), nullable=True),
        sa.Column("observed_on", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("hotel_key", "country", "source", "observed_on", name="uq_hotel_rating_snapshot"),
    )
    op.create_index("ix_hotel_rating_snapshots_hotel_key", "hotel_rating_snapshots", ["hotel_key"])


def downgrade() -> None:
    op.drop_index("ix_hotel_rating_snapshots_hotel_key", table_name="hotel_rating_snapshots")
    op.drop_table("hotel_rating_snapshots")

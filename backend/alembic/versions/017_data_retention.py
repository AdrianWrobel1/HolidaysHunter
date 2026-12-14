"""Data retention: archive table for summarised old offers + index for the clean-up job.

Revision ID: 017_data_retention
Revises: 015_together_swipes

(016 is reserved for the accounts work that was rolled back on Dec 14 2026; when it
comes back it should chain after this revision.)
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "017_data_retention"
down_revision = "015_together_swipes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "offer_price_archive",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("archived_on", sa.Date(), nullable=False),
        sa.Column("provider", sa.String(50), nullable=False),
        sa.Column("country", sa.String(100), nullable=False),
        sa.Column("region", sa.String(200), nullable=True),
        sa.Column("departure_month", sa.Date(), nullable=False),
        sa.Column("duration_nights", sa.Integer(), nullable=False),
        sa.Column("meal_type", sa.String(50), nullable=False),
        sa.Column("hotel_stars", sa.Numeric(2, 1), nullable=True),
        sa.Column("adults", sa.Integer(), nullable=False),
        sa.Column("children", sa.Integer(), nullable=False),
        sa.Column("offers", sa.Integer(), nullable=False),
        sa.Column("price_min", sa.Numeric(10, 2), nullable=False),
        sa.Column("price_median", sa.Numeric(10, 2), nullable=False),
        sa.Column("price_avg", sa.Numeric(10, 2), nullable=False),
        sa.Column("price_max", sa.Numeric(10, 2), nullable=False),
        sa.Column("lowest_seen_median", sa.Numeric(10, 2), nullable=False),
        sa.Column("price_changes", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_offer_price_archive_lookup", "offer_price_archive", ["country", "departure_month"])
    # The retention job looks up old gone offers by these.
    op.create_index("ix_offer_unavailable_since", "offers", ["unavailable_since"])


def downgrade() -> None:
    op.drop_index("ix_offer_unavailable_since", table_name="offers")
    op.drop_index("ix_offer_price_archive_lookup", table_name="offer_price_archive")
    op.drop_table("offer_price_archive")

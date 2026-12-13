"""Flight times on offers (night-flight warning) and value threshold / rating on saved searches.

Revision ID: 007_flight_times
Revises: 006_deal_engine
"""

import sqlalchemy as sa

from alembic import op

revision = "007_flight_times"
down_revision = "006_deal_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("offers", sa.Column("outbound_time", sa.String(5), nullable=True))
    op.add_column("offers", sa.Column("return_time", sa.String(5), nullable=True))
    op.create_index("ix_offer_last_seen_at", "offers", ["last_seen_at"])
    op.add_column("travel_profiles", sa.Column("hotel_rating_min", sa.Numeric(3, 1), nullable=True))
    op.add_column("travel_profiles", sa.Column("min_value_pct", sa.Numeric(4, 1), nullable=True))


def downgrade() -> None:
    op.drop_column("travel_profiles", "min_value_pct")
    op.drop_column("travel_profiles", "hotel_rating_min")
    op.drop_index("ix_offer_last_seen_at", table_name="offers")
    op.drop_column("offers", "return_time")
    op.drop_column("offers", "outbound_time")

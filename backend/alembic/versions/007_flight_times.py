"""Flight times on offers (night-flight warning on the offer card).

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


def downgrade() -> None:
    op.drop_index("ix_offer_last_seen_at", table_name="offers")
    op.drop_column("offers", "return_time")
    op.drop_column("offers", "outbound_time")

"""Price re-checks at the source and plan B for gone watched offers.

Revision ID: 010_price_checks
Revises: 009_flights
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "010_price_checks"
down_revision = "009_flights"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("offers", sa.Column("price_check_status", sa.String(20), nullable=True))
    op.add_column("offers", sa.Column("price_checked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("offers", sa.Column("price_check_details", JSONB(), nullable=True))
    op.add_column(
        "offer_watchlists", sa.Column("plan_b_sent_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("offer_watchlists", "plan_b_sent_at")
    op.drop_column("offers", "price_check_details")
    op.drop_column("offers", "price_checked_at")
    op.drop_column("offers", "price_check_status")

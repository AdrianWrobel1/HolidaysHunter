"""Deal engine: deal score columns on offers + saved search notification state.

Revision ID: 005_deal_engine
Revises: 004_v3_alerts_watchlist_timeline
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "005_deal_engine"
down_revision = "004_v3_alerts_watchlist_timeline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("offers", sa.Column("deal_score", sa.Integer, nullable=True))
    op.add_column("offers", sa.Column("deal_details", JSONB, nullable=True))
    op.add_column("offers", sa.Column("deal_scored_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_offer_deal_score", "offers", ["deal_score"])
    # Old Travel Score used a different scale; it is recomputed by the deal engine.
    op.execute("UPDATE offers SET travel_score = NULL")

    op.create_table(
        "saved_search_notifications",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "profile_id",
            UUID(as_uuid=True),
            sa.ForeignKey("travel_profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "offer_id",
            UUID(as_uuid=True),
            sa.ForeignKey("offers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("last_price_per_person", sa.Numeric(10, 2), nullable=False),
        sa.Column("last_deal_score", sa.Integer, nullable=True),
        sa.Column("notified_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("profile_id", "offer_id", name="uq_saved_search_offer"),
    )
    op.create_index(
        "ix_saved_search_notifications_profile_id", "saved_search_notifications", ["profile_id"]
    )
    op.create_index(
        "ix_saved_search_notifications_offer_id", "saved_search_notifications", ["offer_id"]
    )


def downgrade() -> None:
    op.drop_table("saved_search_notifications")
    op.drop_index("ix_offer_deal_score", table_name="offers")
    op.drop_column("offers", "deal_scored_at")
    op.drop_column("offers", "deal_details")
    op.drop_column("offers", "deal_score")

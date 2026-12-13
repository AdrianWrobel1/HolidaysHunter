"""Deal model v2: variant identity, product fingerprints, availability status, offer events.

Revision ID: 008_deal_model_v2
Revises: 007_flight_times
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "008_deal_model_v2"
down_revision = "007_flight_times"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("offers", sa.Column("hotel_code", sa.String(100), nullable=True))
    op.add_column("offers", sa.Column("room_code", sa.String(100), nullable=True))
    op.add_column("offers", sa.Column("variant_key", sa.String(32), nullable=True))
    op.add_column("offers", sa.Column("product_fp", sa.String(16), nullable=True))
    op.add_column(
        "offers",
        sa.Column("availability_status", sa.String(20), nullable=False, server_default="available"),
    )
    op.add_column("offers", sa.Column("unavailable_since", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE offers SET availability_status = 'gone_hotel' WHERE is_available = false")
    op.create_index("ix_offer_variant_key", "offers", ["provider", "variant_key"])
    op.add_column("price_history", sa.Column("product_fp", sa.String(16), nullable=True))
    op.create_table(
        "offer_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "offer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("offers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("details", postgresql.JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_offer_events_offer_id", "offer_events", ["offer_id"])
    op.create_index("ix_offer_events_kind_created", "offer_events", ["kind", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_offer_events_kind_created", table_name="offer_events")
    op.drop_index("ix_offer_events_offer_id", table_name="offer_events")
    op.drop_table("offer_events")
    op.drop_column("price_history", "product_fp")
    op.drop_index("ix_offer_variant_key", table_name="offers")
    op.drop_column("offers", "unavailable_since")
    op.drop_column("offers", "availability_status")
    op.drop_column("offers", "product_fp")
    op.drop_column("offers", "variant_key")
    op.drop_column("offers", "room_code")
    op.drop_column("offers", "hotel_code")

"""Link watches: offers watched from a pasted agency link, with their own price points.

Revision ID: 012_link_watches
Revises: 011_family_pricing
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "012_link_watches"
down_revision = "011_family_pricing"
branch_labels = None
depends_on = None


def _base() -> list[sa.Column]:
    return [
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "link_watches",
        *_base(),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("link_key", sa.String(600), nullable=False, unique=True),
        sa.Column("provider", sa.String(50), nullable=False),
        sa.Column("parsed", JSONB(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("match_kind", sa.String(20), nullable=True),
        sa.Column("offer_id", UUID(as_uuid=True), sa.ForeignKey("offers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(500), nullable=True),
        sa.Column("hotel_name", sa.String(500), nullable=True),
        sa.Column("country", sa.String(100), nullable=True),
        sa.Column("departure_date", sa.Date(), nullable=True),
        sa.Column("nights", sa.Integer(), nullable=True),
        sa.Column("departure_city", sa.String(100), nullable=True),
        sa.Column("adults", sa.Integer(), nullable=True),
        sa.Column("children", sa.Integer(), nullable=True),
        sa.Column("first_price_per_person", sa.Numeric(10, 2), nullable=True),
        sa.Column("last_price_per_person", sa.Numeric(10, 2), nullable=True),
        sa.Column("last_price_total", sa.Numeric(10, 2), nullable=True),
        sa.Column("min_price_per_person", sa.Numeric(10, 2), nullable=True),
        sa.Column("last_notified_price", sa.Numeric(10, 2), nullable=True),
        sa.Column("target_price_per_person", sa.Numeric(10, 2), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(500), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_link_watches_status", "link_watches", ["status"])
    op.create_index("ix_link_watches_offer_id", "link_watches", ["offer_id"])
    op.create_table(
        "link_watch_prices",
        *_base(),
        sa.Column("watch_id", UUID(as_uuid=True), sa.ForeignKey("link_watches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("price_per_person", sa.Numeric(10, 2), nullable=False),
        sa.Column("price_total", sa.Numeric(10, 2), nullable=True),
        sa.Column("available", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_link_watch_prices_watch_id", "link_watch_prices", ["watch_id", "checked_at"])


def downgrade() -> None:
    op.drop_index("ix_link_watch_prices_watch_id", table_name="link_watch_prices")
    op.drop_table("link_watch_prices")
    op.drop_index("ix_link_watches_offer_id", table_name="link_watches")
    op.drop_index("ix_link_watches_status", table_name="link_watches")
    op.drop_table("link_watches")

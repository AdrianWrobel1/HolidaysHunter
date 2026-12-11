"""Offer enrichments: review fields on offers, destination locations, climate normals, settings.

Revision ID: 005_offer_enrichments
Revises: 004_v3_alerts_watchlist_timeline
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "005_offer_enrichments"
down_revision = "004_v3_alerts_watchlist_timeline"
branch_labels = None
depends_on = None


def _base_columns() -> list[sa.Column]:
    return [
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    # The app also runs Base.metadata.create_all on startup, so tables may already exist.
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())

    offer_columns = {c["name"] for c in inspector.get_columns("offers")}
    if "review_count" not in offer_columns:
        op.add_column("offers", sa.Column("review_count", sa.Integer, nullable=True))
    if "review_source" not in offer_columns:
        op.add_column("offers", sa.Column("review_source", sa.String(50), nullable=True))
    if "review_details" not in offer_columns:
        op.add_column("offers", sa.Column("review_details", JSONB, nullable=True))

    if "destination_locations" not in tables:
        op.create_table(
            "destination_locations",
            *_base_columns(),
            sa.Column("key", sa.String(300), nullable=False, unique=True),
            sa.Column("label", sa.String(300), nullable=False),
            sa.Column("latitude", sa.Float, nullable=False),
            sa.Column("longitude", sa.Float, nullable=False),
            sa.Column("source", sa.String(30), nullable=False),
        )
    if "climate_normals" not in tables:
        op.create_table(
            "climate_normals",
            *_base_columns(),
            sa.Column("grid_key", sa.String(50), nullable=False, unique=True),
            sa.Column("latitude", sa.Float, nullable=False),
            sa.Column("longitude", sa.Float, nullable=False),
            sa.Column("data", JSONB, nullable=False),
            sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        )
    if "app_settings" not in tables:
        op.create_table(
            "app_settings",
            *_base_columns(),
            sa.Column("key", sa.String(100), nullable=False, unique=True),
            sa.Column("value", JSONB, nullable=False),
        )


def downgrade() -> None:
    op.drop_table("app_settings")
    op.drop_table("climate_normals")
    op.drop_table("destination_locations")
    op.drop_column("offers", "review_details")
    op.drop_column("offers", "review_source")
    op.drop_column("offers", "review_count")

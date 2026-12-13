"""Hotel facts: facilities, coordinates, beach distance and airport transfer.

Revision ID: 014_hotel_places
Revises: 013_search_profiles
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "014_hotel_places"
down_revision = "013_search_profiles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hotel_places",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("key", sa.String(700), nullable=False, unique=True),
        sa.Column("hotel_name", sa.String(500), nullable=False),
        sa.Column("country", sa.String(100), nullable=False),
        sa.Column("region", sa.String(200), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("coords_source", sa.String(20), nullable=True),
        sa.Column("features", postgresql.JSONB(), nullable=True),
        sa.Column("arrival_airport", sa.String(3), nullable=True),
        sa.Column("beach_m", sa.Integer(), nullable=True),
        sa.Column("beach_name", sa.String(200), nullable=True),
        sa.Column("beach_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("airport_iata", sa.String(3), nullable=True),
        sa.Column("airport_name", sa.String(200), nullable=True),
        sa.Column("transfer_min", sa.Integer(), nullable=True),
        sa.Column("transfer_km", sa.Float(), nullable=True),
        sa.Column("transfer_source", sa.String(20), nullable=True),
        sa.Column("transfer_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(300), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.add_column("offers", sa.Column("hotel_lat", sa.Float(), nullable=True))
    op.add_column("offers", sa.Column("hotel_lon", sa.Float(), nullable=True))
    op.add_column("offers", sa.Column("hotel_features", postgresql.JSONB(), nullable=True))
    op.add_column("offers", sa.Column("hotel_tags", postgresql.JSONB(), nullable=True))
    op.add_column("offers", sa.Column("arrival_airport", sa.String(3), nullable=True))
    op.add_column("offers", sa.Column("beach_m", sa.Integer(), nullable=True))
    op.add_column("offers", sa.Column("transfer_min", sa.Integer(), nullable=True))
    op.create_index("ix_offer_beach_m", "offers", ["beach_m"])
    op.create_index("ix_offer_transfer_min", "offers", ["transfer_min"])
    op.create_index(
        "ix_offer_hotel_tags", "offers", ["hotel_tags"], postgresql_using="gin"
    )


def downgrade() -> None:
    op.drop_index("ix_offer_hotel_tags", table_name="offers")
    op.drop_index("ix_offer_transfer_min", table_name="offers")
    op.drop_index("ix_offer_beach_m", table_name="offers")
    for col in ("transfer_min", "beach_m", "arrival_airport", "hotel_tags", "hotel_features", "hotel_lon", "hotel_lat"):
        op.drop_column("offers", col)
    op.drop_table("hotel_places")

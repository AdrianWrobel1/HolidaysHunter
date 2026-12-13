"""Flights module: observed fares (price history) and flight alert rules.

Revision ID: 009_flights
Revises: 008_deal_model_v2
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, UUID

from alembic import op

revision = "009_flights"
down_revision = "008_deal_model_v2"
branch_labels = None
depends_on = None


def _ts() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "flight_fares",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("origin", sa.String(3), nullable=False),
        sa.Column("destination", sa.String(3), nullable=False),
        sa.Column("origin_airport", sa.String(3), nullable=True),
        sa.Column("destination_airport", sa.String(3), nullable=True),
        sa.Column("depart_date", sa.Date(), nullable=False),
        sa.Column("return_date", sa.Date(), nullable=True),
        sa.Column("trip_days", sa.Integer(), nullable=False),
        sa.Column("price", sa.Numeric(10, 2), nullable=False),
        sa.Column("airline", sa.String(3), nullable=True),
        sa.Column("flight_number", sa.String(10), nullable=True),
        sa.Column("transfers", sa.Integer(), nullable=False),
        sa.Column("return_transfers", sa.Integer(), nullable=True),
        sa.Column("duration_minutes", sa.Integer(), nullable=True),
        sa.Column("departure_at", sa.String(32), nullable=True),
        sa.Column("return_at", sa.String(32), nullable=True),
        sa.Column("link", sa.Text(), nullable=True),
        sa.Column("found_on", sa.Date(), nullable=True),
        sa.Column("gate", sa.String(60), nullable=True),
        sa.Column("observed_on", sa.Date(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("variant", sa.String(10), nullable=False, server_default="any"),
        *_ts(),
        sa.UniqueConstraint(
            "origin",
            "destination",
            "depart_date",
            "trip_days",
            "observed_on",
            "variant",
            name="uq_flight_fare_daily",
        ),
    )
    op.create_index(
        "ix_flight_fares_route",
        "flight_fares",
        ["origin", "destination", "trip_days", "depart_date"],
    )
    op.create_index("ix_flight_fares_observed_at", "flight_fares", ["observed_at"])

    op.create_table(
        "flight_watches",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("origins", ARRAY(sa.String(3)), nullable=False),
        sa.Column("destinations", ARRAY(sa.String(3)), nullable=False),
        sa.Column("date_from", sa.Date(), nullable=True),
        sa.Column("date_to", sa.Date(), nullable=True),
        sa.Column("one_way", sa.Boolean(), nullable=False),
        sa.Column("min_days", sa.Integer(), nullable=True),
        sa.Column("max_days", sa.Integer(), nullable=True),
        sa.Column("max_price", sa.Numeric(10, 2), nullable=True),
        sa.Column("min_discount_pct", sa.Integer(), nullable=True),
        sa.Column("direct_only", sa.Boolean(), nullable=False),
        sa.Column("avoid_night", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        *_ts(),
    )

    op.create_table(
        "flight_watch_notifications",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "watch_id",
            UUID(as_uuid=True),
            sa.ForeignKey("flight_watches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("fare_key", sa.String(60), nullable=False),
        sa.Column("last_price", sa.Numeric(10, 2), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        *_ts(),
        sa.UniqueConstraint("watch_id", "fare_key", name="uq_flight_watch_notification"),
    )


def downgrade() -> None:
    op.drop_table("flight_watch_notifications")
    op.drop_table("flight_watches")
    op.drop_index("ix_flight_fares_observed_at", table_name="flight_fares")
    op.drop_index("ix_flight_fares_route", table_name="flight_fares")
    op.drop_table("flight_fares")

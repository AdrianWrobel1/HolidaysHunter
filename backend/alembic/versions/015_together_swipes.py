"""Shared planning (link for the other person, votes, common favourite) and swipe cards.

Revision ID: 015_together_swipes
Revises: 014_hotel_places
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "015_together_swipes"
down_revision = "014_hotel_places"
branch_labels = None
depends_on = None


def _base() -> list[sa.Column]:
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "shared_plans",
        *_base(),
        sa.Column("token", sa.String(64), nullable=False, unique=True),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("owner_name", sa.String(60), nullable=False, server_default="Ja"),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        sa.Column("closes_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("chosen_item_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_table(
        "shared_plan_items",
        *_base(),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("shared_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("offer_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("offers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("note", sa.String(300), nullable=True),
        sa.UniqueConstraint("plan_id", "offer_id", name="uq_shared_plan_items_offer"),
    )
    op.create_index("ix_shared_plan_items_plan_id", "shared_plan_items", ["plan_id"])
    op.create_table(
        "shared_plan_voters",
        *_base(),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("shared_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("voter_key", sa.String(64), nullable=False),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("is_owner", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notified_items", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("plan_id", "voter_key", name="uq_shared_plan_voters_key"),
    )
    op.create_table(
        "shared_plan_votes",
        *_base(),
        sa.Column("item_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("shared_plan_items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("voter_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("shared_plan_voters.id", ondelete="CASCADE"), nullable=False),
        sa.Column("value", sa.SmallInteger(), nullable=False),
        sa.Column("comment", sa.String(300), nullable=True),
        sa.UniqueConstraint("item_id", "voter_id", name="uq_shared_plan_votes_item_voter"),
    )
    op.create_index("ix_shared_plan_votes_voter_id", "shared_plan_votes", ["voter_id"])
    op.create_table(
        "offer_swipes",
        *_base(),
        sa.Column("offer_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("offers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("search_profile_id", sa.String(40), nullable=False, server_default="main"),
        sa.Column("decision", sa.String(8), nullable=False),
        sa.Column("features", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("hotel_key", sa.String(700), nullable=False, server_default=""),
        sa.Column("added_to_watchlist", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_offer_swipes_profile_created", "offer_swipes", ["search_profile_id", "created_at"])
    op.create_index("ix_offer_swipes_offer_id", "offer_swipes", ["offer_id"])


def downgrade() -> None:
    op.drop_table("offer_swipes")
    op.drop_table("shared_plan_votes")
    op.drop_table("shared_plan_voters")
    op.drop_index("ix_shared_plan_items_plan_id", table_name="shared_plan_items")
    op.drop_table("shared_plan_items")
    op.drop_table("shared_plans")

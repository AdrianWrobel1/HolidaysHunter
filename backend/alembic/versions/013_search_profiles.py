"""Search profiles: which person ("dla kogo szukam") a saved search belongs to.

Profiles themselves live in app_settings (key "search_profiles"); the main profile is
"main", so every existing saved search stays with it.

Revision ID: 013_search_profiles
Revises: 012_link_watches
"""

import sqlalchemy as sa

from alembic import op

revision = "013_search_profiles"
down_revision = "012_link_watches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "travel_profiles",
        sa.Column("search_profile_id", sa.String(40), nullable=False, server_default="main"),
    )
    op.create_index(
        "ix_travel_profiles_search_profile_id", "travel_profiles", ["search_profile_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_travel_profiles_search_profile_id", table_name="travel_profiles")
    op.drop_column("travel_profiles", "search_profile_id")

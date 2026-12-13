"""Family pricing: offers priced for an explicit party (adults + children's ages).

party_key is "" for the providers' default listing and e.g. "2+2:4,9" for a family
import (app.core.party). It joins the offer identity, so a family price never overwrites
the 2-adult price of the same trip or the other way round.

Revision ID: 011_family_pricing
Revises: 010_price_checks
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "011_family_pricing"
down_revision = "010_price_checks"
branch_labels = None
depends_on = None

_OLD = ["provider", "external_id", "departure_date", "departure_city", "adults", "children"]


def upgrade() -> None:
    op.add_column(
        "offers", sa.Column("party_key", sa.String(40), nullable=False, server_default="")
    )
    op.add_column("offers", sa.Column("child_ages", postgresql.JSONB(), nullable=True))
    op.drop_constraint("uq_offer_identity", "offers", type_="unique")
    op.create_unique_constraint("uq_offer_identity", "offers", [*_OLD, "party_key"])
    op.create_index("ix_offer_party_key", "offers", ["party_key"])


def downgrade() -> None:
    op.drop_index("ix_offer_party_key", table_name="offers")
    # family rows cannot keep their identity without party_key
    op.execute("DELETE FROM offers WHERE party_key <> ''")
    op.drop_constraint("uq_offer_identity", "offers", type_="unique")
    op.create_unique_constraint("uq_offer_identity", "offers", _OLD)
    op.drop_column("offers", "child_ages")
    op.drop_column("offers", "party_key")

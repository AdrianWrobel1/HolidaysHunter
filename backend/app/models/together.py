"""Shared planning ("Wybierzmy razem"): a few candidate offers, a link for the other
person(s), everyone votes and the app shows the common favourite.

Guests have no accounts. The plan's ``token`` is the secret in the public link; each
guest gets a random ``voter_key`` (kept in their browser) that identifies their votes.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class SharedPlan(Base):
    __tablename__ = "shared_plans"

    token: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # name the guests see ("Adrian zaprasza do wyboru")
    owner_name: Mapped[str] = mapped_column(String(60), nullable=False, default="Ja")
    # open | closed
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="open")
    closes_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # the offer the group picked when the vote was closed
    chosen_item_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)

    items: Mapped[list["SharedPlanItem"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", lazy="selectin",
        order_by="SharedPlanItem.position",
    )
    voters: Mapped[list["SharedPlanVoter"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", lazy="selectin",
        order_by="SharedPlanVoter.created_at",
    )


class SharedPlanItem(Base):
    __tablename__ = "shared_plan_items"

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("shared_plans.id", ondelete="CASCADE"), nullable=False
    )
    offer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("offers.id", ondelete="SET NULL"), nullable=True
    )
    # what the offer looked like when added (hotel, dates, price...), so the plan still
    # makes sense when the offer row changes or disappears
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # owner's "why this one" shown to guests
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)

    plan: Mapped[SharedPlan] = relationship(back_populates="items")
    offer: Mapped["Offer | None"] = relationship(lazy="selectin")
    votes: Mapped[list["SharedPlanVote"]] = relationship(
        back_populates="item", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        Index("ix_shared_plan_items_plan_id", "plan_id"),
        UniqueConstraint("plan_id", "offer_id", name="uq_shared_plan_items_offer"),
    )


class SharedPlanVoter(Base):
    __tablename__ = "shared_plan_voters"

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("shared_plans.id", ondelete="CASCADE"), nullable=False
    )
    # secret kept in the guest's browser; "owner" for the app's user
    voter_key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    is_owner: Mapped[bool] = mapped_column(nullable=False, default=False)
    # number of candidates the owner was last told this voter had finished (Telegram)
    notified_items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    plan: Mapped[SharedPlan] = relationship(back_populates="voters")

    __table_args__ = (
        UniqueConstraint("plan_id", "voter_key", name="uq_shared_plan_voters_key"),
    )


class SharedPlanVote(Base):
    __tablename__ = "shared_plan_votes"

    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("shared_plan_items.id", ondelete="CASCADE"), nullable=False
    )
    voter_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("shared_plan_voters.id", ondelete="CASCADE"), nullable=False
    )
    # -1 = nie, 1 = tak, 2 = bardzo chcę
    value: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    comment: Mapped[str | None] = mapped_column(String(300), nullable=True)

    item: Mapped[SharedPlanItem] = relationship(back_populates="votes")

    __table_args__ = (
        UniqueConstraint("item_id", "voter_id", name="uq_shared_plan_votes_item_voter"),
        Index("ix_shared_plan_votes_voter_id", "voter_id"),
    )


class OfferSwipe(Base):
    """One card decision in "Odkrywaj" (swipe left / right / up). The features are copied,
    so the taste model keeps learning from swipes on offers that are gone."""

    __tablename__ = "offer_swipes"

    offer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("offers.id", ondelete="SET NULL"), nullable=True
    )
    search_profile_id: Mapped[str] = mapped_column(String(40), nullable=False, default="main")
    # nope | like | love
    decision: Mapped[str] = mapped_column(String(8), nullable=False)
    features: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # hotel identity "country|hotel" so a rejected hotel is not shown again soon
    hotel_key: Mapped[str] = mapped_column(String(700), nullable=False, default="")
    # "love" put the offer on the watchlist; undo takes it off again
    added_to_watchlist: Mapped[bool] = mapped_column(nullable=False, default=False)

    offer: Mapped["Offer | None"] = relationship(lazy="selectin")

    __table_args__ = (
        Index("ix_offer_swipes_profile_created", "search_profile_id", "created_at"),
        Index("ix_offer_swipes_offer_id", "offer_id"),
    )


from app.models.offer import Offer  # noqa: E402, F401

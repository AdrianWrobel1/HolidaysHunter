"""What we already told the user about an offer for a saved search (travel profile).

One row per (profile, offer). Lets the alert engine send "new deal" once and
afterwards only real further price drops, instead of re-sending every import.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Numeric, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class SavedSearchNotification(Base):
    __tablename__ = "saved_search_notifications"

    profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("travel_profiles.id", ondelete="CASCADE"), nullable=False
    )
    offer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("offers.id", ondelete="CASCADE"), nullable=False
    )
    last_price_per_person: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    last_deal_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("profile_id", "offer_id", name="uq_saved_search_offer"),
        Index("ix_saved_search_notifications_profile_id", "profile_id"),
        Index("ix_saved_search_notifications_offer_id", "offer_id"),
    )

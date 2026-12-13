import uuid

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class OfferEvent(Base):
    """Things that happened to an offer besides a price change.

    kind: product_change | gone | back_in_stock | price_verified
    details: what changed (e.g. {"from": {...}, "to": {...}} or {"status": "gone_variant"}).
    """

    __tablename__ = "offer_events"

    offer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("offers.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    details: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    __table_args__ = (
        Index("ix_offer_events_offer_id", "offer_id"),
        Index("ix_offer_events_kind_created", "kind", "created_at"),
    )

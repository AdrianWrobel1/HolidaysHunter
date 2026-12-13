"""SQL conditions for the hotel filters of the offer search."""

from __future__ import annotations

from sqlalchemy import and_, or_

from app.hotels.features import FEATURES
from app.models.offer import Offer


def hotel_conditions(
    beach_max_m: int | None,
    transfer_max_min: int | None,
    tags: list[str] | str | None,
) -> list:
    conds: list = []
    if beach_max_m is not None:
        # measured distance; until a hotel is measured (or when OSM has no beach mapped),
        # an agency's "przy plaży" counts as within 200 m
        cond = Offer.beach_m <= beach_max_m
        if beach_max_m >= 200:
            cond = or_(cond, and_(Offer.beach_m.is_(None), Offer.hotel_tags.contains(["przy_plazy"])))
        conds.append(cond)
    if transfer_max_min is not None:
        conds.append(Offer.transfer_min <= transfer_max_min)
    wanted = [tags] if isinstance(tags, str) else list(tags or [])
    # each tag = what at least one agency says about the hotel; all must match
    for tag in dict.fromkeys(t for t in wanted if t in FEATURES):
        conds.append(Offer.hotel_tags.contains([tag]))
    return conds

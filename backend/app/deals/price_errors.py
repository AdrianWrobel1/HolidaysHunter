"""Price errors: offers so far below the market that they look like an agency's mistake.

An agency sometimes publishes a price that is obviously wrong (a missing digit, a
child price shown as adult, a currency slip). Such prices disappear within hours, so
they get an immediate Telegram alert instead of waiting for the next import like other
outliers (app.deals.validation holds "outlier_low" offers until a second import).

What counts (all from deal model v2, app.deals.engine):

* at least MIN_COMPARABLES similar offers to compare with (same region or country,
  board, party, stars, length, season-adjusted), so "cheap" is measured, not guessed;
* price per night at least ``min_discount_pct`` % under their median;
* a robust outlier: Iglewicz-Hoaglin modified z <= -3.5 (flag ``outlier_low``), so it is
  not just the cheap end of a wide market.

Before any message the offer is read again at the agency with a forced re-read
(app.deals.verify, ``force=True``): only a price the agency still shows is announced.
Hard data problems (price below 40 zł/os./noc, dates that do not add up, stale price)
still block it: those are our parsing errors, not the agency's.

Levels: >= ERROR_DISCOUNT_PCT % under the median = "Możliwy błąd cenowy", otherwise
"Ultratania oferta".
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Float, and_, cast, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deals.validation import validate_offer
from app.models.alert_event import AlertEvent
from app.models.enums import AlertType
from app.models.offer import Offer
from app.services.app_settings_service import AlertSettings

MIN_COMPARABLES = 8
OUTLIER_Z = -3.5
ERROR_DISCOUNT_PCT = 55.0
# a new message for the same package only after a further drop of this much
REPEAT_DROP_PCT = 3.0
# look back this far for what was already announced
MEMORY_DAYS = 30

LEVEL_ERROR = "error"
LEVEL_ULTRA = "ultra"
LEVEL_LABELS = {LEVEL_ERROR: "Możliwy błąd cenowy", LEVEL_ULTRA: "Ultratania oferta"}

# validation problems that only mean "wait for the next import"; the forced re-read
# at the agency replaces that wait for price errors
_WAIT_PROBLEMS = ("czekamy na potwierdzenie",)

ADVICE = (
    "Takie ceny znikają w kilka godzin. Biuro może próbować anulować rezerwację z oczywiście "
    "błędną ceną, więc zachowaj potwierdzenie rezerwacji i zrzut ekranu z ceną."
)


@dataclass
class PriceErrorSignal:
    level: str
    discount_pct: float
    market_pp: float  # typical price per person for this length of stay
    saving_pp: float
    comparables: int
    modified_z: float | None
    where: str

    @property
    def label(self) -> str:
        return LEVEL_LABELS[self.level]

    def lines(self) -> list[str]:
        return [
            f"Cena o {self.discount_pct:.0f}% niższa niż mediana {self.comparables} podobnych ofert "
            f"({self.where}): zwykle ok. {_pln(self.market_pp)}/os., tu {_pln(self.market_pp - self.saving_pp)}/os.",
            "Tak niskiej ceny nie tłumaczy zwykły rozrzut cen na tym rynku (wartość odstająca).",
            ADVICE,
        ]

    def to_json(self) -> dict:
        return {
            "level": self.level,
            "label": self.label,
            "discount_pct": round(self.discount_pct, 1),
            "market_pp": round(self.market_pp),
            "saving_pp": round(self.saving_pp),
            "comparables": self.comparables,
            "modified_z": self.modified_z,
            "where": self.where,
        }


def _pln(value: float) -> str:
    return f"{float(value):,.0f}".replace(",", " ") + " zł"


def detect(offer: Any, min_discount_pct: float) -> PriceErrorSignal | None:
    """Price-error signal from the offer's deal details, or None."""
    d = getattr(offer, "deal_details", None) or {}
    discount = d.get("discount_pct")
    n = int(d.get("comparables") or 0)
    market_ppn = d.get("market_ppn")
    if discount is None or market_ppn is None or n < MIN_COMPARABLES:
        return None
    if float(discount) < min_discount_pct:
        return None
    mz = (d.get("market") or {}).get("modified_z")
    outlier = "outlier_low" in (d.get("flags") or []) or (mz is not None and mz <= OUTLIER_Z)
    if not outlier:
        return None
    nights = max(1, int(getattr(offer, "duration_nights", 0) or 1))
    market_pp = float(market_ppn) * nights
    price = float(getattr(offer, "price_per_person", 0) or 0)
    scope = d.get("market_scope")
    region = getattr(offer, "region", None)
    where = region if scope == "region" and region else getattr(offer, "country", "")
    return PriceErrorSignal(
        level=LEVEL_ERROR if float(discount) >= ERROR_DISCOUNT_PCT else LEVEL_ULTRA,
        discount_pct=float(discount),
        market_pp=market_pp,
        saving_pp=max(0.0, market_pp - price),
        comparables=n,
        modified_z=mz,
        where=where,
    )


def hard_problems(offer: Any, now: datetime | None = None) -> list[str]:
    """Validation problems that block even a price error (everything but "wait for the next import")."""
    res = validate_offer(offer, now=now)
    return [p for p in res.problems if not any(w in p for w in _WAIT_PROBLEMS)]


def candidate_filter(min_discount_pct: float) -> list:
    """SQL pre-filter for offers that may be price errors (detect() decides)."""
    details = Offer.deal_details
    return [
        Offer.is_available.is_(True),
        Offer.deal_details.is_not(None),
        cast(details["discount_pct"].astext, Float) >= min_discount_pct,
        cast(details["comparables"].astext, Float) >= MIN_COMPARABLES,
    ]


async def active_price_errors(
    session: AsyncSession,
    cfg: AlertSettings,
    *,
    extra_conditions: list | None = None,
    now: datetime | None = None,
    limit: int = 12,
) -> list[tuple[Offer, PriceErrorSignal]]:
    """Price errors bookable now (for the "Dziś" screen), biggest discount first."""
    now = now or datetime.now(UTC)
    rows = (
        (
            await session.execute(
                select(Offer)
                .where(
                    *candidate_filter(cfg.price_error_min_discount_pct),
                    Offer.departure_date > now.date(),
                    *(extra_conditions or []),
                )
                .order_by(cast(Offer.deal_details["discount_pct"].astext, Float).desc())
                .limit(limit * 6)
            )
        )
        .scalars()
        .all()
    )
    from app.deals.alerts import package_key

    out: list[tuple[Offer, PriceErrorSignal]] = []
    seen: set[tuple] = set()
    for o in rows:
        sig = detect(o, cfg.price_error_min_discount_pct)
        if sig is None or hard_problems(o, now):
            continue
        k = package_key(o)
        if k in seen:
            continue
        seen.add(k)
        out.append((o, sig))
        if len(out) >= limit:
            break
    return out


async def announced_prices(session: AsyncSession, now: datetime) -> dict[tuple, Decimal]:
    """Cheapest price already announced as a price error, per (package, search profile)."""
    from app.deals.alerts import package_key

    rows = (
        await session.execute(
            select(AlertEvent, Offer)
            .join(Offer, Offer.id == AlertEvent.offer_id)
            .where(
                and_(
                    AlertEvent.alert_type == AlertType.PRICE_ERROR.value,
                    AlertEvent.triggered_at >= now - timedelta(days=MEMORY_DAYS),
                )
            )
        )
    ).all()
    out: dict[tuple, Decimal] = {}
    for ev, o in rows:
        meta = ev.metadata_json or {}
        try:
            price = Decimal(str(meta.get("current_price")))
        except Exception:
            continue
        k = (package_key(o), meta.get("search_profile"))
        out[k] = min(out.get(k, price), price)
    return out


def worth_repeating(previous: Decimal | None, current: Decimal) -> bool:
    if previous is None:
        return True
    if previous <= 0:
        return False
    return float((previous - current) / previous * 100) >= REPEAT_DROP_PCT

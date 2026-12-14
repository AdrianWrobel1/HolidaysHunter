import logging
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.party import Party, party_key, party_key_periods
from app.services.personal_service import remember_reappeared
from app.models.enums import Provider, TransportType
from app.models.offer import Offer
from app.models.offer_event import OfferEvent
from app.deals.variant import product_fp_for, variant_key_for
from app.models.price_history import PriceHistory
from app.providers.registry import get_provider_entry
from app.providers.schemas import NormalizedOffer
from app.services.qa_service import run_qa_audit, store_raw_payload
from app.deals.alerts import evaluate_deal_alerts
from app.deals.service import rescore_countries

logger = logging.getLogger(__name__)


async def run_import(
    provider: Provider,
    session: AsyncSession,
    filter_params: dict | None = None,
) -> dict:
    """Execute the full import pipeline for a single provider.

    Returns counts for the control panel: fetched, new, updated, reappeared, skipped,
    and "error" when the provider could not be fetched at all.

    Pipeline steps (per architecture doc):
    1. Fetch raw offers from provider API
    2. Normalize each offer to unified schema
    3. Upsert into database (insert new, update existing)
    4. Record price history on price changes
    5. Mark disappeared offers as unavailable
    """
    entry = get_provider_entry(provider)
    importer = entry.create_provider()
    normalizer = entry.create_normalizer()

    logger.info(
        "[import_service] Import START — provider=%s, filter_params=%s",
        provider.value, filter_params,
    )

    try:
        if hasattr(importer.fetch_offers, "__code__") and "filter_params" in importer.fetch_offers.__code__.co_varnames:
            raw_offers = await importer.fetch_offers(filter_params=filter_params)
        else:
            raw_offers = await importer.fetch_offers()
    except Exception as exc:
        logger.exception("[import_service] Fetch FAILED for %s", provider.value)
        return {"fetched": 0, "error": f"{type(exc).__name__}: {exc}"}
    finally:
        if hasattr(importer, "close"):
            await importer.close()

    logger.info("[import_service] %s: fetched %d raw offers from provider", provider.value, len(raw_offers))

    requested_party = Party.from_dict((filter_params or {}).get("party"))
    party_rejections: Counter[str] = Counter()
    seen_offer_ids: set[str] = set()
    seen_countries: set[str] = set()
    new_offers: list[Offer] = []
    updated_offers: list[Offer] = []
    seen_offers: list[Offer] = []
    reappeared_offers: list[Offer] = []
    skipped_count = 0
    skipped_transport_count = 0
    normalized_count = 0

    from app.services.qa_service import store_import_audit_record

    for raw in raw_offers:
        api_reg = raw.get("region") or raw.get("regionName") or raw.get("region_name") or "NONE"
        ext_id = raw.get("external_id") or raw.get("offerId") or raw.get("id") or raw.get("offerCode") or "UNKNOWN"
        hotel_name = raw.get("hotel_name") or raw.get("hotelName") or raw.get("name") or raw.get("title") or "UNKNOWN"

        normalized = normalizer.normalize(raw)
        if normalized is None:
            skipped_count += 1
            store_import_audit_record({
                "external_id": str(ext_id),
                "hotel": str(hotel_name),
                "api_region": str(api_reg),
                "normalized_region": "NONE",
                "db_region": "NONE",
                "status": "skipped",
                "reason": "Odrzucono podczas normalizacji: "
                + (normalizer.last_rejection_reason or "brakujące wymagane pola"),
            })
            continue

        # --- Family pricing: keep only prices for exactly the party we asked for ---
        if requested_party is not None:
            mismatch = _party_mismatch(normalized, requested_party)
            if mismatch:
                skipped_count += 1
                party_rejections[mismatch] += 1
                continue
            normalized.party_key = party_key(
                normalized.adults, normalized.children, normalized.child_ages
            )

        # --- Transport filter: accept all valid TransportTypes ---
        if not isinstance(normalized.transport_type, TransportType):
            logger.debug(
                "[import_service] %s: unhandled transport_type=%s for offer %s",
                provider.value, normalized.transport_type, normalized.external_id,
            )

        store_raw_payload(provider.value, normalized.external_id, raw)

        normalized_count += 1
        seen_offer_ids.add(normalized.external_id)
        if normalized.country:
            seen_countries.add(normalized.country)

        existing = await _find_existing_offer(session, normalized)

        if existing is None:
            offer = _create_offer(session, normalized)
            new_offers.append(offer)
            seen_offers.append(offer)
            store_import_audit_record({
                "external_id": normalized.external_id,
                "hotel": normalized.hotel_name,
                "api_region": str(api_reg),
                "normalized_region": normalized.region or "NONE",
                "db_region": normalized.region or "NONE",
                "status": "saved",
                "reason": "Pomyślnie utworzono nowy rekord w bazie danych",
            })
        else:
            if not existing.is_available:
                reappeared_offers.append(existing)
                _mark_back_in_stock(session, existing)
            price_changed, product_change = _update_offer(existing, normalized)
            seen_offers.append(existing)
            if product_change:
                session.add(OfferEvent(offer_id=existing.id, kind="product_change", details=product_change))
            if price_changed or product_change:
                _record_price_change(session, existing)
            if price_changed:
                updated_offers.append(existing)
            status_val = "updated" if price_changed else "duplicate"
            reason_val = (
                "Rekord już istniał w bazie — zaktualizowano cenę i czas ostatniego widzenia (deduplikacja tożsamości)"
                if price_changed else
                "Identyczny rekord już istnieje w bazie — zaktualizowano czas widzenia (deduplikacja)"
            )
            store_import_audit_record({
                "external_id": normalized.external_id,
                "hotel": normalized.hotel_name,
                "api_region": str(api_reg),
                "normalized_region": normalized.region or "NONE",
                "db_region": existing.region or "NONE",
                "status": status_val,
                "reason": reason_val,
            })

    logger.info(
        "[import_service] %s: normalized=%d, skipped=%d, skipped_transport=%d, new=%d, updated=%d — seen_ids count=%d",
        provider.value, normalized_count, skipped_count, skipped_transport_count,
        len(new_offers), len(updated_offers), len(seen_offer_ids),
    )
    if party_rejections:
        logger.warning(
            "[import_service] %s: offers not priced for the requested party %s: %s",
            provider.value, requested_party.label(), dict(party_rejections),
        )
    if normalizer.rejections:
        logger.info(
            "[import_service] %s: rejected offers by reason: %s",
            provider.value, dict(normalizer.rejections.most_common()),
        )

    await session.flush()  # assigns ids to new offers
    back_again = await _mark_unavailable(
        session, provider, seen_offer_ids, filter_params=filter_params,
        seen_countries=seen_countries, seen_row_ids={o.id for o in seen_offers},
        party=requested_party,
    )

    await session.flush()

    # Offers that were sold out and are bookable again ("Wróciła" badge, watched hotels)
    try:
        await remember_reappeared(session, [*reappeared_offers, *(back_again or [])])
    except Exception:
        logger.exception("[import_service] %s: remembering reappeared offers failed", provider.value)

    # --- Post-import pipeline: deal scores, then alerts on validated deals ---
    if seen_offers:
        try:
            await rescore_countries(session, {o.country for o in seen_offers})
            await session.flush()
        except Exception:
            logger.exception("[import_service] %s: deal scoring failed", provider.value)
        try:
            await evaluate_deal_alerts(session, seen_offers, reappeared=reappeared_offers)
        except Exception:
            logger.exception("[import_service] %s: deal alerts failed", provider.value)

    # --- Pasted links waiting for this provider's offers ---
    try:
        from app.linkwatch.service import resolve_after_import

        await resolve_after_import(session, provider.value)
        await session.flush()
    except Exception:
        logger.exception("[import_service] %s: link watches failed", provider.value)

    # --- Watched offers that disappeared in this import: send plan B once ---
    try:
        from app.deals.plan_b import notify_gone_watched

        await notify_gone_watched(session)
    except Exception:
        logger.exception("[import_service] %s: plan B messages failed", provider.value)

    # --- Run Offer QA Validation & Filter Audit ---
    try:
        await run_qa_audit(session)
    except Exception:
        logger.exception("[import_service] %s: QA audit failed", provider.value)

    logger.info(
        "[import_service] %s import DONE: new=%d, updated=%d, reappeared=%d, skipped=%d, skipped_transport=%d",
        provider.value,
        len(new_offers),
        len(updated_offers),
        len(reappeared_offers),
        skipped_count,
        skipped_transport_count,
    )
    return {
        "fetched": len(raw_offers),
        "new": len(new_offers),
        "updated": len(updated_offers),
        "reappeared": len(reappeared_offers),
        "skipped": skipped_count,
    }


async def _find_existing_offer(
    session: AsyncSession, normalized: NormalizedOffer
) -> Offer | None:
    """Find the row of this offer: by the provider's identity, else by variant identity.

    Providers re-issue ids (e.g. a new ITAKA rate id after a re-price). Matching on the
    variant key (hotel + date + nights + airport + room + board + party) keeps one row,
    and so one price history, per real trip; the row takes over the new provider id.
    """
    stmt = select(Offer).where(
        Offer.provider == normalized.provider.value,
        Offer.external_id == normalized.external_id,
        Offer.departure_date == normalized.departure_date,
        Offer.departure_city == normalized.departure_city,
        Offer.adults == normalized.adults,
        Offer.children == normalized.children,
        Offer.party_key == normalized.party_key,
        Offer.transport_type == normalized.transport_type.value,
    )
    result = await session.execute(stmt)
    found = result.scalar_one_or_none()
    if found is not None:
        return found
    # Only ITAKA re-issues ids for the same trip. Other providers' ids already encode the
    # variant (and Wakacje.pl's the tour operator, which the variant key does not), so a
    # fallback there would merge independently bookable offers.
    if normalized.provider.value not in VARIANT_TAKEOVER_PROVIDERS:
        return None

    vkey = variant_key_for(normalized)
    by_variant = (
        await session.execute(
            select(Offer)
            .where(
                Offer.provider == normalized.provider.value,
                Offer.variant_key == vkey,
                Offer.party_key == normalized.party_key,
                Offer.transport_type == normalized.transport_type.value,
            )
            .order_by(Offer.is_available.desc(), Offer.last_seen_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if by_variant is None:
        return None
    # taking over the new provider id must not collide with another row's identity
    clash = (
        await session.execute(
            select(Offer.id).where(
                Offer.provider == normalized.provider.value,
                Offer.external_id == normalized.external_id,
                Offer.departure_date == normalized.departure_date,
                Offer.departure_city == normalized.departure_city,
                Offer.adults == normalized.adults,
                Offer.children == normalized.children,
                Offer.party_key == normalized.party_key,
            )
        )
    ).first()
    if clash is not None:
        return None
    by_variant.external_id = normalized.external_id
    return by_variant


def _party_keys(party: Party) -> list[str]:
    """Every party_key prices for ``party`` can carry on departures in the next ~2 years."""
    today = datetime.now(timezone.utc).date()
    keys = {k for _, _, k in party_key_periods(party, today - timedelta(days=1), today + timedelta(days=800))}
    return sorted(keys)


def _party_mismatch(normalized: NormalizedOffer, party: Party) -> str | None:
    """Why this offer is not a price for the requested party (None = it is).

    Agencies may ignore the participants in a URL (e.g. after a site change) and fall
    back to 2 adults. Such prices must not be stored as family prices."""
    if normalized.adults != party.adults or normalized.children != party.children:
        return f"priced for {normalized.adults}+{normalized.children}"
    if party.children and normalized.child_ages is None:
        return "children's ages not confirmed by the provider"
    if party.children and normalized.child_ages != party.ages_on(normalized.departure_date):
        return "children's ages differ from the request"
    return None


def _create_offer(session: AsyncSession, normalized: NormalizedOffer) -> Offer:
    """Insert a new offer and its initial price history record."""
    now = datetime.now(timezone.utc)
    offer = Offer(
        external_id=normalized.external_id,
        provider=normalized.provider.value,
        title=normalized.title,
        country=normalized.country,
        region=normalized.region,
        city=normalized.city,
        hotel_name=normalized.hotel_name,
        hotel_stars=normalized.hotel_stars,
        hotel_rating=normalized.hotel_rating,
        departure_date=normalized.departure_date,
        return_date=normalized.return_date,
        duration_nights=normalized.duration_nights,
        departure_city=normalized.departure_city,
        adults=normalized.adults,
        children=normalized.children,
        party_key=normalized.party_key,
        child_ages=normalized.child_ages,
        meal_type=normalized.meal_type.value,
        transport_type=normalized.transport_type.value,
        price_total=normalized.price_total,
        price_per_person=normalized.price_per_person,
        currency=normalized.currency,
        offer_url=normalized.offer_url,
        image_url=normalized.image_url,
        review_count=normalized.review_count,
        review_source=normalized.review_source,
        review_details=normalized.review_details,
        outbound_time=normalized.outbound_time,
        return_time=normalized.return_time,
        hotel_code=normalized.hotel_code,
        room_code=normalized.room_code,
        hotel_lat=normalized.hotel_lat,
        hotel_lon=normalized.hotel_lon,
        hotel_features=normalized.hotel_features,
        hotel_tags=normalized.hotel_features,
        arrival_airport=normalized.arrival_airport,
        variant_key=variant_key_for(normalized),
        product_fp=product_fp_for(normalized),
        is_available=True,
        availability_status="available",
        first_seen_at=now,
        last_seen_at=now,
    )
    session.add(offer)

    price_record = PriceHistory(
        offer=offer,
        price_total=normalized.price_total,
        price_per_person=normalized.price_per_person,
        product_fp=offer.product_fp,
    )
    session.add(price_record)

    return offer


VARIANT_TAKEOVER_PROVIDERS = {Provider.ITAKA.value}

_PRODUCT_FIELDS = ("return_date", "duration_nights", "meal_type", "room_code", "outbound_time", "return_time")


def _product_view(obj) -> dict:
    out = {}
    for f in _PRODUCT_FIELDS:
        v = getattr(obj, f, None)
        v = getattr(v, "value", v)
        out[f] = v.isoformat() if hasattr(v, "isoformat") else v
    return out


def _update_offer(existing: Offer, normalized: NormalizedOffer) -> tuple[bool, dict | None]:
    """Update an existing offer with fresh data.

    Returns (price_changed, product_change). product_change describes what changed when
    the variant or its product fingerprint moved (then prices before and after must not
    be compared as a price drop/rise), else None.
    """
    now = datetime.now(timezone.utc)

    price_changed = (
        existing.price_total != normalized.price_total
        or existing.price_per_person != normalized.price_per_person
    )
    new_vkey = variant_key_for(normalized)
    new_fp = product_fp_for(normalized)
    if existing.product_fp is None:
        # first v2 import of a migrated row: its old history belongs to the product it
        # had then, which is the current one; stamp it so a later change has a boundary
        # pre-v2 rows have no hotel/room codes; take them from this import so the
        # stamp differs from today's fingerprint only if the product really changed
        existing.hotel_code = existing.hotel_code or normalized.hotel_code
        existing.room_code = existing.room_code or normalized.room_code
        old_fp = product_fp_for(existing)
        for row in existing.price_history or []:
            if row.product_fp is None:
                row.product_fp = old_fp
        existing.product_fp = old_fp
    product_change = None
    if (existing.product_fp and existing.product_fp != new_fp) or (
        existing.variant_key and existing.variant_key != new_vkey
    ):
        before, after = _product_view(existing), _product_view(normalized)
        product_change = {
            "from": {k: v for k, v in before.items() if before[k] != after[k]},
            "to": {k: v for k, v in after.items() if before[k] != after[k]},
            "variant_changed": bool(existing.variant_key and existing.variant_key != new_vkey),
        }

    existing.title = normalized.title
    existing.country = normalized.country
    existing.region = normalized.region
    existing.city = normalized.city
    existing.hotel_name = normalized.hotel_name
    existing.hotel_stars = normalized.hotel_stars
    existing.hotel_rating = normalized.hotel_rating
    existing.return_date = normalized.return_date
    existing.duration_nights = normalized.duration_nights
    existing.meal_type = normalized.meal_type.value
    existing.transport_type = normalized.transport_type.value
    existing.price_total = normalized.price_total
    existing.price_per_person = normalized.price_per_person
    existing.currency = normalized.currency
    existing.offer_url = normalized.offer_url
    existing.image_url = normalized.image_url
    existing.review_count = normalized.review_count
    existing.review_source = normalized.review_source
    existing.review_details = normalized.review_details
    existing.outbound_time = normalized.outbound_time
    existing.return_time = normalized.return_time
    existing.hotel_code = normalized.hotel_code or existing.hotel_code
    existing.room_code = normalized.room_code
    existing.child_ages = normalized.child_ages
    # hotel facts: keep what we had when this import doesn't say (beach/transfer/tag union
    # come from app.hotels.places, not from the import)
    if normalized.hotel_lat is not None and normalized.hotel_lon is not None:
        existing.hotel_lat, existing.hotel_lon = normalized.hotel_lat, normalized.hotel_lon
    if normalized.hotel_features is not None:
        existing.hotel_features = normalized.hotel_features
        if not existing.hotel_tags:
            existing.hotel_tags = normalized.hotel_features
    existing.arrival_airport = normalized.arrival_airport or existing.arrival_airport
    existing.variant_key = new_vkey
    existing.product_fp = new_fp
    existing.is_available = True
    existing.availability_status = "available"
    existing.unavailable_since = None
    existing.last_seen_at = now

    return price_changed, product_change


def _record_price_change(session: AsyncSession, offer: Offer) -> None:
    """Record a new price history entry after a price change."""
    record = PriceHistory(
        offer=offer,
        price_total=offer.price_total,
        price_per_person=offer.price_per_person,
        product_fp=offer.product_fp,
    )
    session.add(record)


def _mark_back_in_stock(session: AsyncSession, offer: Offer) -> None:
    gone_since = offer.unavailable_since
    session.add(
        OfferEvent(
            offer_id=offer.id,
            kind="back_in_stock",
            details={
                "was": offer.availability_status,
                "gone_since": gone_since.isoformat() if gone_since else None,
            },
        )
    )


async def _mark_unavailable(
    session: AsyncSession,
    provider: Provider,
    seen_ids: set[str],
    filter_params: dict | None = None,
    seen_countries: set[str] | None = None,
    seen_row_ids: set | None = None,
    party: Party | None = None,
) -> list[Offer]:
    """Mark offers not present in this import as unavailable within the import scope.

    The scope is the requested country filter. Without one (e.g. a provider's
    default listing), it is limited to the countries actually seen in this
    import, so importing one country never hides offers from other countries.

    With seen_row_ids (what run_import passes) a row stays available only if
    that exact row (hotel + date + airport + travellers) was seen; other
    dates of the same hotel are not "confirmed" just because the hotel
    appeared. Reappeared rows are then detected by run_import itself.

    Without seen_row_ids it falls back to matching by external_id and also
    detects offers that reappeared. Returns list of reappeared offers.
    """
    reappeared: list[Offer] = []

    if not seen_ids:
        logger.warning("[%s] No offers seen in this import, skipping availability update.", provider.value)
        return reappeared

    if seen_row_ids is not None:
        return await _mark_unavailable_rows(
            session, provider, seen_row_ids, filter_params, seen_countries, party
        )

    # Find reappeared offers (were unavailable, now seen again)
    reappear_stmt = select(Offer).where(
        Offer.provider == provider.value,
        Offer.is_available.is_(False),
        Offer.external_id.in_(seen_ids),
    )
    reappear_result = await session.execute(reappear_stmt)
    for offer in reappear_result.scalars().all():
        offer.is_available = True
        reappeared.append(offer)

    if reappeared:
        logger.info("[%s] %d offers marked as available again.", provider.value, len(reappeared))

    # Mark disappeared offers ONLY within the target filter scope
    from app.core.countries import normalize_country_name
    stmt = select(Offer).where(
        Offer.provider == provider.value,
        Offer.is_available.is_(True),
        Offer.external_id.notin_(seen_ids),
    )

    requested = (filter_params or {}).get("country")
    if isinstance(requested, str):
        requested = [requested]
    requested_set = {normalize_country_name(c) for c in (requested or []) if c}
    seen_set = (
        {normalize_country_name(c) for c in seen_countries} if seen_countries is not None else None
    )

    if requested_set and seen_set is not None:
        # Providers may fetch only some of the requested countries; never touch
        # a requested country we did not actually receive offers for.
        scope = requested_set & seen_set
    elif requested_set:
        scope = requested_set
    else:
        scope = seen_set or set()

    if not scope:
        logger.warning(
            "[%s] No country scope for this import (requested=%s, seen=%s), "
            "skipping availability update.",
            provider.value, sorted(requested_set), sorted(seen_set or []),
        )
        return reappeared

    stmt = stmt.where(Offer.country.in_(sorted(scope)))
    scope_description = f"countries={sorted(scope)}"

    logger.debug("[%s] Running unavailability check with scope: %s", provider.value, scope_description)
    
    result = await session.execute(stmt)
    disappeared = result.scalars().all()

    for offer in disappeared:
        offer.is_available = False

    if disappeared:
        logger.info(
            "[%s] Marked %d offers as unavailable (Scope: %s)",
            provider.value,
            len(disappeared),
            scope_description,
        )

    return reappeared


async def _mark_unavailable_rows(
    session: AsyncSession,
    provider: Provider,
    seen_row_ids: set,
    filter_params: dict | None,
    seen_countries: set[str] | None,
    party: Party | None = None,
) -> list[Offer]:
    from app.core.countries import normalize_country_name

    requested = (filter_params or {}).get("country")
    if isinstance(requested, str):
        requested = [requested]
    requested_set = {normalize_country_name(c) for c in (requested or []) if c}
    seen_set = {normalize_country_name(c) for c in (seen_countries or set())}
    scope = (requested_set & seen_set) if requested_set else seen_set
    if not scope:
        logger.warning("[%s] No country scope, skipping availability update.", provider.value)
        return []
    stmt = select(Offer).where(
        Offer.provider == provider.value,
        Offer.is_available.is_(True),
        Offer.country.in_(sorted(scope)),
    )
    # An import only answers for its own party: the default listing for default rows,
    # a family search for that family's rows. Otherwise each import would mark the
    # other's offers as sold out.
    if party is None:
        stmt = stmt.where(Offer.party_key == "")
    else:
        # Only this family's own keys: another profile's family with the same number of
        # children but other ages is imported separately and must not be marked gone.
        stmt = stmt.where(
            Offer.party_key != "",
            Offer.party_key.in_(_party_keys(party)),
        )
    if seen_row_ids:
        stmt = stmt.where(Offer.id.notin_(list(seen_row_ids)))
    gone = (await session.execute(stmt)).scalars().all()
    still_listed = set()
    if seen_row_ids:
        still_listed = {
            (row.hotel_code or row.hotel_name, row.country)
            for row in (
                await session.execute(
                    select(Offer.hotel_code, Offer.hotel_name, Offer.country).where(
                        Offer.id.in_(list(seen_row_ids))
                    )
                )
            ).all()
        }
    now = datetime.now(timezone.utc)
    for offer in gone:
        offer.is_available = False
        if offer.departure_date <= now.date():
            status = "departed"
        elif (offer.hotel_code or offer.hotel_name, offer.country) in still_listed:
            status = "gone_variant"  # hotel still sold, this date/airport/board is not: likely sold out
        else:
            status = "gone_hotel"  # whole hotel missing: withdrawn or outside this import
        offer.availability_status = status
        offer.unavailable_since = now
        session.add(OfferEvent(offer_id=offer.id, kind="gone", details={"status": status}))
    if gone:
        logger.info(
            "[%s] Marked %d offers as unavailable (countries=%s)",
            provider.value, len(gone), sorted(scope),
        )
    return []

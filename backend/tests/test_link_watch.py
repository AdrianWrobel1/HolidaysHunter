"""Paste a link and watch: URL parsing on real agency links, matching, page reading, API."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete, select

from app.core.airports import canonical_airport
from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.linkwatch.links import LinkError, parse_offer_link
from app.linkwatch.page import PageResult, parse_offer_page
from app.linkwatch.service import add_link, check_link, resolve_after_import
from app.main import app
from app.models.enums import Provider
from app.models.link_watch import LinkWatch
from app.models.offer import Offer
from app.models.watchlist import OfferWatchlist
from tests.test_golden_pages import SOURCES, _html


def _golden():
    for provider, src in SOURCES.items():
        for raw in src.parse(_html(provider)):
            o = src.normalizer.normalize(raw)
            if o and o.offer_url:
                yield provider, o


def test_every_golden_link_parses_consistently():
    n = 0
    for provider, o in _golden():
        link = parse_offer_link(o.offer_url)
        assert link.provider == provider
        if link.external_id:
            assert link.external_id == o.external_id
        if link.external_id_prefix:
            assert o.external_id.startswith(link.external_id_prefix)
        if link.url_key:
            assert any(k in o.offer_url for k in link.url_key_variants())
        if link.departure_date:
            assert link.departure_date == o.departure_date
        if link.nights:
            assert link.nights == o.duration_nights
        if link.airport:
            assert link.airport == canonical_airport(o.departure_city)
        if link.adults:
            assert link.adults == o.adults
        n += 1
    assert n == 55


def test_itaka_link_details():
    link = parse_offer_link(
        "Patrz: https://www.itaka.pl/wczasy/egipt/marsa-alam/hotel-casa-mare-resort-ex-royal-tulip-beach-resort,RMFTULR/"
        "?id=CgVJdGFrYRIEVklUWBoDUExOIgdSTUZUVUxSKAQ6BFo1MDBCBgiAkKPYBkoGCICFyNgGUAJiBQoDS1RXagUKA1JNRnIDCgE2egUKA1JNRoIB"
        "BQoDS1RXigEDCgE2kgEGCICQo9gGmgEGCICFyNgGogEFCgNESFOqAQMKAUHiAQkKB1Jlc2FiZWXqAQkKB1Jlc2FiZWXyAQkKB1Jlc2FiZWU%253D"
    )
    assert link.provider == Provider.ITAKA and link.hotel_code == "RMFTULR"
    assert link.external_id.endswith("=") and link.departure_date == date(2026, 11, 27)
    assert link.nights == 7 and link.airport == "Katowice" and link.adults == 2


def test_tui_and_wakacje_details():
    tui = parse_offer_link(
        "https://www.tui.pl/wypoczynek/malta/luna-holiday-complex-mla17012/OfferCodeWS/"
        "WMIMLA20261210062020261210202612161120L06MLA170127B2UA02ROU7B2A02FCMM"
    )
    assert (tui.airport, tui.departure_date, tui.return_date, tui.nights) == (
        "Warszawa-Modlin", date(2026, 12, 10), date(2026, 12, 16), 6)
    assert tui.hotel_code == "MLA17012"
    wak = parse_offer_link(
        "www.wakacje.pl/oferty/turcja/riwiera-turecka/side/club-side-coast-15957.html?od-2027-10-20,7-dni,all-inclusive,z-bydgoszczy"
    )
    assert wak.external_id_prefix == "wak:15957:2027-10-20:7n:"
    assert (wak.airport, wak.meal_type) == ("Bydgoszcz", "all_inclusive")


def test_rainbow_travellers_from_birth_dates():
    link = parse_offer_link(
        "https://r.pl/medusa?unikalnyKluczOferty=AoEM%3D&wiek=1990-01-01&wiek=1992-05-05&wiek=2018-03-03"
    )
    assert link.adults == 2 and link.children == 1 and link.child_ages and link.child_ages[0] < 18


@pytest.mark.parametrize("bad", ["hello", "https://www.booking.com/hotel/x.html", "https://www.tui.pl/"])
def test_bad_links(bad):
    with pytest.raises(LinkError):
        parse_offer_link(bad)


def test_page_parser_finds_offer_in_page_state():
    """The page reader picks the linked offer out of a page that carries many."""
    for provider in SOURCES:
        offers = [o for p, o in _golden() if p == provider]
        target = offers[len(offers) // 2]
        res = parse_offer_page(_html(provider), parse_offer_link(target.offer_url))
        assert res.ok and res.offer is not None, provider
        assert res.offer.departure_date == target.departure_date
        if provider in (Provider.ITAKA, Provider.TUI):
            assert res.offer.external_id == target.external_id


def test_page_parser_jsonld_and_gone():
    link = parse_offer_link("https://www.tui.pl/wypoczynek/grecja/kreta/hotel-x-her12345/OfferCodeWS/KTWHER20270601060020270601202706080700L07HER12345")
    html = '<script type="application/ld+json">{"@type":"Hotel","name":"Hotel X","offers":{"price":"2 499","priceCurrency":"PLN"}}</script>'
    res = parse_offer_page(html, link)
    assert res.ok and res.offer is None and res.price_hint == Decimal("2499") and res.title == "Hotel X"
    gone = parse_offer_page("<p>Ta oferta jest już niedostępna</p>", link)
    assert gone.ok and gone.available is False


# --- DB --------------------------------------------------------------------------------------


@pytest.fixture
async def session():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    tag = uuid.uuid4().hex[:8]
    async with async_session_factory() as s:
        yield s, tag
        await s.rollback()
        await s.execute(delete(LinkWatch).where(LinkWatch.url.contains(tag)))
        await s.execute(delete(Offer).where(Offer.country == f"Linkland{tag}"))
        await s.commit()


def _offer(tag, *, external_id, url, dep, nights=7, price=2000, provider="tui", city="Katowice", available=True):
    now = datetime.now(UTC)
    return Offer(
        external_id=external_id, provider=provider, title="Hotel Test", country=f"Linkland{tag}", region="R",
        hotel_name="Hotel Test", hotel_stars=4, hotel_rating=8.0, departure_date=dep,
        return_date=dep + timedelta(days=nights), duration_nights=nights, departure_city=city, adults=2,
        children=0, meal_type="all_inclusive", transport_type="flight", price_total=Decimal(price) * 2,
        price_per_person=Decimal(price), offer_url=url, is_available=available,
        first_seen_at=now, last_seen_at=now,
    )


def _tui_url(tag: str, dep: date) -> tuple[str, str]:
    code = f"KTWHER{dep:%Y%m%d}0600{dep:%Y%m%d}{dep + timedelta(days=7):%Y%m%d}0700L07HER{int(tag, 16) % 99999}X{tag}"
    return code, f"https://www.tui.pl/wypoczynek/grecja/kreta/hotel-test-{tag}-her{int(tag, 16) % 99999}/OfferCodeWS/{code}"


async def _no_page(_link):
    raise AssertionError("page must not be read when the offer is imported")


async def test_exact_match_adds_to_watchlist(session):
    s, tag = session
    dep = datetime.now(UTC).date() + timedelta(days=60)
    code, url = _tui_url(tag, dep)
    offer = _offer(tag, external_id=code, url=url, dep=dep)
    s.add(offer)
    await s.flush()
    watch, created = await add_link(s, url, read_page=_no_page)
    assert created and watch.status == "matched" and watch.match_kind == "exact"
    assert watch.offer_id == offer.id and watch.last_price_per_person == Decimal(2000)
    assert (await s.execute(select(OfferWatchlist).where(OfferWatchlist.offer_id == offer.id))).scalar_one()
    again, created2 = await add_link(s, url, read_page=_no_page)
    assert again.id == watch.id and not created2
    # price moves in the next import -> new price point
    offer.price_per_person = Decimal(1800)
    await check_link(s, watch, read_page=_no_page)
    assert [p.price_per_person for p in watch.prices] == [Decimal(2000), Decimal(1800)]
    assert watch.min_price_per_person == Decimal(1800)
    await s.execute(delete(OfferWatchlist).where(OfferWatchlist.offer_id == offer.id))


async def test_unknown_link_reads_page_then_matches_after_import(session):
    s, tag = session
    dep = datetime.now(UTC).date() + timedelta(days=60)
    code, url = _tui_url(tag, dep)
    sent: list[str] = []

    async def page(_link):
        return PageResult(True, price_hint=Decimal(2600), title="Hotel Test", available=True)

    watch, _ = await add_link(s, url, read_page=page)
    assert watch.status == "pending" and watch.match_kind == "page_hint"
    assert watch.last_price_per_person == Decimal(2600) and watch.offer_id is None

    # an import brings the same trip under another code (same hotel, date, nights, airport)
    other = _offer(tag, external_id=code + "Z", url=url.replace(code, code + "Z"), dep=dep, price=2400)
    s.add(other)
    await s.flush()
    assert await resolve_after_import(s, "tui") >= 1
    assert watch.offer_id == other.id and watch.match_kind == "same_trip" and watch.status == "matched"
    assert watch.last_price_per_person == Decimal(2400)
    assert not sent
    await s.execute(delete(OfferWatchlist).where(OfferWatchlist.offer_id == other.id))


async def test_page_only_watch_alerts_on_drop(session):
    s, tag = session
    dep = datetime.now(UTC).date() + timedelta(days=60)
    _, url = _tui_url(tag, dep)
    prices = iter([Decimal(3000), Decimal(2700)])
    from app.providers.schemas import NormalizedOffer

    async def page(link):
        p = next(prices)
        o = NormalizedOffer(
            external_id="x", provider=Provider.TUI, title="Hotel Test", country="Grecja", hotel_name="Hotel Test",
            departure_date=dep, return_date=dep + timedelta(days=7), duration_nights=7, departure_city="Katowice",
            adults=2, meal_type="all_inclusive", transport_type="flight", price_total=p * 2, price_per_person=p,
        )
        return PageResult(True, offer=o, available=True)

    watch, _ = await add_link(s, url, read_page=page)
    assert watch.match_kind == "page" and watch.last_notified_price == Decimal(3000)
    sent: list[str] = []

    async def sender(text, _markup):
        sent.append(text)
        return True

    await check_link(s, watch, read_page=page, sender=sender, force_page=True)
    assert watch.last_price_per_person == Decimal(2700) and len(sent) == 1 and "2700" in sent[0]
    assert watch.last_notified_price == Decimal(2700)


async def test_api_add_list_delete(session):
    s, tag = session
    dep = datetime.now(UTC).date() + timedelta(days=50)
    code, url = _tui_url(tag, dep)
    s.add(_offer(tag, external_id=code, url=url, dep=dep, price=1999))
    await s.commit()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/api/links/preview", json={"url": url})
        assert r.status_code == 200 and r.json()["match_kind"] == "exact"
        r = await c.post("/api/links", json={"url": url, "target_pp": 1800})
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["status"] == "matched" and body["offer"]["price_per_person"] == "1999.00"
        assert body["target_price_per_person"] == "1800.00"
        r = await c.get("/api/links")
        assert any(w["id"] == body["id"] for w in r.json())
        r = await c.post("/api/links", json={"url": "https://example.com/x"})
        assert r.status_code == 422 and "ITAKA" in r.json()["detail"]
        r = await c.delete(f"/api/links/{body['id']}")
        assert r.status_code == 204


# --- review fixes ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        "http://itaka.pl:80@127.0.0.1:8080/wczasy/test,HOTEL/",
        "https://user:pw@www.itaka.pl/wczasy/a/b/hotel,CODE/",
        "https://www.itaka.pl:8443/wczasy/a/b/hotel,CODE/",
        "https://itaka.pl.evil.com/wczasy/a/b/hotel,CODE/",
    ],
)
def test_links_to_other_hosts_are_refused(bad):
    with pytest.raises(LinkError):
        parse_offer_link(bad)


def test_itaka_id_decoding_terminates():
    link = parse_offer_link("https://www.itaka.pl/wczasy/a/b/hotel,CODE/?id=%25")
    assert link.external_id == "%"


async def test_fetch_refuses_redirect_to_internal_host():
    from app.linkwatch.page import fetch_html

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.itaka.pl":
            return httpx.Response(302, headers={"location": "http://127.0.0.1:8000/admin"})
        raise AssertionError("internal host must not be requested")

    from app.linkwatch.page import _agency_only

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), follow_redirects=True, event_hooks={"request": [_agency_only]}
    ) as client:
        with pytest.raises(httpx.UnsupportedProtocol):
            await fetch_html("https://www.itaka.pl/wczasy/a/b/hotel,CODE/", client)


def test_page_candidate_of_another_hotel_is_ignored():
    from app.providers.schemas import NormalizedOffer
    from app.linkwatch.page import match_score

    link = parse_offer_link(
        "https://www.wakacje.pl/oferty/turcja/side/club-side-coast-15957.html?od-2027-10-20,7-dni,z-katowic"
    )
    other = NormalizedOffer(
        external_id="wak:99999:2027-10-20:7n:KTW:all-inclusive:X", provider=Provider.WAKACJE_PL, title="Inny",
        country="Turcja", hotel_name="Inny", departure_date=date(2027, 10, 20), return_date=date(2027, 10, 27),
        duration_nights=7, departure_city="Katowice", adults=2, meal_type="all_inclusive", transport_type="flight",
        price_total=Decimal(4000), price_per_person=Decimal(2000),
        offer_url="https://www.wakacje.pl/oferty/turcja/side/inny-99999.html",
    )
    assert match_score(other, link) == -1


async def test_wakacje_prefix_match_respects_airport(session):
    s, tag = session
    dep = datetime.now(UTC).date() + timedelta(days=70)
    hid = str(int(tag, 16) % 10_000_000)
    s.add(_offer(tag, external_id=f"wak:{hid}:{dep}:7n:WAW:all-inclusive:X", provider="wakacje_pl",
                 url=f"https://www.wakacje.pl/oferty/x/hotel-{tag}-{hid}.html", dep=dep, city="Warszawa"))
    await s.flush()
    from app.linkwatch.service import find_offer

    link = parse_offer_link(f"https://www.wakacje.pl/oferty/x/hotel-{tag}-{hid}.html?od-{dep},7-dni,z-katowic")
    assert await find_offer(s, link) == (None, None)
    link = parse_offer_link(f"https://www.wakacje.pl/oferty/x/hotel-{tag}-{hid}.html?od-{dep},7-dni,z-warszawy")
    offer, kind = await find_offer(s, link)
    assert offer is not None and kind == "same_trip"


async def test_target_alert_for_imported_match(session):
    s, tag = session
    dep = datetime.now(UTC).date() + timedelta(days=60)
    code, url = _tui_url(tag, dep)
    offer = _offer(tag, external_id=code, url=url, dep=dep, price=2000)
    s.add(offer)
    await s.flush()
    watch, _ = await add_link(s, url, read_page=_no_page, target_pp=Decimal(1995))
    sent: list[str] = []

    async def sender(text, _markup):
        sent.append(text)
        return True

    await check_link(s, watch, read_page=_no_page, sender=sender)
    assert not sent  # 2000 > 1995
    offer.price_per_person = Decimal(1990)
    await check_link(s, watch, read_page=_no_page, sender=sender)
    assert len(sent) == 1 and "1990" in sent[0]
    await check_link(s, watch, read_page=_no_page, sender=sender)
    assert len(sent) == 1  # same price: no repeat
    await s.execute(delete(OfferWatchlist).where(OfferWatchlist.offer_id == offer.id))


async def test_price_hint_is_not_an_alert_baseline(session):
    s, tag = session
    dep = datetime.now(UTC).date() + timedelta(days=60)
    _, url = _tui_url(tag, dep)
    from app.providers.schemas import NormalizedOffer

    async def hint(_link):
        return PageResult(True, price_hint=Decimal(6000), available=True)  # maybe a total for two

    async def trusted(_link):
        o = NormalizedOffer(
            external_id="x", provider=Provider.TUI, title="Hotel Test", country="Grecja", hotel_name="Hotel Test",
            departure_date=dep, return_date=dep + timedelta(days=7), duration_nights=7, departure_city="Katowice",
            adults=2, meal_type="all_inclusive", transport_type="flight", price_total=Decimal(6000),
            price_per_person=Decimal(3000),
        )
        return PageResult(True, offer=o, available=True)

    sent: list[str] = []

    async def sender(text, _m):
        sent.append(text)
        return True

    watch, _ = await add_link(s, url, read_page=hint)
    await check_link(s, watch, read_page=trusted, sender=sender, force_page=True)
    assert not sent and watch.last_notified_price == Decimal(3000)


async def test_hotel_link_gets_drop_alerts(session):
    s, tag = session
    dep = datetime.now(UTC).date() + timedelta(days=60)
    hotel_url = f"https://www.tui.pl/wypoczynek/grecja/kreta/hotel-test-{tag}-her{int(tag, 16) % 99999}"
    code, url = _tui_url(tag, dep)
    offer = _offer(tag, external_id=code, url=url, dep=dep, price=3000)
    s.add(offer)
    await s.flush()
    sent: list[str] = []

    async def sender(text, _m):
        sent.append(text)
        return True

    watch, _ = await add_link(s, hotel_url, read_page=_no_page)
    assert watch.match_kind == "same_hotel" and watch.status == "hotel"
    await check_link(s, watch, read_page=_no_page, sender=sender)
    assert not sent
    cheaper = _offer(tag, external_id=code + "B", url=url + "B", dep=dep + timedelta(days=7), price=2700)
    s.add(cheaper)
    await s.flush()
    await check_link(s, watch, read_page=_no_page, sender=sender)
    assert watch.offer_id == cheaper.id and len(sent) == 1 and "2700" in sent[0]


async def test_page_alerts_after_imported_row_is_gone(session):
    s, tag = session
    dep = datetime.now(UTC).date() + timedelta(days=60)
    code, url = _tui_url(tag, dep)
    offer = _offer(tag, external_id=code, url=url, dep=dep, price=3000)
    s.add(offer)
    await s.flush()
    watch, _ = await add_link(s, url, read_page=_no_page)
    offer.is_available = False
    from app.providers.schemas import NormalizedOffer

    prices = iter([Decimal(3000), Decimal(2600)])

    async def page(_link):
        p = next(prices)
        o = NormalizedOffer(
            external_id=code, provider=Provider.TUI, title="Hotel Test", country="Grecja", hotel_name="Hotel Test",
            departure_date=dep, return_date=dep + timedelta(days=7), duration_nights=7, departure_city="Katowice",
            adults=2, meal_type="all_inclusive", transport_type="flight", price_total=p * 2, price_per_person=p,
        )
        return PageResult(True, offer=o, available=True)

    sent: list[str] = []

    async def sender(text, _m):
        sent.append(text)
        return True

    await check_link(s, watch, read_page=page, sender=sender, force_page=True)
    await check_link(s, watch, read_page=page, sender=sender, force_page=True)
    assert len(sent) == 1 and "2600" in sent[0]
    await s.execute(delete(OfferWatchlist).where(OfferWatchlist.offer_id == offer.id))


async def test_hotel_watch_does_not_expire_with_its_departure(session):
    from app.linkwatch.service import check_all

    s, tag = session
    hotel_url = f"https://www.tui.pl/wypoczynek/grecja/kreta/hotel-test-{tag}-her{int(tag, 16) % 99999}"
    dep = datetime.now(UTC).date() + timedelta(days=60)
    code, url = _tui_url(tag, dep)
    s.add(_offer(tag, external_id=code, url=url, dep=dep))
    await s.flush()
    watch, _ = await add_link(s, hotel_url, read_page=_no_page)
    await check_all(s, read_page=None, now=datetime.now(UTC) + timedelta(days=61))
    assert watch.active


async def test_wakacje_match_respects_date_and_meal(session):
    from app.linkwatch.service import find_offer

    s, tag = session
    dep = datetime.now(UTC).date() + timedelta(days=80)
    hid = str(int(tag, 16) % 10_000_000 + 7)
    base = f"https://www.wakacje.pl/oferty/x/hotel-{tag}-{hid}.html"
    other_day = _offer(tag, external_id=f"wak:{hid}:{dep + timedelta(days=1)}:7n:KTW:all-inclusive:X",
                       provider="wakacje_pl", url=base, dep=dep + timedelta(days=1), price=1000)
    bb = _offer(tag, external_id=f"wak:{hid}:{dep}:7n:KTW:sniadania:X", provider="wakacje_pl", url=base, dep=dep, price=1100)
    bb.meal_type = "bed_and_breakfast"
    s.add_all([other_day, bb])
    await s.flush()
    # date without nights: the other day must not match
    assert await find_offer(s, parse_offer_link(f"{base}?od-{dep},z-katowic,sniadania")) == (bb, "same_trip")
    # all inclusive asked, only breakfast on that day -> no match
    assert await find_offer(s, parse_offer_link(f"{base}?od-{dep},7-dni,all-inclusive,z-katowic")) == (None, None)


def test_page_candidate_with_other_meal_plan_is_ignored():
    from app.linkwatch.page import match_score
    from app.providers.schemas import NormalizedOffer

    link = parse_offer_link(
        "https://www.wakacje.pl/oferty/turcja/side/club-side-coast-15957.html?od-2027-10-20,7-dni,all-inclusive,z-katowic"
    )
    kw = dict(
        external_id="wak:15957:2027-10-20:7n:KTW:sniadania:X", provider=Provider.WAKACJE_PL, title="Club Side Coast",
        country="Turcja", hotel_name="Club Side Coast", departure_date=date(2027, 10, 20),
        return_date=date(2027, 10, 27), duration_nights=7, departure_city="Katowice", adults=2,
        transport_type="flight", price_total=Decimal(4000), price_per_person=Decimal(2000),
    )
    assert match_score(NormalizedOffer(meal_type="bed_and_breakfast", **kw), link) == -1
    assert match_score(NormalizedOffer(meal_type="all_inclusive", **kw), link) > 0


def test_wakacje_links_with_different_dates_get_different_keys():
    from app.linkwatch.service import link_key

    a = parse_offer_link("https://www.wakacje.pl/oferty/x/hotel-15957.html?od-2027-10-20,z-bydgoszczy")
    b = parse_offer_link("https://www.wakacje.pl/oferty/x/hotel-15957.html?od-2027-10-27,z-bydgoszczy")
    assert link_key(a) != link_key(b)


def test_wakacje_page_without_price_basis_is_not_trusted():
    import json as _json

    link = parse_offer_link("https://www.wakacje.pl/oferty/x/club-side-coast-15957.html?od-2027-10-20,7-dni,z-katowic")
    state = {"props": {"pageProps": {"offer": {
        "id": 15957, "departureDate": "2027-10-20", "returnDate": "2027-10-27", "durationNights": 7, "price": 6000,
    }}}}
    html = f'<script id="__NEXT_DATA__" type="application/json">{_json.dumps(state)}</script>'
    res = parse_offer_page(html, link)
    assert res.offer is None


async def test_check_all_reads_longest_unchecked_pages_first(session, monkeypatch):
    from app.linkwatch import service
    from app.linkwatch.service import check_all

    s, tag = session
    now = datetime.now(UTC)
    _, url_a = _tui_url(tag, now.date() + timedelta(days=50))
    _, url_b = _tui_url(tag, now.date() + timedelta(days=51))
    async def blocked(_link):
        return PageResult(False, reason="blocked")

    a, _ = await add_link(s, url_a, read_page=blocked)
    b, _ = await add_link(s, url_b, read_page=blocked)
    a.last_checked_at = now - timedelta(hours=7)
    b.last_checked_at = None
    await s.flush()
    monkeypatch.setattr(service, "MAX_PAGE_READS_PER_RUN", 1)
    read: list[str] = []

    async def reader(link):
        read.append(link.url)
        return await blocked(link)

    await check_all(s, read_page=reader, now=now)
    assert [u for u in read if tag in u] == [url_b]


def test_wakacje_page_candidate_of_another_hotel_gets_no_identity(monkeypatch):
    from app.linkwatch import page as page_mod
    from app.providers.schemas import NormalizedOffer

    link = parse_offer_link("https://www.wakacje.pl/oferty/turcja/side/club-side-coast-15957.html?od-2027-10-20,7-dni,z-katowic")
    monkeypatch.setattr(page_mod, "_search_page_raw", lambda _h, _p: [{"id": 15957}, {"id": 4242}])
    monkeypatch.setattr(page_mod, "_state", lambda _h, _p: None)
    cands = page_mod._candidates("<html></html>", link)
    assert cands[0]["_href"] == link.url and not cands[1].get("_href")

    def offer(ext):
        return NormalizedOffer(
            external_id=ext, provider=Provider.WAKACJE_PL, title="X", country="Turcja", hotel_name="X",
            departure_date=date(2027, 10, 20), return_date=date(2027, 10, 27), duration_nights=7,
            departure_city="Katowice", adults=2, meal_type="all_inclusive", transport_type="flight",
            price_total=Decimal(4000), price_per_person=Decimal(2000), offer_url=link.url,
        )

    assert page_mod.match_score(offer("wak:4242:2027-10-20:7n:KTW:all-inclusive:X"), link) == -1
    assert page_mod.match_score(offer("wak:15957:2027-10-20:7n:KTW:all-inclusive:X"), link) > 0


def test_same_trip_fallback_requires_the_parsed_party():
    from types import SimpleNamespace

    from app.linkwatch.service import _fits_trip

    link = parse_offer_link("https://www.tui.pl/wypoczynek/grecja/kreta/hotel-x-her12345/OfferCodeWS/KTWHER20270601060020270601202706080700L07HER12345")
    link.adults = 3
    o = SimpleNamespace(departure_date=link.departure_date, duration_nights=link.nights, departure_city="Katowice",
                        meal_type=link.meal_type, adults=2, children=0)
    assert not _fits_trip(o, link)
    o.adults = 3
    assert _fits_trip(o, link)


def test_page_candidate_for_another_party_is_rejected():
    from app.linkwatch.page import match_score
    from app.providers.schemas import NormalizedOffer

    link = parse_offer_link("https://www.tui.pl/wypoczynek/grecja/kreta/hotel-x-her12345/OfferCodeWS/KTWHER20270601060020270601202706080700L07HER12345")
    link.adults, link.children = 3, 0
    o = NormalizedOffer(
        external_id="other", provider=Provider.TUI, title="X", country="Grecja", hotel_name="X",
        departure_date=link.departure_date, return_date=link.departure_date + timedelta(days=7), duration_nights=7,
        departure_city="Katowice", adults=2, children=0, meal_type="all_inclusive", transport_type="flight",
        price_total=Decimal(4000), price_per_person=Decimal(2000),
        offer_url="https://www.tui.pl/wypoczynek/grecja/kreta/hotel-x-her12345/",
    )
    assert match_score(o, link) == -1
    assert match_score(o.model_copy(update={"adults": 3, "price_total": Decimal(6000)}), link) > 0


async def test_deleting_one_link_keeps_the_shared_watchlist_entry(session):
    s, tag = session
    dep = datetime.now(UTC).date() + timedelta(days=50)
    code, url = _tui_url(tag, dep)
    offer = _offer(tag, external_id=code, url=url, dep=dep)
    s.add(offer)
    await s.flush()
    a, _ = await add_link(s, url, read_page=_no_page)
    b = LinkWatch(url=url + "?b=1", provider="tui", link_key=f"tui:test:{tag}:b", parsed={}, offer_id=offer.id,
                  match_kind="same_trip", status="matched", active=True)
    s.add(b)
    await s.commit()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.delete(f"/api/links/{a.id}")).status_code == 204
        q = select(OfferWatchlist).where(OfferWatchlist.offer_id == offer.id)
        async with async_session_factory() as s2:
            assert (await s2.execute(q)).first() is not None
        assert (await c.delete(f"/api/links/{b.id}")).status_code == 204
        async with async_session_factory() as s2:
            assert (await s2.execute(q)).first() is None

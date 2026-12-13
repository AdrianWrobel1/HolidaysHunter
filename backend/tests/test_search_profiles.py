"""Search profiles ("dla kogo szukam"), TUI family prices via its search API, and Telegram
alerts that respect each profile's party, blacklist, watched hotels and chat.

TUI fixture: real answers of tui.pl's search API (13 Dec 2026, Egipt) for 2 adults, for
2 adults + children born 2018-05-10 and 2021-03-02, and for 1 adult + a baby.
"""

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from sqlalchemy import delete, select

from app.core.party import Party, party_key
from app.core.search_profile import MAIN_PROFILE, scoped_key, use_profile
from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.deals.alerts import evaluate_deal_alerts
from app.main import app
from app.models.enrichment import AppSetting
from app.models.offer import Offer
from app.models.price_history import PriceHistory
from app.models.travel_profile import TravelProfile
from app.providers.tui import provider as tui_provider
from app.providers.tui.normalizer import TuiNormalizer, child_ages_from_offer_code
from app.services.app_settings_service import UserPreferences, load_preferences, save_preferences
from app.services.import_service import _party_mismatch
from app.services.personal_service import (
    Blacklist,
    HotelRef,
    WatchedHotel,
    WatchedHotels,
    load_watched_hotels,
    save_blacklist,
    save_watched_hotels,
)
from app.services.search_profiles_service import (
    PROFILES_KEY,
    create_search_profile,
    delete_search_profile,
    distinct_parties,
    load_search_profiles,
    profile_parties,
    update_search_profile,
)

TUI = json.loads((Path(__file__).parent / "fixtures" / "tui_api_live.json").read_text("utf-8"))
FAMILY = Party(adults=2, child_birth_dates=(date(2018, 5, 10), date(2021, 3, 2)))


# --- keys -------------------------------------------------------------------------------


def test_scoped_keys():
    assert scoped_key("user_preferences", MAIN_PROFILE) == "user_preferences"
    assert scoped_key("blacklist", "rodzice") == "blacklist@rodzice"
    assert scoped_key("blacklist", "../evil") == "blacklist"  # invalid id -> main
    with use_profile("kasia"):
        assert scoped_key("watched_hotels") == "watched_hotels@kasia"
    assert scoped_key("watched_hotels") == "watched_hotels"


# --- TUI search API ---------------------------------------------------------------------


def test_tui_family_offer_from_api():
    n = TuiNormalizer()
    raw = TUI["family"]["offers"][0]
    o = n.normalize(raw)
    assert (o.adults, o.children) == (2, 2)
    # ages on 15.12.2026 of children born 10.05.2018 and 02.03.2021
    assert o.child_ages == [5, 8]
    assert o.price_total == Decimal("5124")
    # per person = family average (TUI's own field is the adult price, 1895)
    assert o.price_per_person == Decimal("1281.00")
    assert "BD2018051020210302" in o.offer_url
    assert _party_mismatch(o, FAMILY) is None


def test_tui_default_and_single_parent_from_api():
    n = TuiNormalizer()
    d = n.normalize(TUI["default"]["offers"][0])
    assert (d.adults, d.children, d.child_ages) == (2, 0, None)
    assert d.price_per_person == Decimal("1713")
    baby = n.normalize(TUI["one_adult_baby"]["offers"][0])
    assert (baby.adults, baby.children) == (1, 1)
    assert baby.child_ages == [2]  # born 01.06.2025, departs Oct 2027
    assert _party_mismatch(baby, Party(adults=1, child_birth_dates=(date(2025, 6, 1),))) is None


def test_child_ages_from_offer_code_rejects_mismatch():
    code = "KTWSSH2026121515052026121520261222L07SSH1DZX1AA02Ch02BD2018051020210302RO"
    assert child_ages_from_offer_code(code, 2, date(2026, 12, 15)) == [5, 8]
    assert child_ages_from_offer_code(code, 1, date(2026, 12, 15)) is None
    assert child_ages_from_offer_code("NOCHILDREN", 1, date(2026, 12, 15)) is None


def test_tui_api_body_carries_party():
    body = tui_provider.api_search_body("EG", FAMILY, 2)
    assert body["destinationsCodes"] == ["EG"]
    assert body["numberOfAdults"] == 2
    assert body["childrenBirthdays"] == ["10.05.2018", "02.03.2021"]
    assert body["metaData"]["page"] == 2
    assert tui_provider.api_search_body("ES", None, 0)["childrenBirthdays"] == []


async def test_tui_provider_pages_through_api(monkeypatch):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        assert request.headers["tui-api-key"] == "www"
        page = body["metaData"]["page"]
        offers = TUI["family"]["offers"] if page == 0 else TUI["family"]["offers"][:1]
        return httpx.Response(200, json={"pagination": {"pagesCount": 2}, "offers": offers})

    real = httpx.AsyncClient

    def client(**kw):
        return real(transport=httpx.MockTransport(handler), **kw)

    monkeypatch.setattr(tui_provider.httpx, "AsyncClient", client)
    offers = await tui_provider.TuiProvider().fetch_offers(
        {"country": ["Egipt"], "party": FAMILY.as_dict()}
    )
    assert len(offers) == 4
    assert [b["metaData"]["page"] for b in seen] == [0, 1]
    assert seen[0]["childrenBirthdays"] == ["10.05.2018", "02.03.2021"]


async def test_tui_family_without_api_returns_nothing(monkeypatch):
    def handler(request):
        return httpx.Response(401, json={})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        tui_provider.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    # a 2-adult price from the results page must never stand in for the family's
    assert await tui_provider.TuiProvider().fetch_offers({"country": ["Egipt"], "party": FAMILY.as_dict()}) == []


# --- database ---------------------------------------------------------------------------


@pytest.fixture
async def ctx():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    country = "Profiland" + "".join(chr(97 + int(c, 16) % 26) for c in uuid.uuid4().hex[:6])

    async def clean(session):
        await session.execute(
            delete(AppSetting).where(
                AppSetting.key.like("user_preferences%")
                | AppSetting.key.like("blacklist%")
                | AppSetting.key.like("watched_hotels%")
                | (AppSetting.key == PROFILES_KEY)
            )
        )
        await session.execute(delete(TravelProfile).where(TravelProfile.name.like("SP-%")))
        await session.execute(delete(Offer).where(Offer.country == country))
        await session.commit()

    async with async_session_factory() as session:
        await clean(session)
        yield session, country
        await session.rollback()
        await clean(session)


def _offer(country, price, *, hotel, party="", adults=2, children=0, ages=None, days=60):
    now = datetime.now(UTC)
    dep = now.date() + timedelta(days=days)
    persons = adults + children
    o = Offer(
        external_id=uuid.uuid4().hex, provider="itaka", title=hotel, country=country,
        region="Wyspa", hotel_name=hotel, hotel_stars=4, hotel_rating=8.5,
        departure_date=dep, return_date=dep + timedelta(days=7), duration_nights=7,
        departure_city="Katowice", adults=adults, children=children, party_key=party,
        child_ages=ages, meal_type="all_inclusive", transport_type="flight",
        price_total=Decimal(price) * persons, price_per_person=Decimal(price),
        offer_url=f"https://www.itaka.pl/{uuid.uuid4().hex}", is_available=True,
        first_seen_at=now - timedelta(days=10), last_seen_at=now,
        deal_score=85, deal_details={"label": "Super okazja", "reasons": []},
    )
    o.price_history = [PriceHistory(price_total=o.price_total, price_per_person=o.price_per_person)]
    return o


class Outbox:
    def __init__(self):
        self.messages: list[tuple[str | None, str]] = []

    async def __call__(self, text, markup, chat_id=None):
        self.messages.append((chat_id, text))
        return True


async def test_profiles_crud_and_separate_preferences(ctx):
    session, _ = ctx
    assert [p.id for p in await load_search_profiles(session)] == [MAIN_PROFILE]
    await save_preferences(session, UserPreferences(adults=2, home_airports=["Katowice"]))
    p = await create_search_profile(session, "Rodzice Łódź", telegram_chat_id="123456")
    assert p.id == "rodzice-lodz"
    # the copy keeps airports etc. from the main profile
    copied = await load_preferences(session, p.id)
    assert copied.home_airports == ["Katowice"] and copied.display_name == "Rodzice Łódź"
    await save_preferences(session, UserPreferences(adults=1, home_airports=["Łódź"]), p.id)
    assert (await load_preferences(session)).adults == 2
    with use_profile(p.id):
        assert (await load_preferences(session)).home_airports == ["Łódź"]
    await update_search_profile(session, p.id, name="Rodzice")
    assert (await load_search_profiles(session))[1].name == "Rodzice"
    with pytest.raises(ValueError):
        await update_search_profile(session, p.id, telegram_chat_id="not a chat")
    with pytest.raises(ValueError):
        await delete_search_profile(session, MAIN_PROFILE)
    assert await delete_search_profile(session, p.id)
    assert await session.scalar(
        select(AppSetting.key).where(AppSetting.key == f"user_preferences@{p.id}")
    ) is None


async def test_parties_of_all_profiles(ctx):
    session, _ = ctx
    await save_preferences(
        session, UserPreferences(adults=2, children=2, child_birth_dates=list(FAMILY.child_birth_dates))
    )
    a = await create_search_profile(session, "Siostra")
    await save_preferences(
        session, UserPreferences(adults=1, children=1, child_birth_dates=[date(2025, 6, 1)]), a.id
    )
    b = await create_search_profile(session, "Kuzyn")
    await save_preferences(
        session, UserPreferences(adults=2, children=2, child_birth_dates=list(FAMILY.child_birth_dates)), b.id
    )
    c = await create_search_profile(session, "Para")
    await save_preferences(session, UserPreferences(adults=2), c.id)
    parties = await profile_parties(session)
    assert set(parties) == {MAIN_PROFILE, a.id, b.id}  # 2 adults need no extra import
    assert len(distinct_parties(parties)) == 2  # main and Kuzyn share one family import


async def test_api_cookie_switches_profile(ctx):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.post("/api/search-profiles", json={"name": "Kasia", "emoji": "👧"})
        assert r.status_code == 201, r.text
        data = r.json()
        assert data["current"] == "kasia"
        assert client.cookies.get("hh_profile") == "kasia"
        r = await client.put("/api/settings/preferences", json={"adults": 1, "children": 1, "child_ages": [4]})
        assert r.status_code == 200
        r = await client.post(
            "/api/profiles", json={"name": "SP-Kasia Grecja", "countries": ["Grecja"]}
        )
        assert r.status_code == 201 and r.json()["search_profile_id"] == "kasia"
        assert [p["name"] for p in (await client.get("/api/profiles")).json()] == ["SP-Kasia Grecja"]

        r = await client.post("/api/search-profiles/main/activate")
        assert r.json()["current"] == "main"
        assert (await client.get("/api/settings/preferences")).json()["adults"] == 2
        assert (await client.get("/api/profiles")).json() == []

        listing = (await client.get("/api/search-profiles")).json()
        kasia = next(p for p in listing["profiles"] if p["id"] == "kasia")
        assert kasia["party_label"] == "1 dorosłych + 1 dzieci (4 l.)"
        assert kasia["family_pricing"] is True and kasia["saved_searches"] == 1

        client.cookies.set("hh_profile", "kasia")
        r = await client.delete("/api/search-profiles/kasia")
        assert r.json()["current"] == "main"
        assert (await client.delete("/api/search-profiles/main")).status_code == 400


async def test_alerts_respect_profile_party_blacklist_and_chat(ctx):
    session, country = ctx
    await save_preferences(session, UserPreferences(adults=2))
    fam = await create_search_profile(session, "Rodzina", telegram_chat_id="777")
    await save_preferences(
        session, UserPreferences(adults=2, children=2, child_birth_dates=list(FAMILY.child_birth_dates)), fam.id
    )
    dep = datetime.now(UTC).date() + timedelta(days=60)
    fkey = party_key(2, 2, FAMILY.ages_on(dep))
    couple_deal = _offer(country, 2000, hotel="Para Resort")
    family_deal = _offer(country, 1500, hotel="Rodzinny Resort", party=fkey, children=2, ages=FAMILY.ages_on(dep))
    banned = _offer(country, 1900, hotel="Zakazany Hotel")
    session.add_all([couple_deal, family_deal, banned])
    session.add_all([
        TravelProfile(name="SP-main", countries=[country], is_active=True,
                      notification_policy="ALL_ALERTS", search_profile_id=MAIN_PROFILE),
        TravelProfile(name="SP-fam", countries=[country], is_active=True,
                      notification_policy="ALL_ALERTS", search_profile_id=fam.id),
    ])
    await save_blacklist(session, Blacklist(hotels=[HotelRef(name="zakazany  hotel", country=country)]))
    await session.flush()

    out = Outbox()
    await evaluate_deal_alerts(session, [couple_deal, family_deal, banned], sender=out)
    main_msgs = [t for chat, t in out.messages if chat is None]
    fam_msgs = [t for chat, t in out.messages if chat == "777"]
    assert len(main_msgs) == 1 and "Para Resort" in main_msgs[0]  # no family price, no banned hotel
    assert "👤 Dla: Ja" in main_msgs[0]
    # the family profile hears only about its own family price, on its own chat
    assert len(fam_msgs) == 1 and "Rodzinny Resort" in fam_msgs[0] and "👤 Dla: Rodzina" in fam_msgs[0]


async def test_family_profile_gets_only_family_prices(ctx):
    session, country = ctx
    fam = await create_search_profile(session, "Rodzina2")
    await save_preferences(
        session, UserPreferences(adults=2, children=2, child_birth_dates=list(FAMILY.child_birth_dates)), fam.id
    )
    dep = datetime.now(UTC).date() + timedelta(days=60)
    fkey = party_key(2, 2, FAMILY.ages_on(dep))
    other_ages = party_key(2, 2, [1, 15])
    couple = _offer(country, 2000, hotel="Para Resort")
    family = _offer(country, 1500, hotel="Rodzinny Resort", party=fkey, children=2, ages=FAMILY.ages_on(dep))
    strangers = _offer(country, 1400, hotel="Obcy Resort", party=other_ages, children=2, ages=[1, 15])
    session.add_all([couple, family, strangers])
    session.add(TravelProfile(name="SP-fam2", countries=[country], is_active=True,
                              notification_policy="ALL_ALERTS", search_profile_id=fam.id))
    await session.flush()
    out = Outbox()
    await evaluate_deal_alerts(session, [couple, family, strangers], sender=out)
    texts = [t for _, t in out.messages]
    assert len(texts) == 1 and "Rodzinny Resort" in texts[0] and "za całą rodzinę" in texts[0]


async def test_blacklist_blocks_saved_search_alert(ctx):
    session, country = ctx
    ok = _offer(country, 2000, hotel="Dobry Hotel")
    banned = _offer(country, 1900, hotel="Zakazany Hotel")
    session.add_all([ok, banned])
    session.add(TravelProfile(name="SP-bl", countries=[country], is_active=True, notification_policy="ALL_ALERTS"))
    await save_blacklist(session, Blacklist(hotels=[HotelRef(name="zakazany  hotel", country=country)]))
    await session.flush()
    out = Outbox()
    await evaluate_deal_alerts(session, [ok, banned], sender=out)
    texts = [t for _, t in out.messages]
    assert len(texts) == 1 and "Dobry Hotel" in texts[0]
    assert "👤" not in texts[0]  # a single profile needs no name


async def test_watched_hotel_target_alert_once(ctx):
    session, country = ctx
    await save_watched_hotels(
        session, WatchedHotels(hotels=[WatchedHotel(name="Plaża Hotel", country=country, target_pp=2100)])
    )
    first = _offer(country, 2300, hotel="Plaża Hotel")
    session.add(first)
    await session.flush()
    out = Outbox()
    await evaluate_deal_alerts(session, [first], sender=out)
    assert out.messages == []  # above the target

    cheaper = _offer(country, 2050, hotel="Plaża  hotel", days=61)
    session.add(cheaper)
    await session.flush()
    await evaluate_deal_alerts(session, [cheaper], sender=out)
    assert len(out.messages) == 1 and "poniżej Twojego progu" in out.messages[0][1]
    assert (await load_watched_hotels(session)).hotels[0].last_alert_pp == 2050.0

    await evaluate_deal_alerts(session, [cheaper], sender=out)
    assert len(out.messages) == 1  # same price: silence


async def test_watched_hotel_without_target_baseline_then_drop(ctx):
    session, country = ctx
    await save_watched_hotels(session, WatchedHotels(hotels=[WatchedHotel(name="Bez Progu", country=country)]))
    o = _offer(country, 3000, hotel="Bez Progu")
    session.add(o)
    await session.flush()
    out = Outbox()
    await evaluate_deal_alerts(session, [o], sender=out)
    assert out.messages == []
    assert (await load_watched_hotels(session)).hotels[0].last_alert_pp == 3000.0
    o.price_per_person, o.price_total = Decimal(2800), Decimal(5600)
    await evaluate_deal_alerts(session, [o], sender=out)
    assert len(out.messages) == 1 and "potaniał o 7%" in out.messages[0][1]


async def test_family_import_keeps_other_family_offers(ctx):
    """Marking offers gone after a family import must not touch another profile's family
    with the same number of children."""
    from app.models.enums import Provider
    from app.services.import_service import _mark_unavailable_rows

    session, country = ctx
    dep = datetime.now(UTC).date() + timedelta(days=60)
    mine = _offer(country, 1500, hotel="A", party=party_key(2, 2, FAMILY.ages_on(dep)), children=2)
    theirs = _offer(country, 1500, hotel="B", party=party_key(2, 2, [1, 15]), children=2)
    session.add_all([mine, theirs])
    await session.flush()
    gone = await _mark_unavailable_rows(
        session, Provider.ITAKA, set(), {"country": [country]}, {country}, FAMILY
    )
    assert mine.is_available is False and theirs.is_available is True
    assert gone == [] or all(o.id != theirs.id for o in gone)


def test_party_ok_uses_the_departure_day_ages():
    """A key the children will only reach later must not match an earlier departure."""
    from types import SimpleNamespace

    from app.deals.alerts import Audience
    from app.services.search_profiles_service import SearchProfile

    aud = Audience(
        profile=SearchProfile(id="rodzina", name="Rodzina"),
        blacklist=Blacklist(),
        party=FAMILY,
        party_keys=frozenset(),
    )
    dep = date(2026, 12, 20)  # children born 2018-05-10 and 2021-03-02 are 8 and 5
    assert aud.party_ok(SimpleNamespace(party_key="2+2:5,8", departure_date=dep))
    assert not aud.party_ok(SimpleNamespace(party_key="2+2:7,8", departure_date=dep))
    assert not aud.party_ok(SimpleNamespace(party_key="", departure_date=dep))


async def test_covered_hotel_alert_waits_for_delivery(ctx):
    """A watched-hotel alert merged into a search alert advances only once delivered."""
    session, country = ctx
    await save_watched_hotels(
        session, WatchedHotels(hotels=[WatchedHotel(name="Wspólny", country=country, target_pp=2500)])
    )
    o = _offer(country, 2000, hotel="Wspólny")
    session.add(o)
    session.add(TravelProfile(name="SP-cover", countries=[country], is_active=True,
                              notification_policy="ALL_ALERTS"))
    await session.flush()

    async def down(text, markup, chat_id=None):
        return False

    await evaluate_deal_alerts(session, [o], sender=down)
    assert (await load_watched_hotels(session)).hotels[0].last_alert_pp is None
    out = Outbox()
    await evaluate_deal_alerts(session, [o], sender=out)
    assert len(out.messages) == 1  # one message covers search and hotel
    assert (await load_watched_hotels(session)).hotels[0].last_alert_pp == 2000.0

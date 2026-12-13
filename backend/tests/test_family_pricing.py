"""Family pricing: prices fetched for the profile's exact party (adults + children's birth dates).

Fixtures are real search pages (13 Dec 2026, Egipt): each agency's default listing and the
same search for 2 adults + children born 2018-05-10 and 2021-03-02.
"""

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs

import pytest
from sqlalchemy import delete, select

from app.core.party import Party, birth_date_for_age, party_from_preferences, party_key
from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.deals.engine import MarketIndex, OfferSnapshot
from app.models.enums import Provider
from app.models.offer import Offer
from app.providers.itaka.normalizer import ItakaNormalizer
from app.providers.itaka.provider import itaka_party_query
from app.providers.rainbow.normalizer import RainbowNormalizer
from app.providers.rainbow.provider import rainbow_party_query
from app.services.app_settings_service import UserPreferences

_FIXTURE = Path(__file__).parent / "fixtures" / "family_pricing_live.json"
LIVE = json.loads(_FIXTURE.read_text("utf-8"))
FAMILY = Party(adults=2, child_birth_dates=(date(2018, 5, 10), date(2021, 3, 2)))


def _with_query(raws, query):
    return [{**r, "_party_query": query} for r in raws]


# --- party from the profile -------------------------------------------------------------


def test_default_profile_needs_no_family_import():
    assert party_from_preferences(UserPreferences()) is None
    assert party_from_preferences(UserPreferences(adults=2, children=0)) is None


def test_ages_become_stable_birth_dates():
    today = date(2026, 12, 13)
    prefs = UserPreferences(adults=2, children=2, child_ages=[9, 4])
    party = party_from_preferences(prefs, today)
    assert party == Party(adults=2, child_birth_dates=(date(2017, 12, 1), date(2022, 12, 1)))
    # same month -> same search (price history is not split every day)
    assert party_from_preferences(prefs, date(2026, 12, 30)) == party
    # the child is the profile's age for departures in the coming months
    assert party.ages_on(date(2027, 7, 1)) == [4, 9]
    assert birth_date_for_age(0, today) == date(2026, 12, 1)


def test_exact_birth_dates_win_and_missing_age_blocks():
    prefs = UserPreferences(
        adults=2, children=2, child_ages=[1, 1],
        child_birth_dates=[date(2021, 3, 2), date(2018, 5, 10)],
    )
    assert party_from_preferences(prefs) == FAMILY
    assert party_from_preferences(UserPreferences(adults=2, children=2, child_ages=[5])) is None
    off = UserPreferences(adults=2, children=1, child_ages=[5], family_pricing=False)
    assert party_from_preferences(off) is None
    assert party_from_preferences(UserPreferences(adults=1, children=0)) == Party(adults=1)


def test_party_key():
    assert party_key(2, 2, [8, 5]) == "2+2:5,8"
    assert party_key(3, 0, None) == "3+0"


# --- search URLs (formats checked on the live sites) -----------------------------------


def test_itaka_query():
    q = itaka_party_query(FAMILY)
    assert q == "adults%5B0%5D=2&children%5B0%5D=2018-05-10,2021-03-02"
    assert parse_qs(q) == {"adults[0]": ["2"], "children[0]": ["2018-05-10,2021-03-02"]}


def test_rainbow_query():
    assert parse_qs(rainbow_party_query(FAMILY)) == {
        "dorosli": ["1990-01-01", "1990-01-01"],
        "dzieci": ["2018-05-10", "2021-03-02"],
        "liczbaPokoi": ["1"],
    }


# --- normalizers on the live family pages ------------------------------------------------


def test_itaka_family_page_prices_whole_family():
    n = ItakaNormalizer()
    default = n.normalize(LIVE["itaka_default"][0])
    family = n.normalize(_with_query(LIVE["itaka_family"], itaka_party_query(FAMILY))[0])
    assert default.hotel_code == family.hotel_code == "RMFSATA"
    assert (default.adults, default.children, default.child_ages) == (2, 0, None)
    assert (family.adults, family.children) == (2, 2)
    assert family.child_ages == [5, 8]  # ages on the departure day 15.12.2026
    assert family.price_total == pytest.approx(4968)
    # per person = family average (children are cheaper), comparable with Rainbow
    assert family.price_per_person == pytest.approx(1242)
    # the link keeps the participants, so the agency shows the same family price
    assert family.offer_url.endswith("&adults%5B0%5D=2&children%5B0%5D=2018-05-10,2021-03-02")
    assert "children" not in default.offer_url


def test_rainbow_family_page_prices_whole_family():
    n = RainbowNormalizer()
    default = n.normalize(LIVE["rainbow_default"][0])
    family = n.normalize(LIVE["rainbow_family"][0])
    assert default.hotel_name == family.hotel_name
    assert (family.adults, family.children, family.child_ages) == (2, 2, [5, 8])
    assert family.price_total == pytest.approx(5176)
    assert family.price_total != default.price_total
    assert "wiek=2018-05-10" in family.offer_url


# --- import: separate identity, verification, availability scope -------------------------


@pytest.fixture
async def session():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_session_factory() as s:
        await s.execute(delete(Offer).where(Offer.provider == Provider.ITAKA.value))
        await s.commit()
        yield s
        await s.rollback()
        await s.execute(delete(Offer).where(Offer.provider == Provider.ITAKA.value))
        await s.commit()


def _entry(raw_offers):
    class FakeImporter:
        async def fetch_offers(self, filter_params=None):
            return [dict(r) for r in raw_offers]

    return SimpleNamespace(create_provider=FakeImporter, create_normalizer=ItakaNormalizer)


async def _import(session, monkeypatch, raws, party=None):
    from app.services import import_service

    monkeypatch.setattr(import_service, "get_provider_entry", lambda p: _entry(raws))
    params = {"country": ["Egipt"]}
    if party is not None:
        params["party"] = party.as_dict()
    await import_service.run_import(Provider.ITAKA, session, filter_params=params)
    await session.commit()
    session.expire_all()
    return (await session.execute(select(Offer).where(Offer.provider == "itaka"))).scalars().all()


async def test_family_and_default_prices_live_side_by_side(session, monkeypatch):
    family_raw = _with_query(LIVE["itaka_family"], itaka_party_query(FAMILY))
    await _import(session, monkeypatch, LIVE["itaka_default"])
    rows = await _import(session, monkeypatch, family_raw, FAMILY)

    default_rows = [o for o in rows if o.party_key == ""]
    family_rows = [o for o in rows if o.party_key]
    assert len(default_rows) == len(LIVE["itaka_default"])
    assert len(family_rows) == len(LIVE["itaka_family"])
    assert {o.party_key for o in family_rows} <= {"2+2:5,8", "2+2:6,8", "2+2:5,9", "2+2:6,9"}
    assert all(o.child_ages and o.children == 2 for o in family_rows)
    # the family import did not mark the default prices as sold out, nor the other way round
    assert all(o.is_available for o in rows)
    rows = await _import(session, monkeypatch, LIVE["itaka_default"])
    assert all(o.is_available for o in rows)
    # different variant keys: a family price never joins the 2-adult price history
    assert not {o.variant_key for o in family_rows} & {o.variant_key for o in default_rows}

    # a family row missing from the next family import is gone; default rows are untouched
    rows = await _import(session, monkeypatch, family_raw[1:], FAMILY)
    gone = [o for o in rows if not o.is_available]
    assert len(gone) == 1 and gone[0].party_key


async def test_agency_ignoring_participants_is_not_stored_as_family_price(session, monkeypatch):
    # the agency answered with its 2-adult listing although we asked for the family
    rows = await _import(session, monkeypatch, LIVE["itaka_default"], FAMILY)
    assert rows == []
    # other children's ages than requested are rejected too
    older = Party(adults=2, child_birth_dates=(date(2014, 1, 1), date(2021, 3, 2)))
    family_raw = _with_query(LIVE["itaka_family"], itaka_party_query(FAMILY))
    assert await _import(session, monkeypatch, family_raw, older) == []


# --- deal score never mixes parties -----------------------------------------------------


def _snap(key, ppp, party="", children=0):
    return OfferSnapshot(
        key=key, provider="itaka", hotel_name=f"H{key}", country="Egipt", region="Hurghada",
        meal_type="all_inclusive", adults=2, children=children, hotel_stars=4.0,
        duration_nights=7, departure_date=date(2027, 6, 10), price_per_person=ppp, party_key=party,
    )


def test_market_compares_only_the_same_party():
    adults = [_snap(str(i), 3000 + i) for i in range(6)]
    family = [_snap(f"f{i}", 1800 + i, "2+2:5,8", 2) for i in range(3)]
    index = MarketIndex([*adults, *family])
    comps, _ = index.comparables(family[0])
    assert {c.key for c in comps} == {"f1", "f2"}
    comps, _ = index.comparables(adults[0])
    assert all(c.party_key == "" for c in comps)


# --- scheduler: a second, family import only for agencies that take birth dates -----------


@pytest.mark.parametrize(
    ("provider", "family_import"),
    [
        (Provider.ITAKA, True),
        (Provider.RAINBOW, True),
        (Provider.TUI, True),
        (Provider.WAKACJE_PL, False),
    ],
)
async def test_scheduler_adds_family_import(monkeypatch, provider, family_import):
    from app.scheduler import scheduler as sched

    calls = []

    async def fake_once(p, country, cities, party):
        calls.append(party)
        return True

    async def fake_parties():
        return [FAMILY]

    monkeypatch.setattr(sched, "_import_once", fake_once)
    monkeypatch.setattr(sched, "get_family_parties", fake_parties)
    assert await sched.import_provider_country(provider, "Egipt") is True
    assert calls == ([None, FAMILY] if family_import else [None])
    assert sched.build_filter_params("Egipt", [], FAMILY)["party"] == {
        "adults": 2, "child_birth_dates": ["2018-05-10", "2021-03-02"],
    }


# --- "Okazje dla Ciebie": only this family's prices, not other ages ----------------------


def test_party_key_periods_follow_birthdays():
    from app.core.party import party_key_periods

    periods = party_key_periods(FAMILY, date(2027, 1, 1), date(2027, 12, 31))
    assert periods == [
        (date(2027, 1, 1), date(2027, 3, 1), "2+2:5,8"),
        (date(2027, 3, 2), date(2027, 5, 9), "2+2:6,8"),
        (date(2027, 5, 10), date(2027, 12, 31), "2+2:6,9"),
    ]


async def test_for_me_filter_skips_prices_for_other_ages(session, monkeypatch):
    from app.api.deals import _party_conditions
    from app.services.offer_service import list_offers

    family_raw = _with_query(LIVE["itaka_family"], itaka_party_query(FAMILY))
    await _import(session, monkeypatch, family_raw, FAMILY)
    today = date(2026, 12, 1)
    kw = dict(provider="itaka", adults=2, children=2, date_from=None, page_size=50)
    mine, _ = await list_offers(session, extra_conditions=_party_conditions(FAMILY, today), **kw)
    assert len(mine) == len(family_raw)
    # profile edited: children are now 3 and 12 -> the old family prices must not show
    other = Party(adults=2, child_birth_dates=(date(2014, 1, 1), date(2023, 1, 1)))
    theirs, _ = await list_offers(session, extra_conditions=_party_conditions(other, today), **kw)
    assert theirs == []


def test_seasonality_treats_other_party_as_other_product():
    from app.deals.seasonality import estimate_factors

    a = _snap("a", 1000, "2+2:5,8", 2)
    b = _snap("b", 1500, "2+2:6,8", 2)
    b.departure_date = date(2027, 8, 10)
    b.hotel_name = a.hotel_name
    # same hotel, same counts, different ages: not repeat observations of one product
    assert estimate_factors([a, b]) == estimate_factors([a])

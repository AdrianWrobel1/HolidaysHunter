"""AI Trip Planner: criteria parsing/validation, deterministic selection, guarded explanations.

DB tests seed offers in 2031 and pass today=2031-01-10, so offers created by other
tests (2026 departures) never enter the candidate pool.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.core.countries import POPULAR_COUNTRIES
from app.main import app
from app.models.offer import Offer
from app.models.price_history import PriceHistory
from app.planner import explain as explain_mod
from app.planner import service as service_mod
from app.planner.criteria import parse_with_rules, sanitize_criteria
from app.planner.explain import numbers_are_grounded
from app.planner.schemas import PlannerRequest

TODAY = date(2031, 1, 10)


def _crit(query: str, deps=("Katowice", "Warszawa (Chopin)")):
    raw = parse_with_rules(query, today=TODAY, countries=POPULAR_COUNTRIES, departure_cities=list(deps))
    return sanitize_criteria(raw, today=TODAY, countries=POPULAR_COUNTRIES, departure_cities=list(deps))


# --------------------------------------------------------------------------- rules parser


def test_rules_parse_basic_wish():
    c, warnings = _crit("tydzień, ciepło, plaża, do 4000 zł")
    assert (c.duration_min, c.duration_max) == (7, 8)
    assert c.budget == Decimal(4000) and c.budget_basis == "per_person"
    assert c.min_temp_c == 24
    assert "blisko plaży" in c.unsupported_wishes
    assert c.countries == [] and warnings == []


def test_rules_parse_full_wish():
    c, _ = _crit("Grecja w lipcu, 2 os., all inclusive, min 4*, z Katowic, razem 9 tys")
    assert c.countries == ["Grecja"]
    assert c.date_from == date(2031, 7, 1) and c.date_to == date(2031, 7, 31)
    assert c.adults == 2 and c.meal_types == ["all_inclusive"]
    assert c.hotel_stars_min == 4 and c.departure_cities == ["Katowice"]
    assert c.budget == Decimal(9000) and c.budget_basis == "total"


def test_rules_majorka_is_not_may_and_months_inflect():
    c, _ = _crit("Majorka, 10 dni")
    assert c.regions == ["Majorka"] and c.date_from is None
    assert c.duration_min == 9
    c, _ = _crit("na majówkę do Turcji")
    assert c.date_from == date(2031, 5, 1) and c.countries == ["Turcja"]


@pytest.mark.parametrize(
    ("query", "budget"),
    [
        ("tydzień do 4,5 tys zł", 4500),
        ("do 4.5k", 4500),
        ("do 4 000 zł", 4000),
        ("do 4.000 zł", 4000),
        ("budżet 3500", 3500),
        ("Egipt za 7 dni, budżet 4000 zł", 4000),
        ("Grecja za 7 nocy do 3000", 3000),
        ("za 12 dni do 3500", 3500),
    ],
)
def test_rules_budget_formats(query, budget):
    c, _ = _crit(query)
    assert c.budget == Decimal(budget)


def test_rules_half_board_is_not_breakfast_only():
    c, _ = _crit("Grecja, śniadania i obiadokolacje")
    assert c.meal_types == ["half_board"]
    c, _ = _crit("same śniadania")
    assert c.meal_types == ["bed_and_breakfast"]


def test_rules_self_catering_and_explicit_year():
    c, _ = _crit("Grecja bez wyżywienia")
    assert c.meal_types == ["self_catering"]
    c, _ = _crit("Grecja w lipcu 2032")
    assert c.date_from == date(2032, 7, 1) and c.date_to == date(2032, 7, 31)
    c, _ = _crit("Grecja w lipcu do 2050 zł")
    assert c.date_from == date(2031, 7, 1) and c.budget == Decimal(2050)
    c, _ = _crit("Grecja w lipcu za 2040")
    assert c.date_from == date(2031, 7, 1)


def test_sanitize_rejects_model_garbage():
    raw = {
        "countries": ["Grecja", "Narnia", "greece"],
        "meal_types": ["all_inclusive", "unlimited_pizza"],
        "date_from": "2020-01-01",
        "date_to": "2020-02-01",
        "duration_min": 99,
        "budget": "abc",
        "adults": 40,
        "hotel_rating_min": 55,
        "departure_cities": ["Gdańsk"],
    }
    c, warnings = sanitize_criteria(
        raw, today=TODAY, countries=POPULAR_COUNTRIES, departure_cities=["Katowice"]
    )
    assert c.countries == ["Grecja"]
    assert c.meal_types == ["all_inclusive"]
    assert c.date_from is None and c.date_to is None
    assert c.duration_min is None and c.budget is None
    assert c.adults == 2 and c.hotel_rating_min is None and c.departure_cities == []
    assert any("Narnia" in w for w in warnings) and any("Gdańsk" in w for w in warnings)


def test_numbers_guard():
    allowed = {2450.0, 12.5, 7.0, 2031.0}
    assert numbers_are_grounded("Cena 2 450 zł za 7 nocy, 12,5% taniej.", allowed)
    assert numbers_are_grounded("Ocena 8,7/10, ok. 26°C.", allowed)  # small numbers are free
    assert not numbers_are_grounded("Tylko 1999 zł!", allowed)
    assert not numbers_are_grounded("Oszczędzasz 300 zł.", allowed)
    assert not numbers_are_grounded("Cena 9,9 tys. zł", allowed)  # multiplier
    assert not numbers_are_grounded("Tylko 10k!", allowed)
    assert numbers_are_grounded("Cena 2,45 tys. zł", allowed)
    assert not numbers_are_grounded("Cena 9.999,00 zł", allowed)  # mixed separators
    assert not numbers_are_grounded("Cena 9,999.00 zł", allowed)
    assert numbers_are_grounded("Cena 2.450,00 zł", allowed)
    assert not numbers_are_grounded("Wylot 7, 9999 zł", allowed)  # not "7.9999"
    assert numbers_are_grounded("Wylot 15.03.2031, 2 450 zł", allowed)


# --------------------------------------------------------------------------- DB scenarios


def _offer(**kw) -> Offer:
    dep = kw.pop("departure_date", date(2031, 3, 14))
    nights = kw.pop("duration_nights", 7)
    ppp = Decimal(kw.pop("price_per_person"))
    base = dict(
        external_id=f"planner-{uuid.uuid4()}",
        provider="itaka",
        title=kw.get("hotel_name", "Hotel"),
        country="Egipt",
        region="Hurghada",
        city="Hurghada",
        hotel_name="Hotel",
        hotel_stars=Decimal("4.0"),
        hotel_rating=Decimal("8.0"),
        departure_date=dep,
        return_date=dep + timedelta(days=nights),
        duration_nights=nights,
        departure_city="Katowice",
        adults=2,
        children=0,
        meal_type="all_inclusive",
        transport_type="flight",
        price_total=ppp * 2,
        price_per_person=ppp,
        currency="PLN",
        offer_url="https://example.invalid/oferta",
        is_available=True,
    )
    base.update(kw)
    return Offer(**base)


@pytest.fixture
async def seeded(db_session):
    # Egypt in March: warm (~26°C). Greece in March: ~18°C, must be excluded by "ciepło".
    offers = [
        _offer(hotel_name=f"Egipt Hotel {i}", price_per_person=2600 + i * 100)
        for i in range(6)
    ]
    offers += [
        _offer(hotel_name="Egipt Okazja", price_per_person=2100, hotel_rating=Decimal("8.8")),
        _offer(hotel_name="Egipt Okazja", price_per_person=2150, provider="tui"),  # same hotel
        _offer(hotel_name="Egipt Drogi", price_per_person=3900),
        _offer(hotel_name="Kreta Tanio", country="Grecja", region="Kreta", price_per_person=1500),
        # Itaka stores the Canaries as a country of their own.
        _offer(hotel_name="Fuerte Hotel", country="Wyspy Kanaryjskie", region="Fuerteventura",
               price_per_person=2900, departure_date=date(2031, 6, 12)),
        # Greece in July is warm, far beyond 60 days from TODAY.
        _offer(hotel_name="Kreta Lato", country="Grecja", region="Kreta", price_per_person=2800,
               departure_date=date(2031, 7, 10)),
    ]
    db_session.add_all(offers)
    await db_session.flush()
    db_session.add(
        PriceHistory(offer_id=offers[6].id, price_total=Decimal(5000), price_per_person=Decimal(2500))
    )
    await db_session.commit()
    yield offers
    for o in offers:
        await db_session.delete(o)
    await db_session.commit()


@pytest.fixture
def no_gemini(monkeypatch):
    monkeypatch.setattr(service_mod.settings, "gemini_api_key", "")


async def test_plan_rules_only_picks_real_warm_offers(db_session, seeded, no_gemini):
    resp = await service_mod.plan_trip(
        db_session, PlannerRequest(query="tydzień w marcu, ciepło, do 3000 zł"), today=TODAY
    )
    assert resp.criteria_source == "rules" and resp.explanation_source == "rules"
    seeded_ids = {o.id for o in seeded}
    names = [o.hotel_name for o in resp.offers]
    assert resp.offers and all(o.id in seeded_ids for o in resp.offers)
    assert "Kreta Tanio" not in names  # too cold in March
    assert "Kreta Lato" not in names  # July, outside "w marcu"
    assert "Egipt Drogi" not in names  # over budget
    assert names.count("Egipt Okazja") == 1  # one offer per hotel
    best = resp.offers[0]
    assert best.hotel_name == "Egipt Okazja" and best.price_per_person == Decimal("2100.00")
    assert best.ranking.deal_pct is not None and best.ranking.deal_pct > 0
    assert best.first_seen_price_per_person == Decimal("2500.00")
    assert "2 100 zł" in best.why
    assert all(o.price_per_person <= 3000 for o in resp.offers)
    assert any("orientacyjna" in w for w in resp.warnings)


async def test_warm_without_dates_searches_all_months(db_session, seeded, no_gemini):
    resp = await service_mod.plan_trip(
        db_session, PlannerRequest(query="tydzień, gorąco", limit=10), today=TODAY
    )
    names = [o.hotel_name for o in resp.offers]
    assert "Kreta Lato" in names  # July in Greece ~30°C, even though it's 6 months away
    assert "Kreta Tanio" not in names  # March in Greece ~18°C


async def test_warm_includes_canaries_stored_as_country(db_session, seeded, no_gemini):
    resp = await service_mod.plan_trip(
        db_session, PlannerRequest(query="tydzień w czerwcu, ciepło"), today=TODAY
    )
    assert [o.hotel_name for o in resp.offers] == ["Fuerte Hotel"]
    assert resp.offers[0].approx_max_temp_c == 26


async def test_temperature_filter_runs_before_candidate_limit(db_session, seeded, no_gemini, monkeypatch):
    from app.planner import selector

    # Only one candidate fits under the limit; cheap cold offers must not crowd out warm ones.
    monkeypatch.setattr(selector, "CANDIDATE_LIMIT", 1)
    resp = await service_mod.plan_trip(
        db_session, PlannerRequest(query="tydzień, gorąco"), today=TODAY
    )
    assert [o.hotel_name for o in resp.offers] == ["Kreta Lato"]


@pytest.mark.parametrize("query", ["Wyspy Kanaryjskie w czerwcu", "Kanary w czerwcu"])
async def test_canaries_region_matches_stored_country(db_session, seeded, no_gemini, query):
    tenerife = _offer(hotel_name="Teneryfa Hotel", country="Hiszpania", region="Teneryfa",
                      price_per_person=3100, departure_date=date(2031, 6, 15))
    db_session.add(tenerife)
    await db_session.commit()
    try:
        resp = await service_mod.plan_trip(db_session, PlannerRequest(query=query), today=TODAY)
        assert resp.criteria.countries == []
        assert sorted(o.hotel_name for o in resp.offers) == ["Fuerte Hotel", "Teneryfa Hotel"]
    finally:
        await db_session.delete(tenerife)
        await db_session.commit()


async def test_date_relaxation_reevaluates_temperature(db_session, no_gemini):
    # Greece: April ~21°C, May ~25°C. Wish "end of April, warm" relaxes into early May.
    offer = _offer(hotel_name="Kreta Maj", country="Grecja", region="Kreta",
                   price_per_person=2500, departure_date=date(2031, 5, 3))
    db_session.add(offer)
    await db_session.commit()
    try:
        from app.planner.schemas import TripCriteria
        from app.planner.selector import select_offers

        crit = TripCriteria(date_from=date(2031, 4, 25), date_to=date(2031, 4, 30), min_temp_c=24)
        sel = await select_offers(db_session, crit, limit=5, today=TODAY)
        assert [r.offer.hotel_name for r in sel.ranked] == ["Kreta Maj"]
        assert sel.relaxations and "7 dni" in sel.relaxations[0]
    finally:
        await db_session.delete(offer)
        await db_session.commit()


def test_diversify_keeps_same_name_hotels_in_different_countries():
    from app.planner.selector import Ranked, _diversify

    def r(name, country, provider):
        o = _offer(hotel_name=name, country=country, provider=provider, price_per_person=2000)
        return Ranked(o, 50, 50, 50, None, None, 0, None, None, False, Decimal(4000))

    picked = _diversify(
        [r("Grand Hotel", "Grecja", "itaka"), r("Grand Hotel", "Grecja", "tui"),
         r("Grand Hotel", "Turcja", "itaka")],
        limit=5,
    )
    assert [(p.offer.country, p.offer.provider) for p in picked] == [
        ("Grecja", "itaka"), ("Turcja", "itaka")
    ]


async def test_plan_relaxes_budget_and_flags_it(db_session, seeded, no_gemini):
    resp = await service_mod.plan_trip(
        db_session, PlannerRequest(query="Egipt w marcu do 2000 zł"), today=TODAY
    )
    assert any("15%" in r for r in resp.relaxations)
    assert resp.offers and all(o.over_budget for o in resp.offers)
    assert all(o.price_per_person <= 2300 for o in resp.offers)
    assert "Ponad Twój budżet" in resp.offers[0].watch_out


async def test_plan_with_gemini_guards_against_invented_data(db_session, seeded, monkeypatch):
    monkeypatch.setattr(service_mod.settings, "gemini_api_key", "test-key")
    calls = []

    async def fake_generate_json(*, system, prompt, schema, temperature=0.2, client=None):
        calls.append(prompt)
        if len(calls) == 1:  # criteria
            return {
                "countries": ["Egipt", "Atlantyda"],
                "date_from": "2031-03-01",
                "date_to": "2031-03-31",
                "duration_min": 7,
                "duration_max": 8,
                "budget": 3000,
                "budget_basis": "per_person",
                "meal_types": ["all_inclusive"],
            }
        return {  # explanation: O1 invents a price, O2 is grounded
            "summary": "Wybrałem hotele w Egipcie w marcu, najtańszy za 2100 zł.",
            # O3 repeats the user's budget as if it were a price: must be rejected.
            "offers": [
                {"ref": "O1", "why": "Super cena, tylko 1799 zł!", "watch_out": ""},
                {"ref": "O2", "why": "Dobry stosunek ceny do oceny.", "watch_out": "Sprawdź plażę."},
                # O4 borrows O1's price: valid for O1, not for O4.
                {"ref": "O4", "why": "Kosztuje 2100 zł za osobę.", "watch_out": ""},
                {"ref": "O3", "why": "Cena tej oferty to 3000 zł.", "watch_out": ""},
                {"ref": "O99", "why": "Hotel, którego nie ma.", "watch_out": ""},
            ],
        }

    monkeypatch.setattr(service_mod, "generate_json", fake_generate_json)
    monkeypatch.setattr(explain_mod, "generate_json", fake_generate_json)

    resp = await service_mod.plan_trip(
        db_session, PlannerRequest(query="tydzień w Egipcie w marcu, AI, do 3000 zł"), today=TODAY
    )
    assert resp.criteria_source == "gemini" and resp.explanation_source == "gemini"
    assert resp.criteria.countries == ["Egipt"]
    assert any("Atlantyda" in w for w in resp.warnings)
    assert "1799" not in resp.offers[0].why  # rejected, template used instead
    assert "2 100 zł" in resp.offers[0].why
    assert resp.offers[1].why == "Dobry stosunek ceny do oceny."
    assert "3000" not in resp.offers[2].why
    assert resp.offers[3].price_per_person != Decimal("2100.00")
    assert "Kosztuje 2100" not in resp.offers[3].why
    assert {o.ref for o in resp.offers} == {f"O{i + 1}" for i in range(len(resp.offers))}
    assert "Kreta" not in calls[1]  # model only sees selected offers


async def test_plan_falls_back_when_gemini_fails(db_session, seeded, monkeypatch):
    from app.planner.gemini import GeminiError

    monkeypatch.setattr(service_mod.settings, "gemini_api_key", "test-key")

    async def boom(**kwargs):
        raise GeminiError("HTTP 500")

    monkeypatch.setattr(service_mod, "generate_json", boom)
    monkeypatch.setattr(explain_mod, "generate_json", boom)
    resp = await service_mod.plan_trip(
        db_session, PlannerRequest(query="Egipt marzec do 3000 zł"), today=TODAY
    )
    assert resp.criteria_source == "rules" and resp.explanation_source == "rules"
    assert resp.offers
    assert any("Gemini" in w for w in resp.warnings)


def test_status_endpoint(monkeypatch):
    monkeypatch.setattr(service_mod.settings, "gemini_api_key", "")
    with TestClient(app) as client:
        r = client.get("/api/planner/status")
    assert r.status_code == 200 and r.json() == {"gemini_configured": False, "model": None}


# --------------------------------------------------------------------------- Gemini client


async def test_gemini_client_falls_back_to_older_request_form(monkeypatch):
    import httpx

    from app.planner import gemini

    monkeypatch.setattr(gemini.settings, "gemini_api_key", "k")
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        body = json.loads(request.content)
        seen.append(body["generationConfig"])
        assert request.headers["x-goog-api-key"] == "k"
        if "responseJsonSchema" in body["generationConfig"]:
            return httpx.Response(400, json={"error": {"message": "Unknown field"}})
        text = '```json\n{"countries": ["Grecja"]}\n```'
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        out = await gemini.generate_json(system="s", prompt="p", schema={"type": "object"}, client=client)
    assert out == {"countries": ["Grecja"]}
    assert len(seen) == 2 and "responseFormat" in seen[1]


async def test_gemini_client_raises_on_server_error(monkeypatch):
    import httpx

    from app.planner import gemini

    monkeypatch.setattr(gemini.settings, "gemini_api_key", "k")
    transport = httpx.MockTransport(lambda r: httpx.Response(429, json={"error": "quota"}))
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(gemini.GeminiError):
            await gemini.generate_json(system="s", prompt="p", schema={}, client=client)

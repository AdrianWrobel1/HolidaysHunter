"""Exim Tours, Grecos and Anex Tour: real answers saved on Dec 13 2026, run through the
normalizers, plus the requests the importers send.

Expected values were read by hand from the saved JSON (and from the cards on the sites
when the data was captured), never copied from the normalizers' output. Refresh
``fixtures/new_providers_live.json`` and re-check by hand if an agency changes its data.
No network, no database.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from app.core.party import Party
from app.models.enums import MealType, Provider, TransportType
from app.providers.anex import provider as anex_provider
from app.providers.anex.normalizer import AnexNormalizer
from app.providers.exim import provider as exim_provider
from app.providers.exim.normalizer import EximNormalizer
from app.providers.grecos import provider as grecos_provider
from app.providers.grecos.normalizer import GrecosNormalizer, party_from_query
from app.providers.registry import get_all_providers

LIVE = json.loads(
    (Path(__file__).parent / "fixtures" / "new_providers_live.json").read_text("utf-8")
)


def test_registered():
    assert {Provider.EXIM, Provider.GRECOS, Provider.ANEX} <= set(get_all_providers())


# --- Exim -----------------------------------------------------------------------------


def test_exim_default_offer():
    o = EximNormalizer().normalize(LIVE["exim_default"]["tours"][0])
    assert o is not None
    assert o.provider == Provider.EXIM
    assert o.hotel_name == "SENTIDO NAGA BAY"
    assert (o.country, o.region, o.city) == ("Egipt", "Hurghada", "Safaga")
    assert (o.departure_date, o.return_date, o.duration_nights) == (
        date(2027, 1, 14),
        date(2027, 1, 21),
        7,
    )
    assert o.departure_city == "Poznań"
    assert (o.outbound_time, o.return_time) == ("08:40", "04:00")
    assert o.arrival_airport == "HRG"
    assert (o.adults, o.children, o.child_ages) == (2, 0, None)
    assert o.price_total == Decimal("8178.00")
    assert o.price_per_person == Decimal("4089.00")
    assert o.meal_type == MealType.ALL_INCLUSIVE
    assert o.transport_type == TransportType.FLIGHT
    assert o.hotel_stars == 5.0
    assert (o.hotel_rating, o.review_count, o.review_source) == (9.8, 3020, "trustyou")
    assert o.offer_url.startswith(
        "https://www.exim.pl/kierunki/egipt/hurghada/safaga/sentido-naga-bay?"
    )
    assert o.external_id == "exim:424694:2027-01-14:7n:POZ:5"
    assert o.hotel_lat and o.hotel_lon
    assert {"zjezdzalnie", "przy_plazy", "piaszczysta_plaza"} <= set(o.hotel_features)


def test_exim_all_default_offers_normalize():
    n = EximNormalizer()
    offers = [n.normalize(t) for t in LIVE["exim_default"]["tours"]]
    assert all(offers), n.rejections
    assert len({o.external_id for o in offers}) == len(offers)


def test_exim_family_price_is_for_the_whole_family():
    o = EximNormalizer().normalize(LIVE["exim_family"]["tours"][0])
    assert o is not None
    # 2 x 6929 + child 7: 2139 + child 12: 6929 = 22926 (the card's total)
    assert (o.adults, o.children, o.child_ages) == (2, 2, [7, 12])
    assert o.price_total == Decimal("22926.00")
    assert o.price_per_person == Decimal("5731.50")
    assert o.departure_city == "Warszawa"


def test_exim_rejects_foreign_currency():
    raw = json.loads(json.dumps(LIVE["exim_default"]["tours"][0]))
    raw["tour"]["price"]["currencyCode"] = "EUR"
    n = EximNormalizer()
    assert n.normalize(raw) is None
    assert n.last_rejection_reason == "price in EUR"


def test_exim_request_carries_the_family():
    party = Party(adults=2, child_birth_dates=(date(2019, 5, 10), date(2014, 3, 1)))
    p = exim_provider.search_params(
        ["64419", "64420"], date(2027, 1, 5), date(2027, 1, 18), party, [3850]
    )
    assert p["d"] == "64419|64420"
    assert (p["dd"], p["rd"]) == ("2027-01-05", "2027-01-18")
    assert (p["ac1"], p["kc1"], p["ka1"]) == ("2", "2", "7|12")
    assert p["to"] == "3850"
    assert "ka1" not in exim_provider.search_params(
        ["1"], date(2027, 1, 5), date(2027, 1, 18), None, [1]
    )


def test_exim_destinations_from_the_site_picker():
    picker = {
        "filterValuesApiResponseModel": {
            "geo": {
                "categories": [
                    {"children": [{"name": "Egipt", "id": "st63042", "children": []}]},
                    {
                        "children": [
                            {
                                "name": "Egipt",
                                "id": "st63042",
                                "children": [
                                    {"name": "Hurghada", "id": "dest64419"},
                                    {"name": "Marsa Alam", "id": "dest64420"},
                                ],
                            },
                            {"name": "Malediwy", "id": "dest220441", "children": []},
                        ]
                    },
                ]
            }
        }
    }
    assert exim_provider.parse_destinations(picker) == {
        "Egipt": ["64419", "64420"],
        "Malediwy": ["220441"],
    }


def test_exim_airports_follow_departure_cities():
    assert exim_provider.airport_ids(["Katowice", "Gdańsk"]) == [1149, 1862]
    assert exim_provider.airport_ids(["Warszawa"]) == [3850, 4380, 4381]
    assert len(exim_provider.airport_ids(None)) == len(exim_provider.POLISH_AIRPORTS)


# --- Grecos ---------------------------------------------------------------------------


def test_grecos_default_offer():
    o = GrecosNormalizer().normalize(LIVE["grecos_default"][0])
    assert o is not None
    assert o.provider == Provider.GRECOS
    assert o.hotel_name == "Hotel Cavo Maris Beach"
    assert (o.country, o.region, o.city) == ("Cypr", "Larnaka", "Protaras")
    # "So 6.11.2027", 7 nights (Grecos' term list: 15.10 -> 22.10 is "7")
    assert (o.departure_date, o.return_date, o.duration_nights) == (
        date(2027, 11, 6),
        date(2027, 11, 13),
        7,
    )
    assert o.departure_city == "Katowice"
    assert o.price_total == Decimal("5834.00")
    assert o.price_per_person == Decimal("2917.00")
    assert (o.adults, o.children) == (2, 0)
    assert o.meal_type == MealType.BED_AND_BREAKFAST
    assert o.hotel_stars == 4.0
    assert o.offer_url.startswith(
        "https://www.grecos.pl/wakacje/cypr/hotel-cavo-maris-beach?offercode="
    )
    assert o.offer_url.endswith("&Adults=2&Children=0")
    assert o.external_id == "grecos:LCACAMA:2027-11-06:7n:KATOWICE:bed_and_breakfast"


def test_grecos_greece_offers_and_features():
    n = GrecosNormalizer()
    offers = [n.normalize(r) for r in LIVE["grecos_default"][1:]]
    assert all(offers), n.rejections
    assert {o.country for o in offers} == {"Grecja"}
    coralli, nikolas, evi = offers
    assert coralli.meal_type == MealType.SELF_CATERING
    assert "przy_plazy" in coralli.hotel_features
    assert {"aquapark", "dla_rodzin"} <= set(nikolas.hotel_features)
    assert evi.hotel_lat == pytest.approx(36.33413)  # "36,33413" on the card


def test_grecos_family_counts_children_by_birth_date():
    o = GrecosNormalizer().normalize(LIVE["grecos_family"][0])
    assert o is not None
    # The query says Adults=3&Children=1 (the 13-year-old takes an adult bed) but two
    # birth dates: 2 adults + children of 8 and 13 on 1.10.2027.
    assert (o.adults, o.children, o.child_ages) == (2, 2, [8, 13])
    assert o.price_total == Decimal("9208.00")
    assert o.price_per_person == Decimal("2302.00")


def test_grecos_party_query():
    assert grecos_provider.party_params(None) == {"Adults": "2", "Children": "0"}
    party = Party(adults=2, child_birth_dates=(date(2014, 3, 1), date(2019, 5, 10)))
    assert grecos_provider.party_params(party) == {
        "Adults": "2",
        "Children": "2",
        "Child1": "20140301",
        "Child2": "20190510",
    }
    assert party_from_query("&Adults=2&Children=0", date(2027, 1, 1)) == (2, [])


# --- Anex -----------------------------------------------------------------------------


def _anex(raw: dict, party: Party | None = None, ages: list[int] | None = None) -> dict:
    return {
        **raw,
        "_country": "Egipt",
        "_asked_adults": party.adults if party else 2,
        "_asked_ages": ages or [],
        "_party": party.as_dict() if party else None,
    }


def test_anex_default_offer():
    o = AnexNormalizer().normalize(_anex(LIVE["anex_default"][0]["prices"][0]))
    assert o is not None
    assert o.provider == Provider.ANEX
    assert o.hotel_name == "Mazar Resort & Spa Sharm El Sheikh"
    assert (o.country, o.region, o.city) == ("Egipt", "Sharm El-Sheikh", "Sharks Bay")
    assert (o.departure_date, o.return_date, o.duration_nights) == (
        date(2027, 1, 5),
        date(2027, 1, 12),
        7,
    )
    assert o.departure_city == "Warszawa"
    # converted_price (PLN) for the whole party; "price" is 777 EUR
    assert o.price_total == Decimal("3574.20")
    assert o.price_per_person == Decimal("1787.10")
    assert o.meal_type == MealType.ALL_INCLUSIVE
    assert o.hotel_stars == 3.0
    assert (o.hotel_rating, o.review_count) == (9.0, 489)
    assert o.offer_url == "https://anextour.com.pl/hotels/egypt/mazar-resortspa-sharm-el-sheikh"
    assert o.external_id == "anex:2944:2027-01-05:7n:1885:6"


def test_anex_features_from_hotel_attributes():
    o = AnexNormalizer().normalize(_anex(LIVE["anex_default"][0]["prices"][2]))
    assert o is not None
    assert {"piaszczysta_plaza", "dla_rodzin"} <= set(o.hotel_features)


def test_anex_family_price():
    party = Party(adults=2, child_birth_dates=(date(2014, 6, 1), date(2019, 6, 1)))
    o = AnexNormalizer().normalize(_anex(LIVE["anex_family"][0]["prices"][1], party, [7, 12]))
    assert o is not None
    assert (o.adults, o.children, o.child_ages) == (2, 2, [7, 12])
    assert o.price_total == Decimal("6610.20")
    assert o.price_per_person == Decimal("1652.55")


def test_anex_rejects_other_head_count_and_aged_children():
    n = AnexNormalizer()
    # priced for 4 people, but we asked for 2 adults
    assert n.normalize(_anex(LIVE["anex_family"][0]["prices"][1])) is None
    # a child who turns 8 before the 5.01.2027 departure was sent as 7
    party = Party(adults=2, child_birth_dates=(date(2014, 6, 1), date(2019, 1, 2)))
    assert n.normalize(_anex(LIVE["anex_family"][0]["prices"][1], party, [7, 12])) is None
    assert n.last_rejection_reason == "children's ages differ on the departure day"


def test_anex_request_and_departure_cities():
    party = Party(adults=2, child_birth_dates=(date(2019, 5, 10),))
    p = anex_provider.search_params(10, "warszawa", date(2027, 1, 5), date(2027, 1, 18), party, 2)
    assert (p["STATE"], p["TOWNFROM"], p["ADULT"], p["CHILD"], p["AGES"]) == (
        "10",
        "warszawa",
        "2",
        "1",
        "7",
    )
    assert (p["CHECKIN_BEG"], p["CHECKIN_END"], p["PRICE_PAGE"], p["CURRENCY"]) == (
        "20270105",
        "20270118",
        "2",
        "4",
    )
    towns = {"Warszawa": "warszawa", "Katowice": "katowice", "Krakow": "krakow"}
    assert anex_provider.town_slugs(None, towns) == ["warszawa", "katowice"]
    assert anex_provider.town_slugs(["Kraków", "Katowice"], towns) == ["katowice", "krakow"]


# --- Importers against a fake site ------------------------------------------------------


def _patch_client(monkeypatch, module, handler):
    real = httpx.AsyncClient

    def fake(*args, **kwargs):
        kwargs.pop("verify", None)
        return real(*args, transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(module.httpx, "AsyncClient", fake)


async def test_exim_provider_pages_and_windows(monkeypatch):
    calls: list[httpx.Request] = []
    tour = LIVE["exim_default"]["tours"][0]

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path.endswith("getfilter"):
            return httpx.Response(
                200,
                json={
                    "filterValuesApiResponseModel": {
                        "geo": {
                            "categories": [
                                {
                                    "children": [
                                        {
                                            "name": "Egipt",
                                            "id": "st1",
                                            "children": [{"id": "dest64419"}],
                                        }
                                    ]
                                }
                            ]
                        }
                    }
                },
            )
        window = request.url.params["dd"]
        return httpx.Response(200, json={"toursCount": 1, "tours": [{**tour, "detailUrl": window}]})

    monkeypatch.setattr(exim_provider, "_destinations_cache", None)
    _patch_client(monkeypatch, exim_provider, handler)
    offers = await exim_provider.EximProvider().fetch_offers({"country": ["Egipt"]})
    searches = [c for c in calls if c.url.path.endswith("getsearchresult")]
    assert len(searches) == len(offers) == 9  # one page per departure window
    assert searches[0].url.params["d"] == "64419"
    assert await exim_provider.EximProvider().fetch_offers({"country": ["Kuba"]}) == []


async def test_grecos_provider_keeps_only_the_country(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=LIVE["grecos_default"])

    async def no_ssl():
        return True

    monkeypatch.setattr(grecos_provider, "grecos_ssl_context", no_ssl)
    _patch_client(monkeypatch, grecos_provider, handler)
    cyprus = await grecos_provider.GrecosProvider().fetch_offers({"country": ["Cypr"]})
    assert [o["Hotel_Name"] for o in cyprus] == [
        "Hotel Cavo Maris Beach"
    ]  # same term in every window
    assert await grecos_provider.GrecosProvider().fetch_offers({"country": ["Egipt"]}) == []


async def test_anex_provider_marks_what_it_asked(monkeypatch):
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path == "/search/States":
            return httpx.Response(200, json=[{"state": 10, "stateName": "Egipt"}])
        if request.url.path.endswith("TownFroms"):
            return httpx.Response(200, json=[{"townName": "Warszawa", "secondLevel": "warszawa"}])
        if request.url.params["CHECKIN_BEG"] != calls[2].url.params["CHECKIN_BEG"]:
            return httpx.Response(400, text="No hotel suitable for the filter was found.")
        return httpx.Response(200, json=LIVE["anex_default"])

    monkeypatch.setattr(anex_provider, "_states_cache", None)
    monkeypatch.setattr(anex_provider, "_towns_cache", None)
    _patch_client(monkeypatch, anex_provider, handler)
    offers = await anex_provider.AnexProvider().fetch_offers(
        {"country": ["Egipt"], "departure_city": ["Warszawa"]}
    )
    assert len(offers) == 4
    assert offers[0]["_country"] == "Egipt" and offers[0]["_asked_adults"] == 2
    normalized = [AnexNormalizer().normalize(o) for o in offers]
    assert all(normalized)


def test_raw_records_are_json_serialisable():
    """Raw records are stored by the import audit; they must stay plain JSON."""
    party = Party(adults=2, child_birth_dates=(date(2019, 5, 10),))
    json.dumps(_anex(LIVE["anex_default"][0]["prices"][0], party, [7]), ensure_ascii=False)

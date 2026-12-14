"""Normalizer behaviour on real provider records (taken from the saved pages) and variants of them.

Replaces the old per-provider tests that fed invented flat dictionaries no provider ever sends.
Each test starts from a real record and changes only the field under test.
"""

from __future__ import annotations

import copy
import json
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.models.enums import MealType, Provider, TransportType
from app.providers.common import resolve_meal_type, slugify
from app.providers.itaka.normalizer import ItakaNormalizer
from app.providers.rainbow.normalizer import RainbowNormalizer
from app.providers.tui.normalizer import TuiNormalizer
from app.providers.wakacje_pl.normalizer import WakacjePlNormalizer
from tests.test_golden_pages import SOURCES, _raw


def _record(provider: Provider, predicate) -> dict[str, Any]:
    for raw in _raw(provider):
        if predicate(raw):
            return copy.deepcopy(dict(raw))
    raise AssertionError(f"no matching {provider.value} record")


def _itaka(code: str = "FUERIOC") -> dict[str, Any]:
    return _record(Provider.ITAKA, lambda r: r.get("supplierObjectId") == code)


def _rainbow(name: str = "Irini Studios Lesvos") -> dict[str, Any]:
    return _record(Provider.RAINBOW, lambda r: r["BazoweInformacje"]["OfertaNazwa"] == name)


def _wakacje(name: str = "Club Side Coast") -> dict[str, Any]:
    return _record(Provider.WAKACJE_PL, lambda r: r.get("name") == name)


def _tui(name: str = "Hotel Rose Village") -> dict[str, Any]:
    return _record(Provider.TUI, lambda r: r.get("hotelName") == name)


# --------------------------------------------------------------------------- shared helpers


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("All inclusive", MealType.ALL_INCLUSIVE),
        ("All inclusive ultra 24h", MealType.ALL_INCLUSIVE),
        ("Ultra All Inclusive", MealType.ALL_INCLUSIVE),
        ("Ultra Ai", MealType.ALL_INCLUSIVE),
        ("All Inclusive Ultra", MealType.ALL_INCLUSIVE),
        ("2 posiłki", MealType.HALF_BOARD),
        ("Śniadania i obiadokolacje", MealType.HALF_BOARD),
        ("3 posiłki", MealType.FULL_BOARD),
        ("Pełne wyżywienie", MealType.FULL_BOARD),
        ("Śniadania", MealType.BED_AND_BREAKFAST),
        ("Śniadanie", MealType.BED_AND_BREAKFAST),
        ("Bez wyżywienia", MealType.SELF_CATERING),
        ("Wg programu imprezy", MealType.UNKNOWN),
        ("Wyżywienie zgodnie z programem", MealType.UNKNOWN),
        ("", MealType.UNKNOWN),
        (None, MealType.UNKNOWN),
    ],
)
def test_meal_names_seen_on_provider_pages(raw: str | None, expected: MealType) -> None:
    assert resolve_meal_type(raw) == expected


def test_slugify_matches_provider_slugs() -> None:
    assert slugify("Hotel Kadikale Resort Spa & Wellness") == "hotel-kadikale-resort-spa-and-wellness"
    assert slugify("Hotel Barceló Punta Umbría") == "hotel-barcelo-punta-umbria"
    assert slugify("Złote Piaski") == "zlote-piaski"


# --------------------------------------------------------------------------- ITAKA


class TestItaka:
    def setup_method(self) -> None:
        self.n = ItakaNormalizer()

    def test_prices_are_grosze_also_for_cheap_offers(self) -> None:
        raw = _itaka()
        raw["price"] = 89800
        for p in raw["participants"]:
            p["price"] = 44900
        offer = self.n.normalize(raw)
        assert offer.price_total == Decimal("898.00")
        assert offer.price_per_person == Decimal("449.00")

    def test_nights_come_from_hotel_dates_not_days(self) -> None:
        offer = self.n.normalize(_itaka("AYTCRYP"))  # "7.05 - 12.05.2027 (6 dni)"
        assert (offer.departure_date, offer.return_date, offer.duration_nights) == (
            date(2027, 5, 7), date(2027, 5, 12), 5
        )

    def test_child_is_counted(self) -> None:
        raw = _itaka()
        raw["participants"].append({"price": 100000, "type": "child"})
        offer = self.n.normalize(raw)
        assert (offer.adults, offer.children) == (2, 1)

    def test_link_matches_page_format(self) -> None:
        offer = self.n.normalize(_itaka())
        assert offer.offer_url.startswith(
            "https://www.itaka.pl/wczasy/wyspy-kanaryjskie/fuerteventura/hotel-r2-rio-calma,FUERIOC/?id="
        )
        assert " " not in offer.offer_url

    def test_round_trip_link_uses_wycieczki(self) -> None:
        raw = _itaka()
        raw["rateType"] = "roundTrip"
        assert "/wycieczki/" in self.n.normalize(raw).offer_url

    def test_star_category_and_rating_scale(self) -> None:
        offer = self.n.normalize(_itaka("AYTCRYP"))  # hotelRating 50, customers 4.9/6
        assert offer.hotel_stars == 5.0
        assert offer.hotel_rating == 8.2

    def test_unmapped_meal_is_unknown_not_guessed(self) -> None:
        raw = _itaka()
        next(s for s in raw["segments"] if s["type"] == "hotel")["meal"] = {"id": "Z", "title": "Coś nowego"}
        assert self.n.normalize(raw).meal_type == MealType.UNKNOWN

    @pytest.mark.parametrize(
        ("mutate", "reason"),
        [
            (lambda r: r.pop("price"), "missing price"),
            (lambda r: r.update(id=None), "missing offer id"),
            (
                lambda r: r.update(segments=[s for s in r["segments"] if s["type"] != "flight"]),
                "no transport in offer (hotel only, not a package)",
            ),
            (
                lambda r: next(s for s in r["segments"] if s["type"] == "hotel").pop("beginDate"),
                "missing stay dates",
            ),
            (lambda r: r.update(participants=[]), "unknown number of travellers"),
        ],
    )
    def test_rejects_incomplete_offers_with_reason(self, mutate, reason: str) -> None:
        raw = _itaka()
        mutate(raw)
        assert self.n.normalize(raw) is None
        assert self.n.last_rejection_reason == reason
        assert self.n.rejections[reason] == 1


# --------------------------------------------------------------------------- Rainbow


class TestRainbow:
    def setup_method(self) -> None:
        self.n = RainbowNormalizer()

    def test_price_flagged_per_person(self) -> None:
        offer = self.n.normalize(_rainbow())
        assert (offer.price_per_person, offer.price_total, offer.adults) == (
            Decimal("1526.00"), Decimal("3052.00"), 2
        )

    def test_price_flagged_for_everyone(self) -> None:
        raw = _rainbow()
        raw["Cena"]["CzyCenaZaOsobe"] = False
        offer = self.n.normalize(raw)
        assert (offer.price_per_person, offer.price_total) == (Decimal("763.00"), Decimal("1526.00"))

    def test_child_counted_from_birth_date(self) -> None:
        raw = _rainbow()
        raw["BazoweInformacje"]["DatyUrodzenia"] = ["1990-01-01", "1990-01-01", "2018-05-05"]
        offer = self.n.normalize(raw)
        assert (offer.adults, offer.children) == (2, 1)
        assert offer.price_total == Decimal("4578.00")

    def test_priced_departure_stop_is_the_one_in_offer_key(self) -> None:
        raw = _rainbow()  # stops: Katowice (in key), Warszawa Chopin
        raw["Przystanki"].reverse()
        assert self.n.normalize(raw).departure_city == "Katowice"

    def test_departure_date_is_local_date(self) -> None:
        raw = _rainbow()
        raw["TerminWyjazdu"] = "2026-08-22T22:30:00Z"  # 00:30 on 23.08 in Warsaw
        assert self.n.normalize(raw).departure_date == date(2026, 8, 23)

    def test_external_id_ignores_price_but_separates_departures(self) -> None:
        base = self.n.normalize(_rainbow()).external_id
        cheaper = _rainbow()
        cheaper["Cena"]["Cena"] = 999
        assert self.n.normalize(cheaper).external_id == base

        other_date = _rainbow()
        other_date["TerminWyjazdu"] = "2026-08-30T18:20:00Z"
        other_meal = _rainbow()
        other_meal["Wyzywienia"] = [{"Nazwa": "All inclusive", "Url": "all-inclusive"}]
        other_airport = _rainbow()
        other_airport["UnikalnyKluczOferty"] = ""
        other_airport["Przystanki"].reverse()
        ids = {
            base,
            self.n.normalize(other_date).external_id,
            self.n.normalize(other_meal).external_id,
            self.n.normalize(other_airport).external_id,
        }
        assert len(ids) == 4

    def test_hidden_rating_is_not_used(self) -> None:
        assert self.n.normalize(_rainbow()).hotel_rating is None  # CzyPokazywac: false

    @pytest.mark.parametrize(
        ("mutate", "reason"),
        [
            (lambda r: r.update(TerminWyjazdu=None), "missing departure date"),
            (lambda r: r["Cena"].update(Cena=0), "missing price"),
            (lambda r: r["Cena"].pop("CzyCenaZaOsobe"), "price basis (per person / total) unknown"),
            (lambda r: r.update(Przystanki=[]), "missing departure airport"),
            (lambda r: r["BazoweInformacje"].update(DatyUrodzenia=[]), "unknown number of travellers"),
            (lambda r: r["BazoweInformacje"].update(OfertaUrl=None), "missing offer link"),
        ],
    )
    def test_rejects_incomplete_offers_with_reason(self, mutate, reason: str) -> None:
        raw = _rainbow()
        mutate(raw)
        assert self.n.normalize(raw) is None
        assert self.n.last_rejection_reason == reason


# --------------------------------------------------------------------------- Wakacje.pl


class TestWakacje:
    def setup_method(self) -> None:
        self.n = WakacjePlNormalizer()

    def test_total_price_split_per_person(self) -> None:
        offer = self.n.normalize(_wakacje())
        assert (offer.price_total, offer.price_per_person) == (Decimal("4139.00"), Decimal("2069.50"))

    def test_per_person_search(self) -> None:
        raw = _wakacje()
        raw["_search"] = {**raw["_search"], "total_price": False}
        offer = self.n.normalize(raw)
        assert (offer.price_total, offer.price_per_person) == (Decimal("8278.00"), Decimal("4139.00"))

    def test_fields_come_from_offer_data(self) -> None:
        offer = self.n.normalize(_wakacje())
        assert offer.departure_city == "Bydgoszcz"
        assert offer.hotel_stars == 5.0
        assert offer.hotel_rating == 7.2
        assert offer.transport_type == TransportType.FLIGHT
        assert offer.city == "Side"
        assert offer.image_url.startswith("https://i.wakacje.pl/no-index/hotel/")

    def test_external_id_separates_departures_of_one_hotel(self) -> None:
        a = _wakacje()
        b = _wakacje()
        b["departureDate"], b["returnDate"] = "2027-10-27", "2027-11-03"
        c = _wakacje()
        c["departurePlaceCode"] = "KTW"
        ids = {self.n.normalize(x).external_id for x in (a, b, c)}
        assert len(ids) == 3

    @pytest.mark.parametrize(
        ("mutate", "reason"),
        [
            (lambda r: r.update(_href=None), "missing offer link"),
            (lambda r: r.update(price=None), "missing price"),
            (lambda r: r.update(departurePlace=None), "missing departure place"),
            (lambda r: r.update(_search={}), "search set-up (travellers / price basis) unknown"),
            (lambda r: r.update(returnDate=None), "missing departure or return date"),
        ],
    )
    def test_rejects_incomplete_offers_with_reason(self, mutate, reason: str) -> None:
        raw = _wakacje()
        mutate(raw)
        assert self.n.normalize(raw) is None
        assert self.n.last_rejection_reason == reason


# --------------------------------------------------------------------------- TUI


class TestTui:
    def setup_method(self) -> None:
        self.n = TuiNormalizer()

    def test_real_offer(self) -> None:
        offer = self.n.normalize(_tui())
        assert offer.external_id.startswith("WROBOJ20260908")
        assert (offer.price_per_person, offer.price_total) == (Decimal("941"), Decimal("1882"))
        assert offer.hotel_rating == 8.0  # TripAdvisor 4/5
        assert offer.offer_url.startswith(
            "https://www.tui.pl/wypoczynek/bulgaria/riwiera-bulgarska/hotel-rose-village-boj11227/OfferCodeWS/"
        )

    def test_children_parsed_from_participants(self) -> None:
        raw = _tui()
        raw["participants"] = "2 Dorosłych + 1 Dzieci"
        offer = self.n.normalize(raw)
        assert (offer.adults, offer.children) == (2, 1)

    @pytest.mark.parametrize(
        ("mutate", "reason"),
        [
            (lambda r: r.pop("offerCode"), "missing offerCode"),
            (lambda r: r.pop("departureAirport"), "missing departure airport"),
            (lambda r: r.update(offerUrl=None), "missing offer link"),
            (lambda r: r.pop("breadcrumbs"), "missing country"),
            (lambda r: r.update(departureDate=None), "missing departure date"),
            (
                lambda r: r.update(
                    discountPerPersonPrice=None, originalPerPersonPrice=None,
                    discountFullPrice=None, originalFullPrice=None,
                ),
                "missing price",
            ),
        ],
    )
    def test_rejects_incomplete_offers_with_reason(self, mutate, reason: str) -> None:
        raw = _tui()
        mutate(raw)
        assert self.n.normalize(raw) is None
        assert self.n.last_rejection_reason == reason


def test_records_are_json_serialisable() -> None:
    """Raw records are stored by the import audit; they must stay plain JSON."""
    for provider in SOURCES:  # providers with a saved search page
        json.dumps(list(_raw(provider)), ensure_ascii=False)

"""Hotel facts: facility tags from agency data, OSM distance maths, sentence search."""

import json
from datetime import date
from pathlib import Path

import pytest

from app.hotels.features import itaka_features, rainbow_features, tags_from_text, tui_features
from app.hotels.osm import (
    airport_candidates,
    airports_from,
    distance_to_geometry_m,
    estimate_route,
    nearest_beach,
)
from app.planner.nl_search import SYSTEM, parse_rules, to_filters
from app.providers.rainbow.normalizer import RainbowNormalizer
from app.providers.tui.normalizer import TuiNormalizer

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = date(2026, 12, 13)
COUNTRIES = ["Grecja", "Turcja", "Egipt", "Hiszpania", "Bułgaria"]
DEPS = ["Warszawa", "Katowice", "Kraków"]


# --- facilities ------------------------------------------------------------------------

def test_itaka_facilities_and_assets():
    content = {
        "facilities": [
            {"id": "animations-for-kids", "title": "Animacje dla dzieci"},
            {"id": "by-the-beach", "title": "Przy plaży"},
            {"id": "wifi", "title": "Wi-Fi gratis"},
        ],
        "categories": [{"id": "itaka-family", "title": "ITAKA Family"}],
        "assets": ["6 basenów i 3 brodziki dla dzieci", "miniklub, animacje, plac zabaw dla dzieci"],
        "newContent": {"assets": ["aquapark z 33 zjeżdżalniami"]},
    }
    assert itaka_features(content) == [
        "aquapark", "zjezdzalnie", "brodzik", "animacje_dzieci", "miniclub", "plac_zabaw",
        "przy_plazy", "dla_rodzin",
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("5 basenów i brodzik", {"brodzik"}),
        ("basen z wydzieloną częścią dla dzieci", {"brodzik"}),
        ("kilkanaście basenów, w tym dla dzieci", {"brodzik"}),
        ("miniaquapark", {"aquapark", "zjezdzalnie"}),
        ("basen ze zjeżdżalniami", {"zjezdzalnie"}),
        ("blisko plaży i rozrywek w Faliraki", set()),
        ("tuż przy piaszczystej plaży", {"przy_plazy", "piaszczysta_plaza"}),
        ("restauracja przy plaży", set()),
        ("programy rozrywkowe dla dzieci i dorosłych", {"animacje_dzieci"}),
        ("animacje dla dorosłych i dla dzieci", {"animacje_dzieci"}),
        ("bogaty program animacji", set()),
        ("Kids Club", {"miniclub"}),
    ],
)
def test_text_rules(text, expected):
    assert tags_from_text([text]) == expected


def test_tui_attributes_and_features():
    offer = {
        "offerAttributes": [{"label": "Aquapark", "code": "GT03#TUZ-AQUA"}, {"label": "Dla rodzin", "code": "GT03#TUZ-FAM"}],
        "features": ["basen dla dzieci", "plac zabaw dla dzieci", "kameralny hotel"],
    }
    assert tui_features(offer) == ["aquapark", "zjezdzalnie", "brodzik", "plac_zabaw", "dla_rodzin"]


def test_tui_normalizer_keeps_coords_and_arrival_airport():
    data = json.loads((FIXTURES / "tui_api_live.json").read_text())
    raw = data["default"]["offers"][0]
    n = TuiNormalizer().normalize(raw)
    assert n.hotel_lat == pytest.approx(27.863142)
    assert n.hotel_lon == pytest.approx(34.314706)
    assert n.arrival_airport == "SSH"
    assert n.hotel_features == []


def test_rainbow_photo_captions():
    data = json.loads((FIXTURES / "family_pricing_live.json").read_text())
    raw = dict(data["rainbow_default"][0])
    raw["ZdjeciaZOpisami"] = [{"Alt": "Brodzik dla dzieci przy basenie"}, {"Alt": "Aquapark hotelowy"}]
    assert rainbow_features(raw) == ["aquapark", "zjezdzalnie", "brodzik", "dla_rodzin"]
    n = RainbowNormalizer().normalize(raw)
    assert n is not None and "brodzik" in n.hotel_features


# --- OSM maths ---------------------------------------------------------------------------

def test_distance_to_polyline_and_inside_polygon():
    # a beach way ~0.001 deg of latitude (≈111 m) north of the hotel
    line = [{"lat": 36.001, "lon": 31.0}, {"lat": 36.001, "lon": 31.01}]
    d = distance_to_geometry_m(36.0, 31.005, line)
    assert 105 < d < 118
    square = [
        {"lat": 35.999, "lon": 30.999}, {"lat": 35.999, "lon": 31.001},
        {"lat": 36.001, "lon": 31.001}, {"lat": 36.001, "lon": 30.999}, {"lat": 35.999, "lon": 30.999},
    ]
    assert distance_to_geometry_m(36.0, 31.0, square) == 0.0


def test_nearest_beach_picks_closest_and_name():
    els = [
        {"type": "way", "tags": {"name": "Far"}, "geometry": [{"lat": 36.01, "lon": 31.0}, {"lat": 36.01, "lon": 31.01}]},
        {"type": "relation", "tags": {"name": "Near"}, "members": [
            {"geometry": [{"lat": 36.002, "lon": 31.0}, {"lat": 36.002, "lon": 31.01}]}]},
    ]
    b = nearest_beach(36.0, 31.005, els)
    assert b.name == "Near" and 200 < b.distance_m < 240
    assert nearest_beach(36.0, 31.0, []) is None


def test_airport_choice_prefers_agency_airport_then_charter():
    els = [
        {"type": "way", "center": {"lat": 36.30, "lon": 32.30}, "tags": {"iata": "GZP", "name": "Gazipaşa"}},
        {"type": "relation", "center": {"lat": 36.90, "lon": 30.80}, "tags": {"iata": "AYT", "name": "Antalya"}},
        {"type": "node", "lat": 36.75, "lon": 31.40, "tags": {"iata": "XXX", "name": "Airfield"}},
        {"type": "node", "lat": 36.75, "lon": 31.40, "tags": {"name": "no iata"}},
    ]
    aps = airports_from(36.77, 31.39, els)
    assert [a.iata for a in aps][0] == "XXX"
    assert [a.iata for a in airport_candidates(aps, None)] == ["AYT", "GZP"]
    assert [a.iata for a in airport_candidates(aps, "GZP")] == ["GZP"]
    assert [a.iata for a in airport_candidates(aps, "ZZZ")] == ["AYT", "GZP"]


def test_estimate_route():
    r = estimate_route(40)
    assert r.source == "estimate" and r.km == 54.0 and r.minutes == 59


# --- sentence search ----------------------------------------------------------------------

def test_system_prompt_mentions_hotel_fields():
    assert "beach_max_m" in SYSTEM and "hotel_tags" in SYSTEM and "2+1" in SYSTEM


def _parse(q):
    raw = parse_rules(q, today=TODAY, countries=COUNTRIES, departure_cities=DEPS)
    return to_filters(raw, today=TODAY, countries=COUNTRIES, departure_cities=DEPS)


def test_example_sentence():
    f, chips, basis, not_understood, _ = _parse("Grecja w lipcu do 8 tys., 2+1, all inclusive, blisko plaży")
    assert f["kraj"] == ["Grecja"]
    assert f["od"] == "2027-07-01" and f["do"] == "2027-07-31"
    assert f["cena_do"] == 8000 and basis == "per_person"
    assert f["dorosli"] == 2 and f["dzieci"] == 1
    assert f["wyzywienie"] == ["all_inclusive"]
    assert f["plaza_do"] == 500
    assert "blisko plaży" not in not_understood
    assert any(c.label == "2+1" for c in chips)


def test_kids_and_transfer_sentence():
    f, *_ = _parse("Turcja z aquaparkiem i brodzikiem, mini club, krótki transfer, przy plaży, razem 15 tys")
    assert f["hotel"] == ["aquapark", "brodzik", "miniclub"]
    assert f["transfer_do"] == 60
    assert f["plaza_do"] == 200
    assert f["cena_calosc_do"] == 15000


def test_nothing_recognized():
    f, chips, *_ = _parse("coś fajnego")
    assert f == {} and chips == []


@pytest.mark.parametrize(
    "q", ["Grecja plaża do 500 m", "Grecja transfer do 120 min", "Grecja, do plaży max 300 metrów"]
)
def test_distances_are_not_budgets(q):
    f, *_ = _parse(q)
    assert "cena_do" not in f and "cena_calosc_do" not in f


def test_budget_still_read_next_to_distance():
    f, *_ = _parse("Turcja do 4000 zł, plaża do 300 m, transfer do 1 h")
    assert f["cena_do"] == 4000 and f["plaza_do"] == 300 and f["transfer_do"] == 60


@pytest.mark.parametrize("q", ["Grecja do 4000 minimum 4 gwiazdki", "Grecja do 4000 min. 4*"])
def test_minimum_stars_keep_budget(q):
    f, *_ = _parse(q)
    assert f["cena_do"] == 4000 and f["gwiazdki"] == 4


def test_distance_with_adjective_before_beach():
    f, *_ = _parse("Grecja do 500 m od piaszczystej plaży")
    assert "cena_do" not in f and f["plaza_do"] == 500

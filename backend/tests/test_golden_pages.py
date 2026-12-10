"""Golden-page tests: real search pages saved in Aug 2026 run through parser + normalizer.

The pages live in ``backend/analysis_results/<provider>/page.html``. Expected values below were
checked by hand against the text a visitor sees on each page (price, dates, nights, departure
airport, board) and against the offer links that the page itself renders. If a provider changes
its markup, refresh the saved page and re-verify the expectations by hand; never copy them from
the normalizer's output.

These tests need no network and no database.
"""

from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any, Callable

import pytest

from app.models.enums import MealType, Provider
from app.providers.itaka.normalizer import ItakaNormalizer
from app.providers.itaka.provider import parse_itaka_html
from app.providers.rainbow.normalizer import RainbowNormalizer
from app.providers.rainbow.provider import parse_rainbow_html
from app.providers.schemas import NormalizedOffer
from app.providers.tui.normalizer import TuiNormalizer
from app.providers.tui.provider import parse_tui_html
from app.providers.wakacje_pl.normalizer import WakacjePlNormalizer
from app.providers.wakacje_pl.provider import parse_wakacje_html

PAGES_DIR = Path(__file__).resolve().parent.parent / "analysis_results"


@dataclass(frozen=True)
class Source:
    page: str
    parse: Callable[[str], list[dict[str, Any]]]
    normalizer: Any
    expected_count: int


SOURCES: dict[Provider, Source] = {
    Provider.ITAKA: Source("itaka/page.html", parse_itaka_html, ItakaNormalizer(), 15),
    Provider.TUI: Source("tui_correct/page.html", parse_tui_html, TuiNormalizer(), 20),
    Provider.RAINBOW: Source("rainbow/page.html", parse_rainbow_html, RainbowNormalizer(), 10),
    Provider.WAKACJE_PL: Source("wakacje.pl/page.html", parse_wakacje_html, WakacjePlNormalizer(), 10),
}


@cache
def _html(provider: Provider) -> str:
    return (PAGES_DIR / SOURCES[provider].page).read_text(encoding="utf-8")


@cache
def _raw(provider: Provider) -> tuple[dict[str, Any], ...]:
    return tuple(SOURCES[provider].parse(_html(provider)))


@cache
def _normalized(provider: Provider) -> tuple[NormalizedOffer | None, ...]:
    normalizer = SOURCES[provider].normalizer
    return tuple(normalizer.normalize(dict(raw)) for raw in _raw(provider))


def _page_links(provider: Provider) -> set[str]:
    """Absolute offer links exactly as the saved page renders them in <a href>."""
    domain = {
        Provider.ITAKA: "https://www.itaka.pl",
        Provider.TUI: "https://www.tui.pl",
        Provider.RAINBOW: "https://r.pl",
        Provider.WAKACJE_PL: "https://www.wakacje.pl",
    }[provider]
    links = set()
    for href in re.findall(r'href="([^"]+)"', _html(provider)):
        href = html_lib.unescape(href)
        links.add(href if href.startswith("http") else domain + href)
    return links


@dataclass(frozen=True)
class Expected:
    provider: Provider
    hotel_name: str
    price_per_person: Decimal
    price_total: Decimal
    adults: int
    departure_date: date
    return_date: date
    duration_nights: int
    departure_city: str
    meal_type: MealType
    country: str
    region: str | None
    url_contains: str
    # Bugs this case exposes until they are fixed (xfail marker), empty when it must pass.
    known_bugs: tuple[str, ...] = field(default=())


# Hand-verified against the visible page text, e.g. Rainbow "Irini Studios Lesvos 23.08.2026
# (9 dni / 7 noclegów) Katowice (+1) Bez wyżywienia 1 526 zł/os." for 2 adults.
EXPECTED: list[Expected] = [
    # ---------------- ITAKA: "Turcja, Belek ... 7.05 - 12.05.2027 (6 dni) Poznań
    # All inclusive ultra 24h ... 3 309 zł /os."
    Expected(
        Provider.ITAKA, "Crystal Paraiso Aqua Collection",
        Decimal("3309.00"), Decimal("6618.00"), 2,
        date(2027, 5, 7), date(2027, 5, 12), 5, "Poznań", MealType.ALL_INCLUSIVE,
        "Turcja", "Belek", "/wczasy/turcja/belek/crystal-paraiso-aqua-collection,AYTCRYP/?id=",
        known_bugs=("meal 'All inclusive ultra 24h' -> self_catering", "duration = days, not nights",
                    "URL without region"),
    ),
    # "Wyspy Kanaryjskie, Fuerteventura ... 26.11 - 3.12.2026 (8 dni) Warszawa 2 posiłki 3 889 zł /os."
    Expected(
        Provider.ITAKA, "Hotel R2 Rio Calma",
        Decimal("3889.00"), Decimal("7778.00"), 2,
        date(2026, 11, 26), date(2026, 12, 3), 7, "Warszawa-Okęcie", MealType.HALF_BOARD,
        "Wyspy Kanaryjskie", "Fuerteventura",
        "/wczasy/wyspy-kanaryjskie/fuerteventura/hotel-r2-rio-calma,FUERIOC/?id=",
        known_bugs=("meal '2 posiłki' -> self_catering", "duration = days",
                    "URL has space in country"),
    ),
    # "Albania, Wlora ... 6.08 - 13.08.2026 (8 dni) Wrocław 13:20 All inclusive ... 2 999 zł /os."
    Expected(
        Provider.ITAKA, "Oricon Coast Resort",
        Decimal("2999.00"), Decimal("5998.00"), 2,
        date(2026, 8, 6), date(2026, 8, 13), 7, "Wrocław", MealType.ALL_INCLUSIVE,
        "Albania", "Wlora", "/wczasy/albania/wlora/oricon-coast-resort,VLOORIC/?id=",
        known_bugs=("duration = days", "URL without region"),
    ),
    # ---------------- TUI: "Hotel Rose Village Bułgaria Riwiera Bułgarska Słoneczny Brzeg
    # 08.09.2026 - 15.09.2026 (7 noclegów) Wrocław (02:05) Bez wyżywienia 941 zł osoba"
    Expected(
        Provider.TUI, "Hotel Rose Village",
        Decimal("941"), Decimal("1882"), 2,
        date(2026, 9, 8), date(2026, 9, 15), 7, "Wrocław", MealType.SELF_CATERING,
        "Bułgaria", "Riwiera Bułgarska",
        "/wypoczynek/bulgaria/riwiera-bulgarska/hotel-rose-village-boj11227/OfferCodeWS/",
    ),
    # "Smolian ... 01.09.2026 - 08.09.2026 (7 noclegów) Gdańsk Śniadanie 1 011 zł osoba"
    Expected(
        Provider.TUI, "Smolian",
        Decimal("1011"), Decimal("2022"), 2,
        date(2026, 9, 1), date(2026, 9, 8), 7, "Gdańsk", MealType.BED_AND_BREAKFAST,
        "Bułgaria", "Riwiera Bułgarska", "/wypoczynek/bulgaria/riwiera-bulgarska/smolian-boj11140/",
        known_bugs=("meal 'Śniadanie' -> self_catering",),
    ),
    # "Luna Holiday Complex Malta ... 10.12.2026 - 16.12.2026 (6 noclegów) Warszawa-Modlin"
    Expected(
        Provider.TUI, "Luna Holiday Complex",
        Decimal("992"), Decimal("1984"), 2,
        date(2026, 12, 10), date(2026, 12, 16), 6, "Warszawa-Modlin", MealType.SELF_CATERING,
        "Malta", "Mellieha Bay", "/wypoczynek/malta/luna-holiday-complex-mla17012/OfferCodeWS/",
    ),
    # ---------------- Rainbow: prices are per person ("zł/os.", czyCenaZaWszystkich=0)
    Expected(
        Provider.RAINBOW, "Irini Studios Lesvos",
        Decimal("1526"), Decimal("3052"), 2,
        date(2026, 8, 23), date(2026, 8, 31), 7, "Katowice", MealType.SELF_CATERING,
        "Grecja", "Lesbos", "/lesbos-wczasy/irini-studios-lesvos?unikalnyKluczOferty=",
        known_bugs=("price halved", "date/airport/meal fabricated"),
    ),
    # "Studia Katerina 15.05.2027 (8 dni / 7 noclegów) Katowice (+1) Bez wyżywienia (+1) 1 543 zł/os."
    Expected(
        Provider.RAINBOW, "Studia Katerina",
        Decimal("1543"), Decimal("3086"), 2,
        date(2027, 5, 15), date(2027, 5, 22), 7, "Katowice", MealType.SELF_CATERING,
        "Grecja", "Kokkino Nero", "/grecja-kokkino-nero-wczasy/studia-katerina?unikalnyKluczOferty=",
        known_bugs=("price halved", "date/airport/meal fabricated"),
    ),
    # "Sunrise All Suites Resort ... 15.06.2027 (4 dni / 3 noclegi) Katowice (+2) All inclusive 1 561 zł/os."
    Expected(
        Provider.RAINBOW, "Sunrise All Suites Resort",
        Decimal("1561"), Decimal("3122"), 2,
        date(2027, 6, 15), date(2027, 6, 18), 3, "Katowice", MealType.ALL_INCLUSIVE,
        "Bułgaria", "Złote Piaski",
        "/bulgaria-zlote-piaski-wczasy/sunrise-all-suites-resort?unikalnyKluczOferty=",
        known_bugs=("price halved", "date/airport/meal fabricated"),
    ),
    # ---------------- Wakacje.pl: prices are for all travellers ("za wszystkich", 2 adults)
    # "Club Side Coast 20.10.2027 - 27.10.2027 ( 8 dni / 7 nocy ) ... All Inclusive ... 4 139 zł za wszystkich"
    Expected(
        Provider.WAKACJE_PL, "Club Side Coast",
        Decimal("2069.50"), Decimal("4139"), 2,
        date(2027, 10, 20), date(2027, 10, 27), 7, "Bydgoszcz", MealType.ALL_INCLUSIVE,
        "Turcja", "Riwiera Turecka", "/oferty/turcja/riwiera-turecka/side/club-side-coast-15957.html?od-2027-10-20",
        known_bugs=("total treated as per person (x2)", "airport/stars fabricated"),
    ),
    # "Samira Club 09.05.2027 - 16.05.2027 ( 8 dni / 7 nocy ) Katowice ... Ultra All Inclusive 3 997 zł za wszystkich"
    Expected(
        Provider.WAKACJE_PL, "Samira Club",
        Decimal("1998.50"), Decimal("3997"), 2,
        date(2027, 5, 9), date(2027, 5, 16), 7, "Katowice", MealType.ALL_INCLUSIVE,
        "Tunezja", "Hammamet", "/oferty/tunezja/hammamet/hammamet/samira-club-1054662.html?od-2027-05-09",
        known_bugs=("total treated as per person (x2)",),
    ),
    # "Prestige Alanya 26.10.2026 - 03.11.2026 ( 9 dni / 7 nocy ) Katowice ... 3 785 zł za wszystkich"
    Expected(
        Provider.WAKACJE_PL, "Prestige Alanya",
        Decimal("1892.50"), Decimal("3785"), 2,
        date(2026, 10, 26), date(2026, 11, 3), 7, "Katowice", MealType.ALL_INCLUSIVE,
        "Turcja", "Riwiera Turecka", "/oferty/turcja/riwiera-turecka/mahmutlar/prestige-alanya-956826.html?od-2026-10-26",
        known_bugs=("total treated as per person (x2)", "return date guessed from duration"),
    ),
]


def _case_id(e: Expected) -> str:
    return f"{e.provider.value}:{e.hotel_name}"


def _with_known_bugs(cases: list[Expected]) -> list[Any]:
    params = []
    for e in cases:
        marks = (
            [pytest.mark.xfail(strict=True, reason="known bug: " + "; ".join(e.known_bugs))]
            if e.known_bugs
            else []
        )
        params.append(pytest.param(e, id=_case_id(e), marks=marks))
    return params


def _find(provider: Provider, hotel_name: str) -> NormalizedOffer:
    matches = [o for o in _normalized(provider) if o is not None and o.hotel_name == hotel_name]
    assert matches, f"{provider.value}: offer {hotel_name!r} missing from normalized output"
    return matches[0]


@pytest.mark.parametrize("provider", list(SOURCES), ids=lambda p: p.value)
def test_page_parses_expected_number_of_offers(provider: Provider) -> None:
    assert len(_raw(provider)) == SOURCES[provider].expected_count


@pytest.mark.parametrize("expected", _with_known_bugs(EXPECTED))
def test_offer_matches_page(expected: Expected) -> None:
    offer = _find(expected.provider, expected.hotel_name)
    actual = {
        "price_per_person": offer.price_per_person,
        "price_total": offer.price_total,
        "adults": offer.adults,
        "departure_date": offer.departure_date,
        "return_date": offer.return_date,
        "duration_nights": offer.duration_nights,
        "departure_city": offer.departure_city,
        "meal_type": offer.meal_type,
        "country": offer.country,
        "region": offer.region,
    }
    wanted = {k: getattr(expected, k) for k in actual}
    assert actual == wanted
    assert offer.offer_url is not None
    assert expected.url_contains in offer.offer_url


@pytest.mark.parametrize(
    "provider",
    [
        pytest.param(Provider.ITAKA, marks=pytest.mark.xfail(strict=True, reason="known bug: URL built by hand")),
        Provider.TUI,
        Provider.RAINBOW,
        Provider.WAKACJE_PL,
    ],
    ids=lambda p: p.value,
)
def test_offer_links_are_the_links_the_page_renders(provider: Provider) -> None:
    """Every deep link must be a link the provider itself shows for that offer."""
    links = _page_links(provider)
    offers = [o for o in _normalized(provider) if o is not None]
    # ITAKA renders only the first offers server-side; the rest are hydrated client-side.
    checked = [o for o in offers if provider != Provider.ITAKA or o.offer_url and "," in o.offer_url]
    rendered = [o for o in checked if any(o.offer_url == link for link in links)]
    if provider == Provider.ITAKA:
        assert len(rendered) >= 6
    else:
        assert len(rendered) == len(offers), [o.offer_url for o in checked if o not in rendered]


@pytest.mark.parametrize(
    "provider",
    [
        Provider.ITAKA,
        Provider.TUI,
        pytest.param(Provider.RAINBOW, marks=pytest.mark.xfail(strict=True, reason="known bug: fabricated date/airport")),
        pytest.param(Provider.WAKACJE_PL, marks=pytest.mark.xfail(strict=True, reason="known bug: id = hotel id")),
    ],
    ids=lambda p: p.value,
)
def test_external_ids_identify_one_departure(provider: Provider) -> None:
    """Two different departures (date/airport/nights/board) must never share an external_id."""
    offers = [o for o in _normalized(provider) if o is not None]
    assert len(offers) == len(_raw(provider))
    ids = [o.external_id for o in offers]
    assert len(set(ids)) == len(ids)
    if provider == Provider.ITAKA:
        return  # ITAKA's own offer id already encodes the departure (opaque token)
    for o in offers:
        d = o.departure_date
        assert d.isoformat() in o.external_id or d.strftime("%Y%m%d") in o.external_id, o.external_id


@pytest.mark.parametrize(
    "provider",
    [
        pytest.param(Provider.ITAKA, marks=pytest.mark.xfail(strict=True, reason="known bug: rating x10")),
        Provider.TUI,
        pytest.param(Provider.RAINBOW, marks=pytest.mark.xfail(strict=True, reason="known bug: defaults")),
        pytest.param(Provider.WAKACJE_PL, marks=pytest.mark.xfail(strict=True, reason="known bug: defaults")),
    ],
    ids=lambda p: p.value,
)
def test_no_fabricated_values(provider: Provider) -> None:
    """Departure airport and date must come from that offer's own data, not from a default."""
    import json

    for raw, offer in zip(_raw(provider), _normalized(provider), strict=True):
        assert offer is not None
        raw_text = html_lib.unescape(json.dumps(raw, ensure_ascii=False))
        assert offer.departure_city in raw_text, offer.departure_city
        d = offer.departure_date
        assert any(
            fmt in raw_text for fmt in (d.isoformat(), d.strftime("%d.%m.%Y"), d.strftime("%Y%m%d"))
        ), d
        if offer.hotel_stars is not None:
            assert 0 < offer.hotel_stars <= 5
        if offer.hotel_rating is not None:
            assert 0 <= offer.hotel_rating <= 10, offer.hotel_rating

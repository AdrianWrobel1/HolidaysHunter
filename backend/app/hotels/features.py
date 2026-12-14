"""Hotel facilities the agencies show, mapped to a small set of filterable tags.

Only what a provider states is used: ITAKA's facility ids and "assets" (short hotel
highlights), TUI's offer attributes, Rainbow's characteristics and photo captions.
A tag missing from an offer means "the agency doesn't say", not "the hotel has none".
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import Any

# tag -> Polish label (order = order in the UI)
FEATURE_LABELS: dict[str, str] = {
    "aquapark": "Aquapark",
    "zjezdzalnie": "Zjeżdżalnie",
    "brodzik": "Brodzik / basen dla dzieci",
    "animacje_dzieci": "Animacje dla dzieci",
    "miniclub": "Mini club",
    "plac_zabaw": "Plac zabaw",
    "przy_plazy": "Przy plaży (wg biura)",
    "piaszczysta_plaza": "Piaszczysta plaża",
    "dla_rodzin": "Dla rodzin",
    "dla_doroslych": "Tylko dla dorosłych",
}
FEATURES = list(FEATURE_LABELS)
KIDS_FEATURES = ["aquapark", "zjezdzalnie", "brodzik", "animacje_dzieci", "miniclub", "plac_zabaw"]

ITAKA_FACILITIES = {
    "animations-for-kids": ["animacje_dzieci"],
    "water-slides": ["zjezdzalnie"],
    "by-the-beach": ["przy_plazy"],
    "sandy-beach": ["piaszczysta_plaza"],
    "for-adults": ["dla_doroslych"],
}
ITAKA_CATEGORIES = {
    "itaka-family": ["dla_rodzin"],
    "relax-with-family": ["dla_rodzin"],
    "itaka-adults": ["dla_doroslych"],
}
TUI_ATTRIBUTES = {  # suffix of offerAttributes[].code, e.g. "GT03#TUZ-AQUA"
    "TUZ-AQUA": ["aquapark", "zjezdzalnie"],
    "TUZ-FAM": ["dla_rodzin"],
    "TUZ-ADULT": ["dla_doroslych"],
}
RAINBOW_ATTRIBUTES = {
    "rodzinny": ["dla_rodzin"],
    "aquapark": ["aquapark", "zjezdzalnie"],
    "dla-doroslych": ["dla_doroslych"],
    "adults-only": ["dla_doroslych"],
}


def fold(text: str) -> str:
    text = text.lower().replace("ł", "l")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


# Patterns on folded text (no Polish diacritics, lowercase).
_TEXT_RULES: list[tuple[str, list[str]]] = [
    (r"aqua ?park|park wodny|water ?park|splash ?park", ["aquapark", "zjezdzalnie"]),
    (r"zjezdzal", ["zjezdzalnie"]),
    (r"brodzik|basen\w* (dla|dzieciec)\w* dzieci|basen\w* dzieciec|basen\w*,? w tym (dla )?dzieci"
     r"|dla doroslych i dzieci\b.*basen|basen\w*[^,.]* dla dzieci|wydzielon\w* czesci\w* dla dzieci",
     ["brodzik"]),
    (r"animac\w*[^,.;]*dzieci|dzieci[^,.;]*animac|rozrywk\w*[^,.;]*dla dzieci", ["animacje_dzieci"]),
    (r"mini ?(club|klub)|miniclub|klub dla dzieci|kids ?club|klubik", ["miniclub"]),
    (r"plac\w* zabaw|dmuchan\w* zam", ["plac_zabaw"]),
    (r"(tuz|bezposrednio|polozon\w*) przy\b[^,.;]*plaz|^przy\b[^,.;]*plaz|hotelow\w* plaz|prywatn\w* plaz"
     r"|pierwsz\w* lini\w*", ["przy_plazy"]),
    (r"piaszczyst\w*[^,.;]*plaz|plaz\w* piaszczyst", ["piaszczysta_plaza"]),
    (r"tylko dla dorosl|adults only|\b(16|18)\+", ["dla_doroslych"]),
]
_COMPILED = [(re.compile(p), tags) for p, tags in _TEXT_RULES]


def tags_from_text(texts: Iterable[Any]) -> set[str]:
    out: set[str] = set()
    for t in texts:
        if not isinstance(t, str) or not t.strip():
            continue
        f = fold(t.strip())
        for rx, tags in _COMPILED:
            if rx.search(f):
                out.update(tags)
    return out


def ordered(tags: Iterable[str]) -> list[str]:
    s = set(tags)
    return [t for t in FEATURES if t in s]


def _ids(items: Any) -> list[str]:
    return [str(i.get("id")) for i in items or [] if isinstance(i, dict) and i.get("id")]


def itaka_features(content: dict[str, Any]) -> list[str]:
    tags: set[str] = set()
    for fid in _ids(content.get("facilities")):
        tags.update(ITAKA_FACILITIES.get(fid, []))
    for cid in _ids(content.get("categories")):
        tags.update(ITAKA_CATEGORIES.get(cid, []))
    assets = list(content.get("assets") or [])
    new = content.get("newContent")
    if isinstance(new, dict):
        assets += list(new.get("assets") or [])
    tags |= tags_from_text(assets)
    return ordered(tags)


def tui_features(offer: dict[str, Any]) -> list[str]:
    tags: set[str] = set()
    for attr in offer.get("offerAttributes") or []:
        if not isinstance(attr, dict):
            continue
        code = str(attr.get("code") or "").split("#")[-1].upper()
        tags.update(TUI_ATTRIBUTES.get(code, []))
        tags |= tags_from_text([attr.get("label")])
    for feat in offer.get("features") or []:
        if isinstance(feat, dict):
            tags |= tags_from_text([feat.get("label"), feat.get("name"), feat.get("description")])
        elif isinstance(feat, str):
            tags |= tags_from_text([feat])
    return ordered(tags)


def rainbow_features(offer: dict[str, Any]) -> list[str]:
    tags: set[str] = set()
    for a in offer.get("AtrybutyCharakterystyka") or []:
        if isinstance(a, str):
            tags.update(RAINBOW_ATTRIBUTES.get(a.lower(), []))
    captions = [
        p.get("Alt") or p.get("Opis")
        for p in offer.get("ZdjeciaZOpisami") or []
        if isinstance(p, dict)
    ]
    tags |= tags_from_text(captions)
    return ordered(tags)


def _text_and_family(texts: Iterable[Any]) -> set[str]:
    """Text rules plus the plain "for families" labels some agencies use."""
    texts = [t for t in texts if isinstance(t, str)]
    tags = tags_from_text(texts)
    if any(re.search(r"\bdla rodzin|\brodzinn\w* hotel|\bfamily\b", fold(t)) for t in texts):
        tags.add("dla_rodzin")
    return tags


def exim_features(hotel: dict[str, Any]) -> list[str]:
    """Exim's hotel tags ("Zjeżdżalnie wodne", "Przy plaży", "Piaszczysta plaża")."""
    return ordered(_text_and_family(hotel.get("tags") or []))


def grecos_features(offer: dict[str, Any]) -> list[str]:
    """Grecos card tags ("PLAŻOWY HIT") and its three highlights ("Przy plaży")."""
    texts = [t.get("Name") for t in offer.get("Hotel_Tags") or [] if isinstance(t, dict)]
    texts += [offer.get(f"Hotel_Teaser_Highlights_{i}") for i in (1, 2, 3)]
    return ordered(_text_and_family(texts))


def anex_features(offer: dict[str, Any]) -> list[str]:
    """Anex hotel attributes ("Aquapark", "Dla rodzin", "Basen dla dzieci")."""
    texts = [
        a.get("name")
        for a in offer.get("hotelAttr") or []
        if isinstance(a, dict) and str(a.get("value") or "1") not in ("0", "")
    ]
    return ordered(_text_and_family(texts))

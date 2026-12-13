"""One-click hotel check: where to read reviews, see tourists' photos and the beach.

Only search links (no scraping): TripAdvisor and Google reviews, HolidayCheck (lots of
holidaymakers' photos), YouTube walk-through videos, Google Maps satellite view of the
area to see the beach, plus the user's own notes and rating.
"""

from __future__ import annotations

from urllib.parse import quote_plus, urlencode

from app.services.personal_service import hotel_norm
from app.trips.store import HotelNote, HotelNotes


def _q(*parts: str | None) -> str:
    return " ".join(p.strip() for p in parts if p and p.strip())


def hotel_links(name: str, country: str, region: str | None = None, city: str | None = None) -> list[dict]:
    place = city or region or country
    q = _q(name, place)
    return [
        {
            "key": "reviews_tripadvisor",
            "group": "opinie",
            "label": "Opinie na TripAdvisor",
            "url": "https://www.tripadvisor.com/Search?" + urlencode({"q": q}),
        },
        {
            "key": "reviews_google",
            "group": "opinie",
            "label": "Opinie w Google",
            "url": "https://www.google.com/search?" + urlencode({"q": f"{q} opinie"}),
        },
        {
            "key": "photos_holidaycheck",
            "group": "zdjecia",
            "label": "Zdjęcia turystów (HolidayCheck)",
            "url": "https://www.holidaycheck.de/search-result/?" + urlencode({"q": name}),
        },
        {
            "key": "photos_google",
            "group": "zdjecia",
            "label": "Zdjęcia w Google Grafika",
            "url": "https://www.google.com/search?" + urlencode({"q": f"{q} hotel", "tbm": "isch"}),
        },
        {
            "key": "video_youtube",
            "group": "zdjecia",
            "label": "Filmy z pobytu (YouTube)",
            "url": "https://www.youtube.com/results?" + urlencode({"search_query": f"{q} hotel"}),
        },
        {
            "key": "map_beach",
            "group": "plaza",
            "label": "Mapa: hotel i plaża (satelita)",
            "url": f"https://www.google.com/maps/search/{quote_plus(q)}/data=!3m1!1e3",
        },
        {
            "key": "map_beach_photos",
            "group": "plaza",
            "label": "Zdjęcia plaży",
            "url": "https://www.google.com/search?" + urlencode({"q": f"{q} plaża beach", "tbm": "isch"}),
        },
    ]


CHECK_KEYS = ("opinie", "zdjecia", "plaza")


def find_note(notes: HotelNotes, name: str, country: str) -> HotelNote | None:
    key = (hotel_norm(name), country)
    return next((n for n in notes.hotels if (hotel_norm(n.name), n.country) == key), None)


def upsert_note(notes: HotelNotes, note: HotelNote) -> HotelNotes:
    key = (hotel_norm(note.name), note.country)
    others = [n for n in notes.hotels if (hotel_norm(n.name), n.country) != key]
    empty = note.rating is None and not note.note.strip() and not note.tags and not any(note.checked.values())
    return HotelNotes(hotels=others if empty else [*others, note])

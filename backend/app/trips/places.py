"""IATA city codes for package destinations and Polish departure airports.

Aviasales (flight_fares) stores *city* codes. Where the city and airport codes differ
(Tenerife TCI/TFS, Izmir IZM/ADB) both are listed so a lookup matches either.
"""

from __future__ import annotations

import re

from app.core.airports import canonical_airport
from app.enrichment.locations import fold

# canonical departure airport (app.core.airports) -> IATA city code
DEPARTURE_IATA: dict[str, str] = {
    "Warszawa": "WAW",
    "Warszawa-Modlin": "WAW",
    "Katowice": "KTW",
    "Kraków": "KRK",
    "Gdańsk": "GDN",
    "Wrocław": "WRO",
    "Poznań": "POZ",
    "Łódź": "LCJ",
    "Rzeszów": "RZE",
    "Lublin": "LUZ",
    "Bydgoszcz": "BZG",
    "Szczecin": "SZZ",
    "Olsztyn-Mazury": "SZY",
    "Zielona Góra": "IEG",
    "Radom": "RDO",
}

# folded region/city fragment -> destination codes, most specific first
DESTINATION_IATA: list[tuple[str, tuple[str, ...]]] = [
    # Egipt
    ("marsa alam", ("RMF",)), ("sharm", ("SSH",)), ("synaj", ("SSH",)), ("taba", ("TCP", "SSH")),
    ("dahab", ("SSH",)), ("hurghada", ("HRG",)), ("el gouna", ("HRG",)), ("makadi", ("HRG",)),
    ("sahl hasheesh", ("HRG",)), ("soma bay", ("HRG",)), ("safaga", ("HRG",)), ("marsa matrouh", ("MUH",)),
    ("el alamein", ("DBB",)),
    # Turcja
    ("alanya", ("AYT", "GZP")), ("side", ("AYT",)), ("belek", ("AYT",)), ("kemer", ("AYT",)), ("lara", ("AYT",)),
    ("antalya", ("AYT",)), ("riwiera turecka", ("AYT",)), ("bodrum", ("BJV",)), ("marmaris", ("DLM",)),
    ("fethiye", ("DLM",)), ("dalaman", ("DLM",)), ("kusadasi", ("IZM", "ADB")), ("didim", ("BJV", "IZM")),
    ("cesme", ("IZM", "ADB")), ("riwiera egejska", ("IZM", "BJV", "DLM")), ("stambul", ("IST",)),
    # Grecja
    ("chania", ("CHQ",)), ("rethymn", ("CHQ", "HER")), ("lasithi", ("HER",)), ("heraklion", ("HER",)),
    ("kreta", ("HER", "CHQ")), ("rodos", ("RHO",)), ("kos", ("KGS",)), ("korfu", ("CFU",)),
    ("zakynthos", ("ZTH",)), ("kefalonia", ("EFL",)), ("santorini", ("JTR",)), ("mykonos", ("JMK",)),
    ("lefkada", ("PVK",)), ("parga", ("PVK",)), ("preveza", ("PVK",)), ("thassos", ("KVA",)),
    ("lesbos", ("MJT",)), ("samos", ("SMI",)), ("skiathos", ("JSI",)), ("karpathos", ("AOK",)),
    ("chalkidiki", ("SKG",)), ("halkidiki", ("SKG",)), ("riwiera olimpijska", ("SKG",)),
    ("peloponez", ("KLX", "ATH")), ("evia", ("ATH",)), ("ateny", ("ATH",)),
    # Hiszpania
    ("teneryfa", ("TCI", "TFS")), ("tenerife", ("TCI", "TFS")), ("gran canaria", ("LPA",)),
    ("lanzarote", ("ACE",)), ("fuerteventura", ("FUE",)), ("la palma", ("SPC",)),
    ("majorka", ("PMI",)), ("mallorca", ("PMI",)), ("minorka", ("MAH",)), ("menorca", ("MAH",)),
    ("ibiza", ("IBZ",)), ("costa brava", ("GRO", "BCN")), ("costa dorada", ("REU", "BCN")),
    ("costa daurada", ("REU", "BCN")), ("barcelona", ("BCN",)), ("costa del sol", ("AGP",)),
    ("malaga", ("AGP",)), ("costa blanca", ("ALC",)), ("costa de almeria", ("LEI",)),
    ("costa calida", ("RMU", "ALC")), ("costa de la luz", ("SVQ", "XRY", "FAO")),
    # Bułgaria, Chorwacja, Czarnogóra, Albania
    ("zlote piaski", ("VAR",)), ("albena", ("VAR",)), ("warna", ("VAR",)), ("sloneczny brzeg", ("BOJ",)),
    ("nesebar", ("BOJ",)), ("sozopol", ("BOJ",)), ("obzor", ("BOJ", "VAR")), ("riwiera bulgarska", ("BOJ", "VAR")),
    ("dubrownik", ("DBV",)), ("makarska", ("SPU",)), ("split", ("SPU",)), ("dalmacja", ("SPU", "ZAD")),
    ("istria", ("PUY",)), ("kvarner", ("RJK",)), ("budva", ("TIV", "TGD")), ("kotor", ("TIV",)),
    ("ulcinj", ("TGD",)), ("czarnogora", ("TGD", "TIV")), ("durres", ("TIA",)), ("saranda", ("TIA", "CFU")),
    ("wlora", ("TIA",)), ("vlora", ("TIA",)), ("albania", ("TIA",)),
    # Cypr, Tunezja, Malta, Maroko, Portugalia, Włochy
    ("pafos", ("PFO",)), ("paphos", ("PFO",)), ("limassol", ("PFO", "LCA")), ("larnaka", ("LCA",)),
    ("larnaca", ("LCA",)), ("ayia napa", ("LCA",)), ("protaras", ("LCA",)), ("cypr polnocny", ("ECN",)),
    ("djerba", ("DJE",)), ("dzerba", ("DJE",)), ("hammamet", ("NBE", "TUN")), ("sousse", ("NBE", "MIR")),
    ("monastir", ("MIR", "NBE")), ("mahdia", ("MIR", "NBE")), ("malta", ("MLA",)),
    ("agadir", ("AGA",)), ("marrakesz", ("RAK",)), ("algarve", ("FAO",)), ("madera", ("FNC",)),
    ("sycylia", ("CTA", "PMO")), ("sardynia", ("CAG", "OLB")), ("kalabria", ("SUF",)),
    ("apulia", ("BRI", "BDS")), ("rimini", ("RMI", "BLQ")),
    # Daleko
    ("dubaj", ("DXB",)), ("abu dhabi", ("AUH",)), ("ras al khaimah", ("RKT", "DXB")),
    ("zanzibar", ("ZNZ",)), ("punta cana", ("PUJ",)), ("puerto plata", ("POP",)),
    ("cancun", ("CUN",)), ("riviera maya", ("CUN",)), ("playa del carmen", ("CUN",)),
    ("malediwy", ("MLE",)), ("atol", ("MLE",)), ("phuket", ("HKT",)), ("aqaba", ("AQJ",)),
    ("salalah", ("SLL",)), ("varadero", ("VRA", "HAV")), ("kuba", ("VRA", "HAV")),
    ("kenia", ("MBA",)), ("sri lanka", ("CMB",)),
]

COUNTRY_IATA: dict[str, tuple[str, ...]] = {
    "egipt": ("HRG", "SSH", "RMF"), "turcja": ("AYT", "DLM", "BJV"), "grecja": ("HER", "RHO", "KGS", "CFU"),
    "hiszpania": ("AGP", "PMI", "ALC", "BCN"), "wyspy kanaryjskie": ("TCI", "TFS", "LPA", "FUE", "ACE"),
    "bulgaria": ("BOJ", "VAR"), "chorwacja": ("SPU", "DBV", "ZAD"), "cypr": ("LCA", "PFO"),
    "tunezja": ("DJE", "NBE", "MIR"), "albania": ("TIA",), "czarnogora": ("TGD", "TIV"),
    "wlochy": ("CTA", "PMO", "BRI"), "portugalia": ("FAO", "FNC"), "madera": ("FNC",), "malta": ("MLA",),
    "maroko": ("AGA", "RAK"), "zjednoczone emiraty arabskie": ("DXB", "AUH"), "dominikana": ("PUJ",),
    "meksyk": ("CUN",), "tanzania": ("ZNZ",), "malediwy": ("MLE",), "tajlandia": ("HKT", "BKK"),
    "jordania": ("AQJ",), "oman": ("SLL", "MCT"), "kuba": ("VRA", "HAV"), "kenia": ("MBA",),
    "sri lanka": ("CMB",),
}

# IATA city code -> Polish country name (as package providers spell it), for flight-only ideas.
IATA_COUNTRY: dict[str, str] = {}
for _country, _codes in COUNTRY_IATA.items():
    for _c in _codes:
        IATA_COUNTRY.setdefault(_c, _country)


def departure_iata(departure_city: str | None) -> str | None:
    return DEPARTURE_IATA.get(canonical_airport(departure_city))


def destination_iata(country: str | None, region: str | None, city: str | None) -> list[str]:
    """Destination codes for a package (most likely first); [] when unknown."""
    for text in (fold(city), fold(region)):
        if not text:
            continue
        for key, codes in DESTINATION_IATA:
            # word-start match: "kos" must not hit "kostrzyn", "side" not "seaside"
            if re.search(rf"\b{re.escape(key)}", text):
                return list(codes)
    return list(COUNTRY_IATA.get(fold(country), ()))

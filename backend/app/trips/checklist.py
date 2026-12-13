"""Countdown and "before you go" checklist for a bought trip.

The list is built from the trip (country, dates, children, transport) and the travel
documents saved in the app. Each item has a due date counted back from departure, so the
app (and a Telegram reminder) can say what to do this week. Ticks are stored on the
purchase (app.trips.store.Purchase.checklist_done).

Entry rules change: every document item links the MSZ page for the country, and
COUNTRY_RULES says when it was last checked against MSZ / agency pages (Dec 2026).
"""

from __future__ import annotations

import html
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.trips.risk import MSZ_URL, ODYSEUSZ_URL
from app.trips.store import Purchase, TravelDocuments, load_purchases, load_travel_documents, save_purchases

logger = logging.getLogger(__name__)

RULES_CHECKED = "grudzień 2026"

# EU/EEA + Switzerland: Polish ID card is enough, EKUZ works.
EKUZ_COUNTRIES = {
    "austria", "belgia", "bułgaria", "chorwacja", "cypr", "czechy", "dania", "estonia",
    "finlandia", "francja", "grecja", "hiszpania", "holandia", "irlandia", "litwa",
    "luksemburg", "łotwa", "malta", "niemcy", "portugalia", "rumunia", "słowacja",
    "słowenia", "szwecja", "węgry", "włochy", "islandia", "norwegia", "liechtenstein",
    "szwajcaria", "wielka brytania",
}


@dataclass(frozen=True)
class CountryRule:
    id_card_ok: bool
    # passport validity in months counted from `validity_from` ("return" or "entry")
    passport_months: int = 0
    validity_from: str = "return"
    passport_days: int = 0  # Turkey counts days
    visa: str | None = None
    note: str | None = None


# Polish citizens on a tourist trip. Sources: MSZ (gov.pl/web/dyplomacja), agency entry
# guides (r.pl/wytyczne, itaka.pl), checked Dec 2026. Unknown country -> passport 6 months.
COUNTRY_RULES: dict[str, CountryRule] = {
    "turcja": CountryRule(
        id_card_ok=True, passport_days=150, validity_from="entry",
        note="Na dowodzie też można, ale placówka zaleca dokument ważny min. 150 dni od wjazdu.",
    ),
    "egipt": CountryRule(
        id_card_ok=False, passport_months=6, visa="Wiza: na lotnisku (ok. 25 USD) albo e-wiza przed wylotem; "
        "wybrzeże Synaju (Szarm el-Szejk) bez wizy do 15 dni, tylko pieczątka.",
    ),
    "tunezja": CountryRule(id_card_ok=False, passport_months=3, note="Od 1.01.2025 tylko paszport."),
    "maroko": CountryRule(id_card_ok=False, passport_months=0, note="Paszport ważny przez cały pobyt."),
    "albania": CountryRule(id_card_ok=True, passport_months=3),
    "czarnogóra": CountryRule(id_card_ok=True, passport_months=3, note="Na dowodzie do 30 dni pobytu."),
    "gruzja": CountryRule(
        id_card_ok=True, note="Dowód tylko przy locie bezpośrednim z UE. Obowiązkowe ubezpieczenie (od 2026)."
    ),
    "wielka brytania": CountryRule(
        id_card_ok=False, visa="Elektroniczne zezwolenie ETA (wniosek online przed wylotem)."
    ),
    "zjednoczone emiraty arabskie": CountryRule(id_card_ok=False, passport_months=6, visa="Wiza bezpłatna przy wjeździe."),
    "jordania": CountryRule(id_card_ok=False, passport_months=6, visa="Wiza (opłata) albo Jordan Pass kupiony online."),
    "oman": CountryRule(id_card_ok=False, passport_months=6, visa="Krótki pobyt bez wizy, sprawdź aktualne zasady."),
    "katar": CountryRule(id_card_ok=False, passport_months=6),
    "tajlandia": CountryRule(
        id_card_ok=False, passport_months=6, visa="Bez wizy, ale obowiązkowa elektroniczna karta przyjazdu TDAC (online, do 3 dni przed)."
    ),
    "sri lanka": CountryRule(id_card_ok=False, passport_months=6, visa="Elektroniczne zezwolenie ETA online."),
    "tanzania": CountryRule(id_card_ok=False, passport_months=6, visa="E-wiza (Zanzibar też), wniosek online."),
    "kenia": CountryRule(id_card_ok=False, passport_months=6, visa="Elektroniczne zezwolenie eTA online."),
    "dominikana": CountryRule(id_card_ok=False, passport_months=0, visa="Formularz e-Ticket online (wjazd i wyjazd)."),
    "meksyk": CountryRule(id_card_ok=False, passport_months=6, visa="Bez wizy; formularz wjazdowy (FMM)."),
    "kuba": CountryRule(id_card_ok=False, passport_months=6, visa="Karta turysty (wiza) i formularz D'Viajeros online."),
    "republika zielonego przylądka": CountryRule(
        id_card_ok=False, passport_months=6, visa="Rejestracja EASE online i opłata lotniskowa przed wylotem."
    ),
    "malediwy": CountryRule(id_card_ok=False, passport_months=6, visa="Formularz IMUGA online przed przylotem."),
    "mauritius": CountryRule(id_card_ok=False, passport_months=6),
    "seszele": CountryRule(id_card_ok=False, passport_months=6, visa="Elektroniczne zezwolenie (Travel Authorisation) online."),
    "wietnam": CountryRule(id_card_ok=False, passport_months=6, visa="E-wiza, sprawdź okres bez wizy."),
    "indonezja": CountryRule(id_card_ok=False, passport_months=6, visa="Wiza po przylocie / e-VOA i opłata turystyczna na Bali."),
}
DEFAULT_FAR = CountryRule(id_card_ok=False, passport_months=6, note="Nie mamy zasad dla tego kraju: sprawdź na stronie MSZ.")
EU_RULE = CountryRule(id_card_ok=True)


def msz_url(_country: str) -> str:
    # gov.pl country pages have no stable slug per country name; the list page links them all
    return MSZ_URL


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    return date(year, month, 28)


def country_rule(country: str) -> CountryRule:
    c = (country or "").strip().lower()
    if c in COUNTRY_RULES:
        return COUNTRY_RULES[c]
    if c in EKUZ_COUNTRIES:
        return EU_RULE
    return DEFAULT_FAR


def ekuz_works(country: str) -> bool:
    return (country or "").strip().lower() in EKUZ_COUNTRIES


def required_valid_until(p: Purchase) -> date | None:
    """Date the passport must still be valid on (None = through the stay)."""
    rule = country_rule(p.country)
    start = p.departure_date
    end = p.return_date or (start + timedelta(days=p.duration_nights or 7) if start else None)
    if start is None:
        return None
    if rule.passport_days:
        base = start if rule.validity_from == "entry" else end
        return base + timedelta(days=rule.passport_days)
    if rule.passport_months:
        base = start if rule.validity_from == "entry" else end
        return add_months(base, rule.passport_months)
    return end


# --- items -----------------------------------------------------------------------------------


@dataclass
class Item:
    id: str
    group: str  # dokumenty | zdrowie | platnosci | lot | wyjazd
    title: str
    detail: str
    days_before: int  # due this many days before departure
    link: str | None = None
    link_label: str | None = None
    warning: bool = False  # a problem we can see (e.g. passport expires too early)
    auto_done: bool = False  # we know it is done (e.g. ID card is enough)
    extra: dict = field(default_factory=dict)


GROUPS = {
    "dokumenty": "Dokumenty",
    "zdrowie": "Ubezpieczenie i zdrowie",
    "platnosci": "Płatności i rezerwacja",
    "lot": "Lot i odprawa",
    "wyjazd": "Dojazd i pakowanie",
}


def _doc_items(p: Purchase, docs: TravelDocuments) -> list[Item]:
    rule = country_rule(p.country)
    until = required_valid_until(p)
    msz = msz_url(p.country)
    items: list[Item] = []
    need = "dowód osobisty albo paszport" if rule.id_card_ok else "paszport (dowód nie wystarczy)"
    rule_txt = []
    if rule.passport_days:
        rule_txt.append(f"paszport ważny min. {rule.passport_days} dni od wjazdu")
    elif rule.passport_months:
        rule_txt.append(
            f"paszport ważny min. {rule.passport_months} mies. od "
            + ("wjazdu" if rule.validity_from == "entry" else "powrotu")
        )
    if rule.note:
        rule_txt.append(rule.note)
    detail = f"{p.country}: {need}." + (" " + "; ".join(rule_txt) + "." if rule_txt else "")
    detail += " Dzieci potrzebują własnego dokumentu."

    problems: list[str] = []
    checked: list[str] = []
    usable = [d for d in docs.documents if d.kind == "passport" or rule.id_card_ok]
    for person in sorted({d.person for d in docs.documents}):
        mine = [d for d in usable if d.person == person]
        best = max(mine, key=lambda d: d.expires_on, default=None)
        if best is None:
            problems.append(f"{person}: brak paszportu")
        elif until and best.expires_on < until:
            problems.append(f"{person}: {('paszport' if best.kind == 'passport' else 'dowód')} ważny do {best.expires_on:%d.%m.%Y}, potrzeba do {until:%d.%m.%Y}")
        else:
            checked.append(person)
    if problems:
        detail += " Problem: " + "; ".join(problems) + "."
    elif checked:
        detail += f" Sprawdziłem zapisane dokumenty ({', '.join(checked)}): ważność OK."
    # a new passport takes ~30 days (gov.pl), so this is due early
    items.append(
        Item(
            "documents", "dokumenty", "Ważne dokumenty dla każdego", detail, 45,
            link="/wyjazdy#dokumenty", link_label="Zapisz daty ważności",
            warning=bool(problems), auto_done=bool(checked) and not problems,
            extra={"valid_until": until.isoformat() if until else None, "id_card_ok": rule.id_card_ok},
        )
    )
    if rule.visa:
        items.append(Item("visa", "dokumenty", "Wiza lub zezwolenie wjazdowe", rule.visa, 14, link=msz, link_label="Zasady na stronie MSZ"))
    items.append(
        Item(
            "msz", "dokumenty", "Ostrzeżenia MSZ i rejestracja w Odyseuszu",
            "Sprawdź ostrzeżenia dla kraju tuż przed wylotem i zgłoś wyjazd w systemie Odyseusz (konsul wie, że tam jesteś).",
            7, link=msz, link_label="Strona MSZ",
            extra={"odyseusz_url": ODYSEUSZ_URL},
        )
    )
    items.append(
        Item(
            "vouchers", "dokumenty", "Bilety i vouchery od biura",
            "Biuro wysyła dokumenty podróży zwykle kilka dni przed wylotem (mail lub panel klienta). "
            "Sprawdź imiona i nazwiska: muszą być jak w dokumencie. Część krajów wymaga wydruku vouchera.",
            5,
        )
    )
    return items


def _health_items(p: Purchase) -> list[Item]:
    items = []
    if ekuz_works(p.country):
        items.append(
            Item(
                "ekuz", "zdrowie", "Karta EKUZ dla każdego",
                f"{p.country}: EKUZ daje tu leczenie publiczne na zasadach jak dla miejscowych. "
                "Wniosek w NFZ (online przez IKP), karta jest bezpłatna. Nie zastępuje ubezpieczenia (np. transport do Polski).",
                21, link="https://www.nfz.gov.pl/dla-pacjenta/zalatw-sprawe-krok-po-kroku/jak-uzyskac-karte-ekuz/",
                link_label="Jak dostać EKUZ (NFZ)",
            )
        )
    else:
        items.append(
            Item(
                "ekuz", "zdrowie", "EKUZ tu nie działa",
                f"{p.country} jest poza UE/EOG, więc liczy się tylko ubezpieczenie podróżne.",
                21, auto_done=True,
            )
        )
    items.append(
        Item(
            "insurance", "zdrowie", "Ubezpieczenie: sprawdź sumy i dokup, czego brakuje",
            "Pakiet z biura ma zwykle podstawowe KL i NNW z niskimi sumami. Sprawdź sumę kosztów leczenia "
            "(poza Europą wybierz wyższą), choroby przewlekłe, sporty i bagaż. "
            "Ubezpieczenie od rezygnacji trzeba kupić zwykle w kilka dni od rezerwacji.",
            30,
        )
    )
    if p.children:
        items.append(
            Item(
                "kids_health", "zdrowie", "Leki i dokumenty dzieci",
                "Apteczka dla dzieci, książeczka zdrowia lub karta szczepień, własny dokument każdego dziecka.",
                7,
            )
        )
    return items


def _payment_items(p: Purchase) -> list[Item]:
    return [
        Item(
            "final_payment", "platnosci", "Dopłata reszty ceny",
            "Przy zaliczce resztę płaci się zwykle ok. 30 dni przed wylotem (termin jest w umowie). "
            "Po terminie biuro może anulować rezerwację.",
            30,
        ),
        Item(
            "price_watch", "platnosci", "Pilnuję ceny po zakupie",
            "Aplikacja co godzinę sprawdza, czy ta sama wycieczka nie jest tańsza, i napisze na Telegramie.",
            60, auto_done=True,
        ),
    ]


def _flight_items(p: Purchase) -> list[Item]:
    if p.transport_type and p.transport_type not in ("flight", "plane", "samolot"):
        return []
    return [
        Item(
            "flight_times", "lot", "Godziny lotów jeszcze raz",
            "Godziny lotów czarterowych potrafią się zmienić. Sprawdź je w dokumentach i w panelu biura kilka dni przed wylotem.",
            3,
        ),
        Item(
            "checkin", "lot", "Odprawa online (jeśli przewoźnik ją ma)",
            "Przy czarterach odprawa jest często tylko na lotnisku; jeśli przewoźnik ma odprawę online, "
            "zwykle otwiera się 24-72 h przed wylotem. Zbiórka na lotnisku zwykle 2-2,5 h przed wylotem.",
            2,
        ),
    ]


def _trip_items(p: Purchase) -> list[Item]:
    items = [
        Item(
            "airport_transfer", "wyjazd", f"Dojazd na lotnisko ({p.departure_city or 'wylot'})",
            "Pociąg, parking (taniej z rezerwacją z wyprzedzeniem) albo podwózka. Policz zapas na korki i kontrolę bezpieczeństwa.",
            7,
        ),
        Item(
            "hotel_transfer", "wyjazd", "Transfer z lotniska do hotelu",
            "W pakiecie transfer jest zwykle wliczony: sprawdź w umowie. Rezydent czeka w hali przylotów.",
            7,
        ),
    ]
    if not ekuz_works(p.country):
        items.append(
            Item(
                "roaming", "wyjazd", "Telefon: roaming poza UE",
                "Poza UE internet w roamingu bywa bardzo drogi. Wyłącz dane albo kup pakiet lub kartę eSIM.",
                3,
            )
        )
    items.append(
        Item(
            "packing", "wyjazd", "Pakowanie",
            "Limit bagażu jest w dokumentach podróży. Plan wyjazdu ze spakowaniem jest na stronie oferty.",
            2, link=f"/oferta/{p.offer_id}", link_label="Plan wyjazdu",
        )
    )
    return items


def build_items(p: Purchase, docs: TravelDocuments) -> list[Item]:
    return [*_doc_items(p, docs), *_health_items(p), *_payment_items(p), *_flight_items(p), *_trip_items(p)]


def _status(item: Item, done: bool, due: date, today: date) -> str:
    if done or item.auto_done:
        return "done"
    if due < today:
        return "overdue"
    if (due - today).days <= 7:
        return "soon"
    return "later"


def checklist(p: Purchase, docs: TravelDocuments, today: date | None = None) -> dict:
    today = today or date.today()
    dep = p.departure_date
    days_left = (dep - today).days if dep else None
    out = []
    for it in build_items(p, docs):
        due = (dep - timedelta(days=it.days_before)) if dep else today
        # bought after the usual date (last minute): due on the purchase day, not before it
        bought = p.bought_at.date()
        if due < bought:
            due = min(bought, dep) if dep else bought
        done = it.id in p.checklist_done
        out.append(
            {
                "id": it.id,
                "group": it.group,
                "group_label": GROUPS[it.group],
                "title": it.title,
                "detail": it.detail,
                "due_date": due.isoformat(),
                "days_before": it.days_before,
                "status": _status(it, done, due, today),
                "done": done or it.auto_done,
                "auto": it.auto_done,
                "warning": it.warning,
                "link": it.link,
                "link_label": it.link_label,
                **({"extra": it.extra} if it.extra else {}),
            }
        )
    out.sort(key=lambda x: (x["done"], x["due_date"]))
    total = len(out)
    done_n = sum(1 for x in out if x["done"])
    nxt = next((x for x in out if not x["done"]), None)
    return {
        "offer_id": p.offer_id,
        "hotel_name": p.hotel_name,
        "country": p.country,
        "departure_date": dep.isoformat() if dep else None,
        "return_date": p.return_date.isoformat() if p.return_date else None,
        "days_left": days_left,
        "countdown": countdown_label(days_left),
        "done": done_n,
        "total": total,
        "next": nxt,
        "warnings": sum(1 for x in out if x["warning"]),
        "items": out,
        "rules_checked": RULES_CHECKED,
        "msz_url": msz_url(p.country),
    }


def countdown_label(days: int | None) -> str:
    if days is None:
        return ""
    if days < 0:
        return "Po wyjeździe"
    if days == 0:
        return "Wylot dziś!"
    if days == 1:
        return "Wylot jutro"
    return f"Jeszcze {days} dni"


def upcoming(purchases: list[Purchase], today: date) -> list[Purchase]:
    return sorted(
        (p for p in purchases if not p.archived and p.departure_date and p.departure_date >= today),
        key=lambda p: p.departure_date,
    )


# --- Telegram reminders ------------------------------------------------------------------------

Sender = Callable[[str], Awaitable[bool]]
REMIND_ITEMS_MAX = 6


async def run_checklist_reminders(session: AsyncSession, sender: Sender | None, now: datetime | None = None) -> dict:
    """Once a day per trip at most: what is due within a week and not ticked yet."""
    now = now or datetime.now(UTC)
    today = now.date()
    purchases = await load_purchases(session, lock=True)
    docs = await load_travel_documents(session)
    sent = 0
    for p in upcoming(purchases.items, today):
        if p.reminded_on == today:
            continue
        cl = checklist(p, docs, today)
        due = [x for x in cl["items"] if not x["done"] and x["status"] in ("soon", "overdue") and x["id"] not in p.reminded_items]
        if not due:
            continue
        lines = [
            f"🧳 <b>{html.escape(cl['countdown'])}: {html.escape(p.hotel_name)}</b>",
            f"📅 wylot {p.departure_date:%d.%m.%Y} · zrobione {cl['done']}/{cl['total']}",
            "",
            *[
                f"{'⚠️' if x['warning'] or x['status'] == 'overdue' else '☐'} {html.escape(x['title'])}"
                for x in due[:REMIND_ITEMS_MAX]
            ],
            "",
            "Odhacz w aplikacji: Moje wyjazdy.",
        ]
        if sender is not None and await sender("\n".join(lines)):
            p.reminded_on = today
            p.reminded_items = sorted({*p.reminded_items, *(x["id"] for x in due[:REMIND_ITEMS_MAX])})
            sent += 1
    await save_purchases(session, purchases)
    await session.commit()
    return {"sent": sent}

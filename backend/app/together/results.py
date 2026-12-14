"""Tally of a shared plan's votes and the common favourite.

Pure functions (no database), so the rules are easy to test and to explain:

- a vote is ❤️ "Bardzo chcę" (+2), 👍 "Tak" (+1) or 👎 "Nie" (-1);
- an offer nobody is against ranks above any offer someone is against (a veto), then
  more points, then more ❤️, then the lower price;
- a "match" is an offer every voter has said yes to (at least two people);
- the common favourite is the best offer when everyone has voted on it and nobody is
  against it. Otherwise the app says who still has to vote, or that there is no
  agreement and which offer is the least disputed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

VOTE_LABELS = {2: "Bardzo chcę", 1: "Tak", -1: "Nie"}
VOTE_VALUES = frozenset(VOTE_LABELS)

State = Literal["empty", "waiting", "leading", "agreed", "split"]


@dataclass
class ItemInput:
    id: str
    title: str
    price_pp: float | None
    # voter id -> vote value
    votes: dict[str, int] = field(default_factory=dict)
    available: bool = True


@dataclass
class ItemTally:
    id: str
    points: int
    love: int
    yes: int
    no: int
    voted: int
    missing: list[str]
    match: bool
    veto: bool
    rank: int = 0


@dataclass
class Favourite:
    state: State
    item_id: str | None
    headline: str
    detail: str


def _plural_osoby(n: int) -> str:
    if n == 1:
        return "1 osoba"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} osoby"
    return f"{n} osób"


def tally(items: list[ItemInput], voters: dict[str, str]) -> tuple[list[ItemTally], Favourite]:
    """Rank the items and pick the favourite. ``voters`` maps voter id -> name, and only
    people who voted at least once count (an opened link without votes is not a "no")."""
    active = [vid for vid in voters if any(vid in it.votes for it in items)]
    rows: list[tuple[tuple, ItemTally, ItemInput]] = []
    for it in items:
        values = [v for vid, v in it.votes.items() if vid in active]
        no = sum(1 for v in values if v < 0)
        t = ItemTally(
            id=it.id,
            points=sum(values),
            love=sum(1 for v in values if v == 2),
            yes=sum(1 for v in values if v == 1),
            no=no,
            voted=len(values),
            missing=[voters[v] for v in active if v not in it.votes],
            match=len(active) >= 2 and len(values) == len(active) and no == 0,
            veto=no > 0,
        )
        # unavailable offers go last: nobody can buy them any more
        key = (it.available, not t.veto, t.points, t.love, -(it.price_pp or 1e12))
        rows.append((key, t, it))
    rows.sort(key=lambda r: r[0], reverse=True)
    ranked = []
    for i, (_, t, _) in enumerate(rows, start=1):
        t.rank = i
        ranked.append(t)

    if not items:
        return ranked, Favourite("empty", None, "Dodaj oferty do wyboru", "Plan nie ma jeszcze żadnej oferty.")
    if not active:
        return ranked, Favourite(
            "waiting", None, "Czekamy na pierwsze głosy",
            "Wyślij link i zagłosuj sam — wynik pojawi się tutaj.",
        )

    top_t, top_in = rows[0][1], rows[0][2]
    title = top_in.title
    if not top_in.available:
        return ranked, Favourite(
            "split", top_t.id, "Żadna oferta nie jest już dostępna",
            "Dodaj nowe kandydatki albo poszukaj podobnych.",
        )
    if top_t.veto:
        return ranked, Favourite(
            "split", top_t.id, "Brak zgody",
            f"Każda oferta ma przynajmniej jedno „nie”. Najmniej sporna: {title}.",
        )
    if top_t.points <= 0:
        return ranked, Favourite("waiting", None, "Nikt jeszcze nie wybrał", "Na razie brak głosów na „tak”.")
    if len(active) < 2:
        who = voters[active[0]]
        return ranked, Favourite(
            "leading", top_t.id, f"Na razie prowadzi: {title}",
            f"Głosował(a) tylko {who}. Wynik będzie wspólny, gdy zagłosuje ktoś jeszcze.",
        )
    if top_t.missing:
        return ranked, Favourite(
            "leading", top_t.id, f"Na razie prowadzi: {title}",
            f"Jeszcze nie zagłosował(a): {', '.join(top_t.missing)}.",
        )
    matches = sum(1 for t in ranked if t.match)
    extra = f" Wszyscy na tak przy {matches} ofertach." if matches > 1 else ""
    return ranked, Favourite(
        "agreed", top_t.id, f"Wspólny faworyt: {title}",
        f"{_plural_osoby(len(active))} na tak, nikt przeciw ({top_t.love}× ❤️).{extra}",
    )

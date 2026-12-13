# Ceny dla rodziny (wiek dzieci)

Biura liczą cenę dziecka z jego daty urodzenia: niemowlę leci prawie za darmo, 12-latek płaci
niemal jak dorosły. Dlatego „średnia cena za osobę dla 2 dorosłych” nic nie mówi rodzinie.

## Jak to działa

0. Profili („dla kogo szukam”) może być kilka, każdy z własnym składem: scheduler importuje
   ceny dla każdego innego składu raz (dwa profile z tą samą rodziną dzielą import).
   Szczegóły: `docs/search-profiles.md`.
1. Profil (`/profil`): liczba dorosłych, dzieci, wiek dzieci w dniu wyjazdu i opcjonalnie
   dokładne daty urodzenia. Przełącznik „Pobieraj ceny dla mojej rodziny” (domyślnie włączony).
2. Gdy skład różni się od 2 dorosłych, scheduler po zwykłym imporcie danego biura i kraju robi
   drugi import z tym składem (`filter_params["party"]`, `app/core/party.py`).
3. Każda cena rodzinna musi zostać potwierdzona danymi biura: liczba dorosłych i dzieci oraz wiek
   dzieci (z dat urodzenia, które biuro podaje przy cenie) muszą się zgadzać z zapytaniem. Jeśli
   biuro zignoruje uczestników i odda cenę dla 2 dorosłych, oferta jest odrzucana (log ostrzeżenia),
   a nie zapisywana jako cena rodzinna.
4. Wiersz oferty dostaje `party_key` (np. `2+2:5,8`, wiek w dniu wyjazdu). Należy on do
   tożsamości oferty (`uq_offer_identity`) i klucza wariantu, więc historia ceny rodzinnej nigdy
   nie miesza się z ceną dla 2 dorosłych. Domyślne oferty mają `party_key = ""`.
5. Deal Score porównuje cenę tylko z ofertami dla tego samego składu (`MarketIndex._group_key`).
   Na początku może więc pisać „Za mało danych”, dopóki nie zbierze się historia rodzinnych cen.
6. Dostępność: import rodzinny oznacza jako „zniknęła” tylko oferty rodzinne o tym samym
   składzie, a zwykły import tylko oferty domyślne.
7. „Okazje dla Ciebie” przy profilu z dziećmi pokazują wyłącznie ceny rodzinne. Karta i strona
   oferty pokazują wtedy „X zł za całą rodzinę”, link do biura zawiera uczestników.

Bez dat urodzenia wiek z profilu zamieniamy na datę urodzenia = 1. dzień bieżącego miesiąca
minus wiek. Data zmienia się raz w miesiącu, nie codziennie, i daje podany wiek dla wyjazdów
w najbliższych ~11 miesiącach. Dokładne daty z profilu są zawsze lepsze.

## Biura (sprawdzone na żywo 13.12.2026)

| Biuro | Parametry | Status |
|---|---|---|
| ITAKA | `adults[0]=2&children[0]=2018-05-10,2021-03-02` | działa, cena za każdego uczestnika z datą urodzenia |
| Rainbow | `dorosli=…&dorosli=…&dzieci=2018-05-10&dzieci=2021-03-02&liczbaPokoi=1` | działa, `DatyUrodzenia` w wyniku |
| TUI | JSON API strony: `POST /api/services/tui-search/api/search/offers`, nagłówek `tui-api-key: www`, `numberOfAdults` + `childrenBirthdays: ["10.05.2018", …]`, kraj jako kod 2-literowy (`EG`) | działa (13.12.2026), bez przeglądarki. Daty urodzenia wracają w `offerCode` (`Ch02BD2018051020210302`), z nich liczymy wiek. Cena „za osobę” TUI to cena dorosłego, więc dla rodziny liczymy średnią z ceny całkowitej. |
| Wakacje.pl | — | strona zwraca 403 (CloudFront) dla automatycznych zapytań, także zwykły import. Celowo nie obchodzimy tej blokady. |

Testy: `backend/tests/test_family_pricing.py` na prawdziwych stronach zapisanych w
`backend/tests/fixtures/family_pricing_live.json`.

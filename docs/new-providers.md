# Exim Tours, Grecos, Anex Tour (Dec 2026)

Checked live on Dec 13 2026 from Adrian's PC (the cloud container can't reach travel sites).

| Biuro | Źródło danych | Ceny rodzinne | Uwagi |
|---|---|---|---|
| Exim Tours | `exim.pl/api/searchapi/getsearchresult` (JSON wyników wyszukiwania) | tak, wiek dzieci (`ka1`) | kraje → id kierunków z `/api/searchfilter/getfilter`; tylko polskie lotniska |
| Grecos | `grecos.pl/api/sitecore/OffersList/LoadMoreOffers` (JSON kart) | tak, daty urodzenia (`Child1=YYYYMMDD`) | tylko Grecja i Cypr; serwer nie wysyła certyfikatu pośredniego, dokładamy go z adresu z certyfikatu (weryfikacja TLS dalej włączona) |
| Anex Tour | `webapi.anextour.com.pl/search` (API SAMO strony) | tak, wiek dzieci (`AGES`), sprawdzana liczba osób | zakres dat max ~3 tygodnie, więc okna 2-tygodniowe; domyślnie wyloty z Warszawy i Katowic (albo miasta z ustawień); link prowadzi na stronę hotelu |
| Coral Travel | — | — | **blokada botów** (Imperva/Incapsula „Pardon Our Interruption”), nie obchodzimy |
| Join Up! | — | — | regiony i daty działają, ale wyszukiwarka ofert (`/api/main/tour/tours`) odpowiada 429 na zapytania spoza przeglądarki; traktujemy jako blokadę i nie obchodzimy |

Każde z trzech API zwraca najtańszy termin hotelu w zadanym zakresie dat, więc importer pyta
o kilka okien wylotu (`app/providers/common.py: DEFAULT_WINDOWS`, Anex: własne okna), żeby
hotel miał cenę na każdy okres, a nie jedną na cały rok.

Testy: `backend/tests/test_new_providers.py` na prawdziwych odpowiedziach zapisanych
w `backend/tests/fixtures/new_providers_live.json`.

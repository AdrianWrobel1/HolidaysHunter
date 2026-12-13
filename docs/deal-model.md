# Model oceny okazji HolidaysHunter (v2) — metody

Kod: `backend/app/deals/` (`engine.py`, `stats.py`, `variant.py`, `calendar_pl.py`,
`seasonality.py`, `forecast.py`, `refresh.py`, `backtest.py`). Testy:
`tests/test_deal_model_v2*.py`.

Model rozdziela trzy pytania, które konkurencja zwykle miesza w jednej liczbie:

1. **Ocena okazji** (Deal Score 0–100): czy obecna cena jest nietypowo dobra *za to, co
   kupujesz*?
2. **Prognoza** (7 dni): jakie jest prawdopodobieństwo spadku, wzrostu i zniknięcia oferty?
3. **Decyzja**: kupić teraz czy czekać, czyli oczekiwany koszt czekania.

Czas do wylotu **nie** wpływa na Deal Score (inaczej niż w Roamio Score, gdzie daje od −10
do +10 pkt). Gdyby wpływał, prawdziwe okazje last minute byłyby karane. Czas do wylotu
wpływa na prognozę, a przez nią na rekomendację.

---

## 1. Tożsamość wariantu (co wolno porównywać)

**Wariant** = biuro + hotel + data wylotu + liczba nocy + lotnisko + pokój + wyżywienie +
skład (dorośli + dzieci). `variant_key = sha1(...)[:32]` (`variant.py`).

* Identyfikator biura to za mało. Wakacje.pl ma ten sam `offerId` dla 2, 3 i 2+1 osób
  (test z 12.12.2026: 3 559 / 5 050 / 4 167 zł), a ITAKA wydaje nowe `rateId` przy
  ponownej publikacji taryfy. Import szuka najpierw po identyfikatorze biura, potem po
  `variant_key`. Wiersz przejmuje nowy identyfikator, więc historia ceny jest zachowana.
* **Zmiana produktu ≠ zmiana ceny.** Data powrotu, godziny lotów, transport i kod pokoju
  tworzą odcisk produktu `product_fp`. Każdy wiersz historii cen ma swój `product_fp`. Po
  zmianie zaczyna się nowy *segment* i analiza historii czyta tylko bieżący segment.
  Zapisujemy wtedy zdarzenie `offer_events.kind = product_change` z polami *przed/po*.
  Dzięki temu oferta „tańsza, bo wylot jest teraz o 05:00” nie jest pokazywana jako
  obniżka.
* **Statusy zniknięcia** (`availability_status`):
  * `gone_variant`: hotel jest dalej w imporcie, a ten termin, lotnisko lub wyżywienie
    już nie. To najpewniej wyprzedanie.
  * `gone_hotel`: brak całego hotelu. Oferta wycofana albo poza zakresem importu.
  * `departed`: termin minął.

  Każda zmiana zapisuje zdarzenie `gone` lub `back_in_stock`. Prawdziwego „wyprzedane” od
  „wycofane” z samych list ofert nie da się odróżnić i model tego nie udaje.

## 2. Deal Score

### 2.1 Rynek (porównywalne oferty)

Porównywalne oferty mają ten sam kraj (lub region, gdy jest w nim ≥ 8 ofert), transport,
wyżywienie i skład. Gwiazdki mogą się różnić o ±0,5, liczba nocy o ±3, a data wylotu
o ±21 dni. Wykluczamy samą ofertę i ten sam hotel z tego samego dnia. Benchmark tworzą
tylko ceny wiarygodne (`validation.is_market_sane`).

Porównujemy cenę za osobę za noc (PPN). Ceny porównywalnych ofert z innej klasy sezonu
przeliczamy na sezon oferty: `PPN_adj = PPN · m(sezon_celu) / m(sezon_porównania)`
(punkt 3).

Na próbie `x_1..x_n` liczymy:

| Wielkość | Wzór | Źródło |
|---|---|---|
| mediana, `discount` | `(med − x)/med` | — |
| percentyl mid-rank | `F(x) = (#{x_i<x} + ½·#{x_i=x}) / n` | pozycja Hazena |
| odporne z | `z = (x − med) / (1.4826·MAD)` | Rousseeuw & Croux 1993 |
| zmodyfikowane z | `M = 0.6745·(x − med)/MAD`, \|M\| > 3,5 = obserwacja odstająca | Iglewicz & Hoaglin 1993 |
| 90% CI mediany | `[x_(k), x_(n−k+1)]`, k: `1 − 2·P(Bin(n,½) ≤ k−1) ≥ 0,9` | Conover 1999, §3.2 |

Składowa rynku wymaga, żeby **istotność statystyczna i praktyczna wskazywały to samo**
(Kirk 1996):

```
c_stat = ½·(1 − 2F) + ½·(−tanh(z/2))
c_econ = tanh(discount / 25%)
c_market = sign · min(|c_stat|, |c_econ|)   (0, gdy znaki są różne)
```

Na wąskim rynku (rozrzut ±3%) 5% taniej to statystycznie „odstające”, ale dla klienta to
nie okazja. Na bardzo szerokim rynku 20% taniej może być zwykłym szumem. Minimum z obu
składowych chroni przed oboma błędami.

### 2.2 Własna historia wariantu

Cena jest funkcją schodkową (wiersz powstaje tylko przy zmianie), więc liczymy statystyki
**ważone czasem** dla okien 7, 30 i 90 dni: TWAP, minimum, maksimum oraz percentyl ceny
bieżącej w jej własnych 90 dniach. To podejście Keepa: średnie ważone 7/31/90 dni.

* `history = tanh(((TWAP30 − p)/TWAP30) / 10%)`. Wymaga ≥ 3 dni obserwacji; w przeciwnym
  razie bierzemy TWAP90.
* `near_min`: 1, gdy p ≤ min90, i liniowo do 0 przy p = 1,05·min90. To reguła
  CamelCamelCamel, że dobra cena to ≤ 5% nad historycznym minimum. Wymaga ≥ 7 dni
  historii.
* `fresh_drop`: ostatnia zmiana ceny w ciągu 72 h, mierzona **jak w dyrektywie Omnibus**
  (art. 6a dyrektywy 98/6/WE, zmienionej dyrektywą 2019/2161). Punktem odniesienia jest
  najniższa cena z 30 dni przed obniżką, a nie cena tuż przed nią.
  `c = min(1, real_drop/10%)`.
* **Pozorna promocja** (`fake_promo`): ogłoszona obniżka ≥ 3%, a realna (Omnibus) ≤ 0,5%,
  czyli cena tylko wraca do poziomu sprzed niedawnej podwyżki. Daje `fresh_drop = −0,5`,
  flagę i ostrzeżenie na karcie.

### 2.3 Jakość za te pieniądze

`quality = tanh((ocena − mediana ocen porównywalnych ofert w paśmie ±15% PPN) / 1 pkt)`.
Wymaga ≥ 3 ocen w paśmie.

### 2.4 Złożenie i pewność

```
core  = 50 · Σ w_i c_i / Σ w_i         w = {market: 25, history: 10}, tylko dostępne
adj   = 5·near_min + 5·fresh_drop + 5·quality      (tylko dostępne)
raw   = 50 + core + adj
score = clip(50 + (raw − 50)·(0,5 + 0,5·min(1, n/15)), 0, 100)
```

* Brak historii nie obniża oceny nowej oferty, bo średnia jest liczona po dostępnych
  składowych. To naprawia znany błąd Priority Score V3.
* Przy n < 4 porównywalnych ofertach nie ma oceny („Za mało danych”).
* Pewność:
  * `high`: n ≥ 15, rynek regionalny i względna szerokość CI mediany ≤ 30%;
  * `medium`: n ≥ 15 albo n ≥ 8 w regionie;
  * w pozostałych przypadkach `low`.
* Etykiety bez zmian: ≥ 80 „Super okazja”, ≥ 62 „Dobra cena”, ≥ 42 „Cena typowa”.

Kalibracja (rynek 30 ofert, sama składowa rynku, rozrzut cen σ):

| taniej o | σ = 3% | σ = 10% | σ = 20% |
|---|---|---|---|
| 0% | 51 | 52 | 44 |
| 5% | 61 | 62 | 54 |
| 10% | 70 | 71 | 63 |
| 20% | 84 | 84 | 78 |
| 30% | 92 | 92 | 86 |
| −10% | 32 | 33 | 26 |

Progi odpowiadają poziomom z analizy rynku: 5–10% to dobra cena, 10–20% okazja, powyżej
20% bardzo dobra okazja. Na rozproszonym rynku ten sam rabat waży mniej.

## 3. Sezonowość (polski kalendarz)

Klasy sezonu (`calendar_pl.py`): `ferie`, `christmas`, `easter` (Wielkanoc liczona
algorytmem Meeusa/Jonesa/Butchera), `majowka`, `summer_peak` (od końca roku szkolnego,
czyli ostatniego piątku czerwca, do 31.08; szczyt 25.07–15.08), `shoulder` (V, VI, IX)
oraz `off`.

Ferie 2027 (MEN) w 3 grupach województw. `ferie_share` to udział uczniów na feriach danego
dnia, ważony populacją województw (GUS 2024, przybliżenie):

* 18–31.01: podkarpackie, podlaskie, dolnośląskie, łódzkie, śląskie, opolskie (≈ 37%);
* 1–14.02: mazowieckie, pomorskie, świętokrzyskie, lubelskie (≈ 29%);
* 15–28.02: lubuskie, kujawsko-pomorskie, warmińsko-mazurskie, wielkopolskie,
  zachodniopomorskie, małopolskie (≈ 34%).

**Mnożniki** `m_s` (off = 1) estymujemy na naszych danych modelem hedonicznym z efektami
stałymi hotelu, czyli logiką „repeat sales” (Bailey, Muth & Nourse 1963; Case & Shiller
1987):

```
log PPN_ij = α_hotel×wyżywienie×skład + β_sezon + ε
```

Rozwiązanie liczymy metodą naprzemiennych projekcji. Identyfikację dają tylko produkty
widziane w ≥ 2 sezonach, więc drogi hotel nie udaje drogiego sezonu. Każdy współczynnik
β ściągamy do logarytmu mnożnika a priori: `w = n_s/(n_s + 30)`.

Mnożniki a priori:

| klasa | mnożnik | na podstawie |
|---|---|---|
| ferie | 1,30 | Wakacje.pl 2025: marzec 27% taniej niż ferie |
| summer_peak | 1,25 | IX −10% i X −20% względem VIII |
| christmas | 1,30 | — |
| easter | 1,15 | — |
| majowka | 1,12 | — |
| shoulder | 1,05 | — |

Bieżące wartości zwraca `GET /api/deals/model`.

## 4. Prognoza 7-dniowa i decyzja

**Próbki** (`forecast.label_samples`): dla każdego wariantu bierzemy raz dziennie moment
t z czasem do wylotu L i horyzontem `h = min(7, L−1)` dni. Wynik:

* `gone`: wariant zniknął w (t, t+h], przed wylotem;
* `drop`: p(t+h) ≤ 0,97·p(t);
* `rise`: p(t+h) ≥ 1,03·p(t);
* `flat`: w pozostałych przypadkach.

Próbki, których horyzont jeszcze nie minął, są ucięte (right-censoring) i pomijane.
Znikające oferty wchodzą do próby jako `gone`, co ogranicza błąd przeżywalności
(survivorship bias), opisany w metodologii Wakacje Maciek Studio.

**Warstwy**: kubełek czasu do wylotu (0–7, 8–14, 15–30, 31–60, 61–90, 91+) × wysoki
sezon. Każdy wariant ma łączną wagę 1 w warstwie, bo nakładające się okna są
autokorelowane.

**Estymator**: średnia a posteriori Dirichleta i rozkładu wielomianowego:

```
P(k) = (n_k + a·prior_k) / (n + a),   a = 20
```

Prior poza sezonem opiera się na udziale ofert tańszych o ponad 3% po tygodniu (Wakacje
Maciek Studio, 40 tys. ofert, IX–XII 2026):

| kubełek | 91+ | 61–90 | 31–60 | 15–30 | 8–14 | 0–7 |
|---|---|---|---|---|---|---|
| spadek | 8% | 14% | 20% | 29% | 39% | ~45%* |

\* ekstrapolacja z dziennych zmian.

Prior w wysokim sezonie ma mniej spadków i więcej wzrostów. Traveldata 2024–2026: w
szczycie lata last minute był o 10–31% droższy niż first minute. Wielkości spadków
i wzrostów a priori (6% i 5%) oraz prawdopodobieństwa „rise” i „gone” to **nasze
założenia**, dopóki własne dane ich nie zastąpią. Pole `data_weight = n/(n+a)` pokazuje,
ile w wyniku jest danych.

**Decyzja** (na osobę):

```
ECW = P(rise)·E[wzrost] − P(drop)·E[spadek] + P(gone)·L_gone
L_gone = max(2%·p, typowa_cena − p)      zastępstwem jest rynek
ECW > 1%·p → „Kupuj teraz”;  ECW < −1%·p → „Możesz poczekać”;  inaczej „Brak wyraźnego sygnału”
```

Jeśli oferta jest wyraźnie tańsza od rynku, jej zniknięcie kosztuje tyle, ile wynosi
różnica do rynku. Dlatego super okazje częściej dostają „Kupuj teraz”.

## 5. Odświeżanie i weryfikacja przed alertem

| dni do wylotu | 0–3 | 4–7 | 8–14 | 15–30 | 31–90 | 91+ |
|---|---|---|---|---|---|---|
| odświeżanie | 1 h | 2 h | 3 h | 6 h | 12 h | 24 h |

* Zadanie `hot_refresh` (co 30 min) importuje ponownie pary biuro × kraj, w których są
  zaległe *ważne* oferty: obserwowane albo ze score ≥ 62.
* Alert wychodzi tylko z ceny potwierdzonej w ciągu `clamp(2·interwał, 3 h, 36 h)`.
* Ceny wymagające potwierdzenia w kolejnym imporcie:
  * spadek ≥ 45% w jednym imporcie;
  * cena odstająca od rynku (M ≤ −3,5).
* Alert „znów dostępna” wychodzi dla obserwowanych ofert, które wróciły.

## 6. Godziny lotów

Liczymy *efektywne dni urlopu*. Dzień 1 zaczyna się ok. 6 h po starcie, ostatni dzień
kończy się 3 h przed lotem powrotnym, a użyteczne godziny to 08–22:
`effective = (noce − 1) + frac(dzień 1) + frac(ostatni)`.

Ostrzeżenia na karcie: `late_outbound` (wylot ≥ 15:00), `early_return` (powrót < 10:00),
loty nocne. Pole `flight.per_day_pp` podaje cenę za efektywny dzień.

## 7. Backtest

`python -m app.deals.backtest --weeks 8 [--out raport.json]` albo
`POST /api/deals/backtest?weeks=8`. Backtest działa w trybie walk-forward, bez
podglądania przyszłości:

* **Prognoza**: wynik Briera i log loss modelu w porównaniu z samym priorem i
  z klimatologią, tabela niezawodności (reliability) oraz oszczędność reguły kup/czekaj
  w porównaniu z „zawsze kupuj”, „zawsze czekaj” i wyrocznią.
* **Deal Score**: rynek odtwarzamy dokładnie z cen obowiązujących w chwili T. Sprawdzamy
  AUC (U Manna–Whitneya), czyli czy wysoki score oznacza, że później nie było ≥ 3% taniej,
  oraz wskaźnik trafień w pasmach 0–41, 42–61, 62–79 i 80+. „Dobry zakup” oznacza, że
  przez 14 dni (albo do wylotu) nie było ≥ 3% taniej. Okna, które jeszcze się nie
  skończyły, są pomijane (censoring) i liczone w polu `censored`.
* Zniknięcie oferty datujemy importem, który pierwszy jej nie zobaczył
  (`unavailable_since`). Do treningu wchodzi dopiero wtedy, gdy ten import nastąpił
  przed cutoffem.

Na danych syntetycznych (test) model ma Brier niższy niż sam prior. **Raport na prawdziwej
bazie trzeba uruchomić lokalnie**, bo kontener w chmurze nie ma dostępu do produkcyjnej
bazy ani stron biur.

## 8. Ograniczenia i dalsze kroki

* Sezonowość i prior prognozy opierają się na danych z jesieni i zimy 2026. Lato 2027
  trzeba będzie zweryfikować.
* Gdy będzie rok historii, można przejść na model uczony (np. gradient boosting
  z kwantylami, CatBoost) i porównać go w tym samym backteście. Obecny model zostaje jako
  baseline.
* Nie znamy dostępności miejsc, więc `gone` łączy wyprzedanie z wycofaniem oferty.
* Kody pokoju podają dziś tylko starsze strony ITAKI i Wakacje.pl. TUI ma pokój
  zakodowany w `offerCode`, a Rainbow w ogóle go nie podaje.

## Źródła

Bailey, Muth & Nourse (1963) *A Regression Method for Real Estate Price Index
Construction*, JASA · Case & Shiller (1987) *Prices of Single-Family Homes since 1970*,
NEER · Conover (1999) *Practical Nonparametric Statistics*, 3rd ed. · Iglewicz & Hoaglin
(1993) *How to Detect and Handle Outliers* · Rousseeuw & Croux (1993) *Alternatives to the
Median Absolute Deviation*, JASA · Kirk (1996) *Practical Significance: A Concept Whose
Time Has Come*, EPM · Brier (1950) *Verification of Forecasts Expressed in Terms of
Probability* · Dyrektywa (UE) 2019/2161 (Omnibus), art. 6a dyrektywy 98/6/WE · Keepa API
Deal Object · CamelCamelCamel *Repricing* · Google Flights *price insights* · Hopper
*price prediction* · Roamio Score · Traveldata / turystyka.rp.pl 2023–2026 · Wakacje.pl
media 2025–2026 · Wakacje Maciek Studio *kiedy-kupic* (XII 2026) · MEN, kalendarz roku
szkolnego 2026/2027.

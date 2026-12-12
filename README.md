# HolidaysHunter

Najwygodniej uruchamiać projekt w trybie developerskim w 3 krokach:

1. Postgres:
   ```powershell
   docker compose up -d postgres
   ```
2. Backend (najpierw skopiuj `backend/.env.example` do `backend/.env`; domyślnie logowanie jest wyłączone):
   ```powershell
   Set-Location .\backend
   .\.venv\Scripts\python.exe -m alembic upgrade head
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```
3. Frontend:
   ```powershell
   Set-Location .\frontend
   npm run dev
   ```

Adresy lokalne:

- Frontend: `http://localhost:3000`
- Backend API: `http://localhost:8000`
- Healthcheck backendu: `http://localhost:8000/health`

## Najczęstsze problemy

- `localhost:5432` nie działa: backend ma połączenie do Postgresa w `backend/.env`, więc bez uruchomionej bazy endpointy `/api/*` będą zwracały błędy.
- Port `8000` jest zajęty: jeśli `uvicorn` zgłasza `WinError 10048`, zamknij wcześniejszy proces Pythona na tym porcie albo uruchom backend na innym.
- Frontend nie widzi backendu: przeglądarka zawsze woła `/api/...` na adresie frontendu, a Next przekazuje to do `BACKEND_URL` (domyślnie `http://localhost:8000`). Adres backendu ustawiasz przy uruchomieniu, nie przy buildzie, więc ten sam obraz działa wszędzie.
- Ciągle przekierowuje na `/login`: ustaw w `backend/.env` `AUTH_DISABLED=true` (bez hasła) albo `APP_PASSWORD` i lokalnie po http `AUTH_COOKIE_SECURE=false`.

## Logowanie

Na własnym komputerze logowanie może być wyłączone (`AUTH_DISABLED=true`, domyślnie w `.env.example`): frontend wtedy nie pokazuje ekranu logowania. Na serwerze aplikacja ma jednego użytkownika i jedno hasło (`APP_PASSWORD`). Po zalogowaniu przeglądarka dostaje ciasteczko sesji ważne 30 dni. Zmiana hasła wylogowuje wszystkie sesje. Do skryptów można ustawić `API_TOKEN` i wysyłać `Authorization: Bearer <API_TOKEN>`. Usuwanie wszystkich ofert wymaga dodatkowo `?confirm=USUN-WSZYSTKO`.

## Telegram

Na serwerze bot odbiera komendy przez webhook: ustaw `TELEGRAM_WEBHOOK_URL=https://<backend>/api/telegram/webhook`, a backend sam zarejestruje go w Telegramie przy starcie. Dzięki temu kilka uruchomionych instancji (np. komputer i serwer) nie kłóci się już o ten sam bot. Bez `TELEGRAM_WEBHOOK_URL` alerty nadal są wysyłane, tylko komendy nie działają. `TELEGRAM_MODE=polling` służy wyłącznie do testów lokalnych i najlepiej z osobnym botem, bo usuwa webhook produkcyjny.

## Import ofert

Kraje, lotniska, częstotliwość i wstrzymanie importu zmienisz w aplikacji: **Ustawienia → Co sprawdzamy** (zapisuje się w bazie, w tabeli `app_settings`, i działa od razu, bez restartu). Tam jest też przycisk „Importuj teraz”, stan danych i „Przelicz oceny okazji”. Dopóki nic tam nie zapiszesz, obowiązują wartości z `.env` opisane niżej.

Scheduler co `IMPORT_INTERVAL_MINUTES` pobiera z każdego biura wszystkie kraje z `IMPORT_COUNTRIES` (domyślnie Hiszpania, Grecja, Turcja, Egipt, Bułgaria, Chorwacja, Cypr, Tunezja, Albania) oraz kraje z aktywnych profili alertów. `IMPORT_DEPARTURE_CITIES` (np. `Warszawa,Katowice`) jest przekazywane do importerów (same importery jeszcze tego filtra nie obsługują). Import jednego kraju nie oznacza już ofert z innych krajów jako niedostępnych.

## Okazje i alerty

Każda oferta dostaje **Deal Score** (0–100, 50 = typowa cena): cena za osobę za noc porównana z medianą podobnych ofert (ten sam kraj lub region, wyżywienie, liczba osób, standard ±0,5★, długość ±3 noce, wylot ±3 tygodnie) plus historia ceny tej oferty. Przy mniej niż 4 podobnych ofertach nie ma oceny („Za mało danych”). Wynik i uzasadnienie są w `deal_score` i `deal_details` każdej oferty.

Endpointy:

- `GET /api/deals/top` — najlepsze okazje teraz (jedna na hotel i termin).
- `GET /api/deals/last-minute?days=14&departure_city=Katowice` — najlepsze wyloty w najbliższych dniach.
- `GET /api/deals/best-time?country=Grecja&month=7` — czy dany kierunek zwykle tanieje bliżej wylotu.
- `GET /api/deals/offer/{id}` — dlaczego oferta jest (albo nie jest) okazją.
- `GET/POST/DELETE /api/watchlist[/{id}]` — obserwowane oferty (ta sama lista co przycisk „Obserwuj” w Telegramie).
- `POST /api/deals/rescore` — przelicz wszystko od nowa (robi się też samo po starcie).

Alerty na Telegramie idą tylko dla ofert, które przejdą walidację (link, sensowna cena, zgodne daty, potwierdzenie w ostatnim imporcie, a podejrzanie duży spadek ceny musi się powtórzyć w kolejnym imporcie). Obserwowana oferta: wiadomość, gdy stanieje o co najmniej 2% i 30 zł/os. Zapisane wyszukiwanie (profil): wiadomość raz, gdy pojawi się okazja (domyślnie od „Dobra cena”), potem tylko przy dalszym spadku o 3% i 50 zł/os. Ten sam hotel i termin z różnych lotnisk to jedna wiadomość, a na jedno wyszukiwanie przychodzi najwyżej 5 wiadomości na import. Komenda `/lastminute` w bocie pokazuje radar last minute. Wszystkie te progi (procenty, kwoty, próg „dobra cena” i „super okazja”, limit wiadomości) zmienisz w **Ustawienia → Powiadomienia**. Endpointy ustawień: `GET/PUT /api/settings/import`, `GET/PUT /api/settings/alerts`, `GET /api/settings/status`, `POST /api/settings/import/run`.

## Pogoda, koszty, opinie i porównanie ofert

- `GET /api/offers/{id}/weather` – temperatura powietrza i morza, słońce i deszcz w terminie oferty. Dla wyjazdów za więcej niż ~2 tygodnie to średnie z tych samych dni z ostatnich 5 lat (morze: 3 lat) z Open-Meteo, bliżej wylotu prawdziwa prognoza. Wynik mówi, co to jest (`source`: `climate`/`forecast`/`mixed`). Współrzędne kierunku: wbudowana tabela kurortów, potem geokodowanie Open-Meteo, na końcu główny kurort kraju (`precision: country_fallback`). Złe współrzędne poprawisz przez `PUT /api/weather/locations/{key}`.
- `GET /api/offers/{id}/trip-cost` – cena pakietu plus dojazd na lotnisko, parking, bagaż, napiwki, wiza do Egiptu (30 USD/os., darmowa pieczątka „Sinai only” w Sharm do 14 dni) i opłata klimatyczna w Grecji (wg gwiazdek i sezonu). Kursy EUR/USD z NBP. Swoje założenia ustawiasz w `GET/PUT /api/trip-cost/settings` (koszty per lotnisko wylotu, napiwki per kraj itd.).
- `GET /api/offers/{id}/reviews` – oceny gości ze wszystkich biur, które sprzedają ten hotel, zebrane w plusy i minusy. Tylko prawdziwe dane: ogólne oceny i liczba opinii z każdego biura oraz oceny kategorii (pokoje, jedzenie, plaża…) z ITAKI.
- `GET /api/compare?ids=A&ids=B[&ids=C]` – 2–4 oferty obok siebie z powyższymi danymi i zwycięzcą każdej kategorii (`best`).

Open-Meteo i NBP są darmowe i nie wymagają klucza. Średnie klimatyczne są liczone raz na miejsce i trzymane w bazie przez rok.

## AI Trip Planner

`POST /api/planner` z `{"query": "tydzień, ciepło, plaża, do 4000 zł", "limit": 5}` zwraca prawdziwe oferty z bazy z uzasadnieniem.

1. Gemini (albo proste reguły, gdy nie ma klucza) zamienia życzenie na filtry: kraje, termin, noce, budżet, osoby, wyżywienie, gwiazdki, „ciepło”. Backend sprawdza każde pole i odrzuca kraje, wyżywienia i liczby spoza bazy.
2. Backend sam wybiera oferty z bazy: tylko dostępne, z przyszłym wylotem. Ranking to 60% „okazja” (cena za noc w porównaniu z medianą podobnych ofert: kraj, wyżywienie, gwiazdki, wylot ±30 dni) i 40% ocena hotelu. Z jednego hotelu bierze jedną ofertę. Gdy nic nie pasuje, luzuje kryteria krok po kroku (termin ±7 dni, noce ±2, ocena, budżet +15%, lotnisko, wyżywienie) i zwraca, co poluzował.
3. Gemini dostaje tylko policzone fakty wybranych ofert i pisze uzasadnienie. Tekst z kwotą, której nie ma w faktach, jest odrzucany i zastępowany szablonem.

„Ciepło” to orientacyjna średnia temperatura maksymalna kierunku w danym miesiącu (`app/planner/climate.py`), nie prognoza.

Klucz ustawiasz w `backend/.env`: `GEMINI_API_KEY=...` (z https://aistudio.google.com/apikey), opcjonalnie `GEMINI_MODEL`. Bez klucza planer działa na regułach. `GET /api/planner/status` mówi, czy Gemini jest skonfigurowany.

## Cały stack w Dockerze (najprościej, na własnym komputerze)

1. Skopiuj `backend/.env.example` do `backend/.env`. Domyślnie jest tam `AUTH_DISABLED=true`, więc aplikacja działa bez hasła. Tu też wpiszesz token bota Telegram i ewentualnie `TELEGRAM_MODE=polling`, jeśli bot ma działać tylko na tym komputerze.
2. Raz uruchom:

   ```powershell
   docker compose -f .\docker-compose.prod.yml up -d --build
   ```

3. Otwórz `http://localhost:3000`.

Wszystkie kontenery mają `restart: unless-stopped`, więc gdy Docker Desktop startuje razem z Windowsem, aplikacja wstaje sama. Nie trzeba niczego odpalać ponownie. Jeśli zatrzymasz ją ręcznie (`docker compose -f .\docker-compose.prod.yml stop`), zostanie wyłączona do następnego `up -d`. Po zmianach w kodzie uruchom ponownie polecenie z punktu 2.

## Na telefonie

Aplikacja ma układ na telefon (dolny pasek) i na komputer (boczne menu, filtry obok wyników, siatka ofert). Przełącza się sama od szerokości okna 1024 px.

**W domu (ta sama sieć Wi-Fi):**

1. Na komputerze uruchom `scripts\telefon.ps1` (prawy przycisk → „Uruchom w programie PowerShell”). Skrypt raz doda regułę zapory dla portu 3000 (zapyta o uprawnienia administratora) i wypisze adres w stylu `http://192.168.1.23:3000`.
2. Otwórz ten adres w przeglądarce telefonu.
3. Dodaj stronę do ekranu głównego: Android (Chrome) menu ⋮ → „Dodaj do ekranu głównego”, iPhone (Safari) Udostępnij → „Do ekranu początkowego”. Otwiera się wtedy jak zwykła aplikacja, na pełnym ekranie.

Jeśli telefon nie może się połączyć: sprawdź, czy Windows traktuje Wi-Fi jako sieć prywatną (Ustawienia → Sieć i Internet → Wi-Fi → Sieć prywatna), i czy kontenery działają (`docker compose -f .\docker-compose.prod.yml ps`).

**Poza domem (bez wystawiania do internetu):** zainstaluj darmowy [Tailscale](https://tailscale.com/download) na komputerze i telefonie, zaloguj się tym samym kontem i otwórz na telefonie `http://<nazwa-komputera>:3000` (nazwę pokazuje aplikacja Tailscale). Ruch idzie szyfrowanym tunelem tylko między Twoimi urządzeniami, więc nadal nie trzeba hasła. Komputer musi być włączony. Gdy aplikacja ma działać bez włączonego komputera, potrzebny jest hosting (plan w notatkach projektu).

Backend jest wystawiony tylko na `127.0.0.1:8000`. Frontend na porcie 3000 jest widoczny w sieci domowej (np. z telefonu), a przy `AUTH_DISABLED=true` nie wymaga hasła. Przed wystawieniem aplikacji do internetu ustaw `APP_PASSWORD` i usuń `AUTH_DISABLED`.

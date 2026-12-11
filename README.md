# HolidaysHunter

Najwygodniej uruchamiać projekt w trybie developerskim w 3 krokach:

1. Postgres:
   ```powershell
   docker compose up -d postgres
   ```
2. Backend (najpierw skopiuj `backend/.env.example` do `backend/.env` i ustaw `APP_PASSWORD`):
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
- Ciągle przekierowuje na `/login`: sprawdź `APP_PASSWORD` w `backend/.env`, a lokalnie po http ustaw `AUTH_COOKIE_SECURE=false`.

## Logowanie

Aplikacja ma jednego użytkownika i jedno hasło (`APP_PASSWORD`). Po zalogowaniu przeglądarka dostaje ciasteczko sesji ważne 30 dni. Zmiana hasła wylogowuje wszystkie sesje. Do skryptów można ustawić `API_TOKEN` i wysyłać `Authorization: Bearer <API_TOKEN>`. Usuwanie wszystkich ofert wymaga dodatkowo `?confirm=USUN-WSZYSTKO`.

## Telegram

Na serwerze bot odbiera komendy przez webhook: ustaw `TELEGRAM_WEBHOOK_URL=https://<backend>/api/telegram/webhook`, a backend sam zarejestruje go w Telegramie przy starcie. Dzięki temu kilka uruchomionych instancji (np. komputer i serwer) nie kłóci się już o ten sam bot. Bez `TELEGRAM_WEBHOOK_URL` alerty nadal są wysyłane, tylko komendy nie działają. `TELEGRAM_MODE=polling` służy wyłącznie do testów lokalnych i najlepiej z osobnym botem, bo usuwa webhook produkcyjny.

## Import ofert

Scheduler co `IMPORT_INTERVAL_MINUTES` pobiera z każdego biura wszystkie kraje z `IMPORT_COUNTRIES` (domyślnie Hiszpania, Grecja, Turcja, Egipt, Bułgaria, Chorwacja, Cypr, Tunezja, Albania) oraz kraje z aktywnych profili alertów. `IMPORT_DEPARTURE_CITIES` (np. `Warszawa,Katowice`) jest przekazywane do importerów (same importery jeszcze tego filtra nie obsługują). Import jednego kraju nie oznacza już ofert z innych krajów jako niedostępnych.

## Pogoda, koszty, opinie i porównanie ofert

- `GET /api/offers/{id}/weather` – temperatura powietrza i morza, słońce i deszcz w terminie oferty. Dla wyjazdów za więcej niż ~2 tygodnie to średnie z tych samych dni z ostatnich 5 lat (morze: 3 lat) z Open-Meteo, bliżej wylotu prawdziwa prognoza. Wynik mówi, co to jest (`source`: `climate`/`forecast`/`mixed`). Współrzędne kierunku: wbudowana tabela kurortów, potem geokodowanie Open-Meteo, na końcu główny kurort kraju (`precision: country_fallback`). Złe współrzędne poprawisz przez `PUT /api/weather/locations/{key}`.
- `GET /api/offers/{id}/trip-cost` – cena pakietu plus dojazd na lotnisko, parking, bagaż, napiwki, wiza do Egiptu (30 USD/os., darmowa pieczątka „Sinai only” w Sharm do 14 dni) i opłata klimatyczna w Grecji (wg gwiazdek i sezonu). Kursy EUR/USD z NBP. Swoje założenia ustawiasz w `GET/PUT /api/trip-cost/settings` (koszty per lotnisko wylotu, napiwki per kraj itd.).
- `GET /api/offers/{id}/reviews` – oceny gości ze wszystkich biur, które sprzedają ten hotel, zebrane w plusy i minusy. Tylko prawdziwe dane: ogólne oceny i liczba opinii z każdego biura oraz oceny kategorii (pokoje, jedzenie, plaża…) z ITAKI.
- `GET /api/compare?ids=A&ids=B[&ids=C]` – 2–4 oferty obok siebie z powyższymi danymi i zwycięzcą każdej kategorii (`best`).

Open-Meteo i NBP są darmowe i nie wymagają klucza. Średnie klimatyczne są liczone raz na miejsce i trzymane w bazie przez rok.

## Cały stack w Dockerze

Jeśli chcesz odpalić wszystko w kontenerach:

```powershell
docker compose -f .\docker-compose.prod.yml up --build
```

To uruchomi Postgresa, backend i frontend razem.

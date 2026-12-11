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

Scheduler co `IMPORT_INTERVAL_MINUTES` pobiera z każdego biura wszystkie kraje z `IMPORT_COUNTRIES` (domyślnie Hiszpania, Grecja, Turcja, Egipt, Bułgaria, Chorwacja, Cypr, Tunezja, Albania) oraz kraje z aktywnych profili alertów. `IMPORT_DEPARTURE_CITIES` (np. `Warszawa,Katowice`) jest przekazywane do importerów (same importery jeszcze tego filtra nie obsługują). Import jednego kraju nie oznacza już ofert z innych krajów jako niedostępnych.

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

Backend jest wystawiony tylko na `127.0.0.1:8000`. Frontend na porcie 3000 jest widoczny w sieci domowej (np. z telefonu), a przy `AUTH_DISABLED=true` nie wymaga hasła. Przed wystawieniem aplikacji do internetu ustaw `APP_PASSWORD` i usuń `AUTH_DISABLED`.

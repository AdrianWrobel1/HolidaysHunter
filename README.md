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

## Okazje i alerty

Każda oferta dostaje **Deal Score** (0–100, 50 = typowa cena): cena za osobę za noc porównana z medianą podobnych ofert (ten sam kraj lub region, wyżywienie, liczba osób, standard ±0,5★, długość ±3 noce, wylot ±3 tygodnie) plus historia ceny tej oferty. Przy mniej niż 4 podobnych ofertach nie ma oceny („Za mało danych”). Wynik i uzasadnienie są w `deal_score` i `deal_details` każdej oferty.

Endpointy:

- `GET /api/deals/top` — najlepsze okazje teraz (jedna na hotel i termin).
- `GET /api/deals/last-minute?days=14&departure_city=Katowice` — najlepsze wyloty w najbliższych dniach.
- `GET /api/deals/best-time?country=Grecja&month=7` — czy dany kierunek zwykle tanieje bliżej wylotu.
- `GET /api/deals/offer/{id}` — dlaczego oferta jest (albo nie jest) okazją.
- `GET/POST/DELETE /api/watchlist[/{id}]` — obserwowane oferty (ta sama lista co przycisk „Obserwuj” w Telegramie).
- `POST /api/deals/rescore` — przelicz wszystko od nowa (robi się też samo po starcie).

Alerty na Telegramie idą tylko dla ofert, które przejdą walidację (link, sensowna cena, zgodne daty, potwierdzenie w ostatnim imporcie, a podejrzanie duży spadek ceny musi się powtórzyć w kolejnym imporcie). Obserwowana oferta: wiadomość, gdy stanieje o co najmniej 2% i 30 zł/os. Zapisane wyszukiwanie (profil): wiadomość raz, gdy pojawi się okazja (domyślnie od „Dobra cena”), potem tylko przy dalszym spadku o 3% i 50 zł/os. Ten sam hotel i termin z różnych lotnisk to jedna wiadomość, a na jedno wyszukiwanie przychodzi najwyżej 5 wiadomości na import. Komenda `/lastminute` w bocie pokazuje radar last minute.

## Cały stack w Dockerze

Jeśli chcesz odpalić wszystko w kontenerach:

```powershell
docker compose -f .\docker-compose.prod.yml up --build
```

To uruchomi Postgresa, backend i frontend razem.

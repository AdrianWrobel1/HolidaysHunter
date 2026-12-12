# HolidaysHunter na telefonie

Aplikacja dalej działa na Twoim komputerze. Telefon łączy się z nią przez **Tailscale**:
darmową, prywatną sieć tylko Twoich urządzeń. Działa w domu i poza domem (LTE, inne Wi‑Fi),
z kłódką HTTPS, więc aplikację da się zainstalować jak zwykłą apkę. Nikt spoza Twojego
konta Tailscale jej nie zobaczy, dlatego hasło do aplikacji nie jest potrzebne.

Warunek: komputer musi być włączony (nie uśpiony), a Docker uruchomiony.

## Raz, na komputerze (ok. 5 minut)

1. Zainstaluj Tailscale dla Windows: https://tailscale.com/download/windows
   i zaloguj się (np. kontem Google). Zajmuje ok. 100 MB.
2. Uruchom aplikację jak zwykle (w folderze projektu, w PowerShellu):
   ```powershell
   docker compose -f docker-compose.prod.yml up -d --build
   ```
3. W PowerShellu wpisz:
   ```powershell
   tailscale serve --bg 3000
   ```
   Przy pierwszym razie Tailscale może pokazać link z prośbą o włączenie HTTPS
   ("Enable HTTPS"). Otwórz go, kliknij zgodę i wpisz komendę jeszcze raz.
   Na końcu zobaczysz adres w stylu:
   `https://desktop-mesqhgp.cos-tam.ts.net/` — to jest adres aplikacji.
   Komenda zostaje zapamiętana, także po restarcie komputera.

## Raz, na telefonie

1. Zainstaluj aplikację **Tailscale** (Google Play / App Store) i zaloguj się
   **tym samym kontem** co na komputerze. Włącz przełącznik (VPN).
2. Otwórz w przeglądarce adres z kroku 3 (`https://...ts.net`).
3. Zainstaluj jako aplikację:
   - **Android (Chrome):** menu ⋮ → „Zainstaluj aplikację” / „Dodaj do ekranu głównego”.
   - **iPhone (Safari):** przycisk Udostępnij → „Do ekranu początkowego”.

Gotowe. Ikona HolidaysHunter będzie na ekranie telefonu.

## Gdy nie działa

- **Strona się nie otwiera na telefonie:** sprawdź, czy w apce Tailscale na telefonie
  przełącznik jest włączony, a komputer jest włączony i widoczny w apce jako „Connected”.
- **Sprawdź na komputerze:** `tailscale serve status` powinno pokazać
  `https://...ts.net` → `http://127.0.0.1:3000`. Jeśli pusto, wpisz znów `tailscale serve --bg 3000`.
- **Na komputerze działa http://localhost:3000?** Jeśli nie, problem jest w Dockerze, nie w telefonie.
- **Wyłączyć dostęp z telefonu:** `tailscale serve reset`.

## Dlaczego nie zwykłe Wi‑Fi (http://192.168...:3000)?

Bez HTTPS telefon nie pozwoli zainstalować aplikacji, działałoby to tylko w domu,
a każdy w tej samej sieci miałby dostęp bez hasła. Dlatego frontend nasłuchuje teraz
tylko na tym komputerze (`127.0.0.1:3000`), a do telefonu trafia wyłącznie przez Tailscale.

Jeśli kiedyś aplikacja ma działać bez włączonego komputera, trzeba ją przenieść na serwer
w chmurze i ustawić `APP_PASSWORD` w `backend/.env`.

# Profile wyszukiwania („dla kogo szukam”)

Aplikacja może szukać dla kilku osób naraz, np. „Ja”, „Rodzice”, „Kasia z dziećmi”.
Każdy profil ma własne:

- preferencje z kreatora i strony Profil: skład i wiek dzieci (ceny rodzinne), lotniska,
  budżet, kraje, pogodę, godziny lotów;
- czarną listę i obserwowane hotele;
- zapisane wyszukiwania (`travel_profiles.search_profile_id`, migracja `013_search_profiles`);
- opcjonalnie własny czat Telegrama (puste = główny `TELEGRAM_CHAT_ID`).

## Jak to działa

- Lista profili: `app_settings["search_profiles"]`. Główny profil ma id `main` i używa starych
  kluczy (`user_preferences`, `blacklist`, `watched_hotels`), więc istniejące dane zostają.
  Pozostałe: `user_preferences@<id>` itd. (`app/core/search_profile.py`).
- Aktywny profil przeglądarki to ciasteczko `hh_profile` (ustawia je
  `POST /api/search-profiles/{id}/activate`). `ProfileMiddleware` wpisuje go do kontekstu
  zapytania, więc wszystkie dotychczasowe endpointy działają na danych tego profilu.
- API: `GET/POST /api/search-profiles`, `PATCH/DELETE /api/search-profiles/{id}`.
  Usunięcie profilu kasuje jego ustawienia i zapisane wyszukiwania. Głównego nie da się usunąć.
- Import: dla każdego składu innego niż 2 dorosłych (ze wszystkich profili, bez powtórzeń)
  ITAKA, Rainbow i TUI dostają osobny import z datami urodzenia dzieci.

## Alerty Telegram

- Zapisane wyszukiwanie dostaje tylko oferty z ceną dla składu swojego profilu (chyba że samo
  ustawia liczbę dorosłych/dzieci) i nigdy nic z czarnej listy tego profilu.
- Obserwowane hotele: wiadomość, gdy najtańsza cena spadnie poniżej progu („daj znać poniżej”),
  a bez progu, gdy spadnie o próg z Ustawień względem ostatniej ceny, o której pisaliśmy;
  osobno „znów dostępny”, gdy wyprzedany hotel wraca.
- Obserwowane oferty należą do głównego profilu (jego czarna lista, jego czat).
- Przy więcej niż jednym profilu wiadomość ma linię „👤 Dla: …”.

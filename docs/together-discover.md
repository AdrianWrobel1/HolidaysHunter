# Wybierzmy razem i Odkrywaj

## Wybierzmy razem (`/wspolnie`, gość: `/glosuj/<token>`)

- Plan = kilka ofert (max 20) + link. Link zawiera 128-bitowy token; gość nie loguje się,
  wpisuje imię i dostaje losowy klucz (localStorage, nagłówek `X-Voter-Key`).
- Publiczne API tylko pod `/api/public/together/<token>` (`PUBLIC_PREFIXES` w `app/core/auth.py`),
  zapisy z limitem 200 / 10 min na klienta i plan. „Nowy link” unieważnia stary.
- Głos: ❤️ +2, 👍 +1, 👎 −1. Ranking: bez „nie” > więcej punktów > więcej ❤️ > niższa cena;
  niedostępne na końcu. Wspólny faworyt = najlepsza oferta, gdy wszyscy głosujący ją ocenili i nikt
  nie jest przeciw (`app/together/results.py`).
- Gość widzi cudze głosy dopiero po swoim głosie; karty w kolejności właściciela, nie rankingu.
- Ceny są na żywo z oferty (zmiana od dodania), snapshot zostaje, gdy oferta zniknie.
- Telegram: wiadomość do właściciela, gdy gość oceni wszystkie oferty (raz na liczbę ofert).
- `PUBLIC_APP_URL` w `backend/.env` (np. adres Tailscale Funnel) buduje link; bez niego link
  bierze adres przeglądarki, a ekran ostrzega, gdy to localhost / sieć domowa.

## Odkrywaj (`/odkrywaj`)

- Kolejka: świeże, zwalidowane oferty z lotnisk, budżetu, terminu i składu z profilu
  („Zaskocz mnie” ignoruje kraje/wyżywienie/standard; „Moje kierunki” je stosuje), bez czarnej
  listy, jedna na hotel, bez już ocenionych; hotel odrzucony nie wraca przez 30 dni.
- Model gustu (`app/discover/taste.py`): wagi log-odds polubień per kraj, region, wyżywienie,
  gwiazdki, półka cenowa, długość, opinie, miesiąc (❤️ liczy się podwójnie, prior 2).
  Kolejność = 40% wartość (−% vs zwykła cena) + 15% opinie + 45% gust (waga gustu rośnie do 25 ocen).
  Co 4. karta to okazja z kraju jeszcze nieocenionego. Max 2 karty z jednego kraju na partię.
- ❤️ (w górę) dodaje do Obserwowanych; cofnięcie zdejmuje. Oceny osobno dla każdego profilu.
- Migracja `015_together_swipes`.

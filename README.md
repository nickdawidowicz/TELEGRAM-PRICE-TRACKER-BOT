# Bot do śledzenia cen na Telegramie

Pierwsza wersja obsługuje demonstracyjny sklep [Books to Scrape](https://books.toscrape.com/).
Ceny i progi są w funtach brytyjskich (GBP). Ceny w tym sklepie są przykładowe.

## Uruchomienie

Użyj Pythona 3.10 lub nowszego. Utwórz bota przez [@BotFather](https://t.me/BotFather)
poleceniem `/newbot`. Następnie w katalogu projektu uruchom:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
read -rsp 'Token bota: ' TELEGRAM_BOT_TOKEN
export TELEGRAM_BOT_TOKEN
printf '\n'
python bot.py
```

Otwórz prywatny czat z botem i wyślij `/start`. Przykładowe komendy:

```text
/sledz https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html 52
/sledzone
/przestan 1
```

Możesz wpisać próg jako `52`, `51,78` lub `51.78`. Numer do `/przestan`
znajdziesz na liście `/sledzone`.

Bot sprawdza cenę przy dodawaniu produktu, po uruchomieniu programu i potem co
3 godziny, dopóki proces działa. Każdy udany odczyt trafia do tabeli
`price_history` z czasem UTC. Nieudany odczyt pozostawia ostatnią znaną cenę
na liście, a szczegóły błędu trafiają do logu. Baza domyślnie znajduje się w
`prices.sqlite3`. Lokalizację możesz zmienić przez `PRICE_BOT_DB`. Uruchamiaj
jedną instancję bota na bazę. Zakończenie śledzenia zachowuje historię.

Bot wysyła jeden alert na okres śledzenia, gdy odczyta cenę ściśle niższą od
progu. Może to nastąpić już przy dodawaniu produktu. Stan alertu przetrwa
restart. Po ponownym dodaniu produktu rozpoczyna się nowy okres śledzenia.
Jeśli Telegram nie potwierdzi wysyłki, bot ponowi próbę przy kolejnym udanym
odczycie poniżej progu. Przy utracie potwierdzenia po dostarczeniu wiadomości
może pojawić się powtórka.

## Jak znaleźć cenę w HTML-u

1. Otwórz [przykładowy produkt](https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html),
   kliknij cenę prawym przyciskiem i wybierz **Zbadaj**.
2. W panelu **Elements** znajdziesz element podobny do
   `<p class="price_color">£51.77</p>` wewnątrz sekcji z klasą `product_main`.
   Wyszukaj w tym panelu selektor `.product_main .price_color` i sprawdź, czy
   wskazuje główną cenę produktu.
3. Otwórz **Wyświetl źródło strony** (Ctrl+U) i wyszukaj `price_color` lub
   wyświetloną kwotę. Możesz też sprawdzić odpowiedź głównego dokumentu w
   **Network → Doc → Response**. To ten HTML odczytuje `requests`.
   Selektor używany przez Beautiful Soup znajdziesz jako `PRICE_SELECTOR`
   w `prices.py`.

### Gdy cena pojawia się po uruchomieniu JavaScriptu

Najpierw sprawdź źródło pod kątem `application/ld+json` i danych
`offers.price`. Jeśli tam jest aktualna cena, odczytaj ją z JSON-u
osadzonego w HTML-u. Jeśli w źródle jej brakuje, przeładuj stronę z otwartym
**Network → Fetch/XHR** i sprawdź odpowiedzi. Jeśli sklep udostępnia publiczne
API z ceną, użyj go zgodnie z zasadami sklepu. W innym przypadku możesz
zastosować Playwright do wyrenderowania strony i poczekać na element ceny.
`requests` pobiera odpowiedź HTTP, a Beautiful Soup analizuje jej treść,
więc sam JavaScript nie jest przez nie wykonywany.

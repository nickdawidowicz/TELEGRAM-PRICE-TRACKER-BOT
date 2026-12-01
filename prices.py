"""Odczyt cen produktów Books to Scrape. Kwoty są w pensach."""
import re
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup

SHOP = "books.toscrape.com"
PRICE_SELECTOR = ".product_main .price_color"
USER_AGENT = "PriceWatchBot/1.0"


class PriceError(Exception):
    """Przewidywalny błąd pobierania lub odczytu ceny."""


def parse_amount(value: str) -> int:
    match = re.fullmatch(r"([0-9]{1,9})(?:[.,]([0-9]{1,2}))?", value.strip())
    if not match:
        raise ValueError("Podaj liczbę z maksymalnie dwoma miejscami po przecinku.")
    pounds, pennies = match.groups()
    return int(pounds) * 100 + int((pennies or "").ljust(2, "0"))


def money(pennies: int) -> str:
    return f"{pennies // 100},{pennies % 100:02d} GBP"


def product_url(value: str) -> str:
    try:
        parts = urlsplit(value)
    except ValueError as exc:
        raise PriceError("Nieprawidłowy adres produktu.") from exc
    if (
        parts.scheme != "https"
        or parts.netloc.lower() != SHOP
        or not re.fullmatch(r"/catalogue/[a-z0-9_-]{1,250}/index\.html", parts.path)
    ):
        raise PriceError("Podaj link HTTPS do produktu z books.toscrape.com.")
    return f"https://{SHOP}{parts.path}"


def parse_price(html: bytes) -> int:
    document = BeautifulSoup(html, "html.parser")
    element = document.select_one(PRICE_SELECTOR)
    if element is None:
        raise PriceError("Brak elementu ceny. Struktura strony mogła się zmienić.")
    value = element.get_text(strip=True)
    try:
        if not value.startswith("£"):
            raise ValueError
        return parse_amount(value[1:])
    except ValueError as exc:
        raise PriceError("Cena nie jest poprawną liczbą w GBP.") from exc


def fetch_price(url: str) -> int:
    try:
        with requests.get(
            product_url(url), headers={"User-Agent": USER_AGENT},
            timeout=(5, 10), allow_redirects=False,
        ) as response:
            if response.status_code != 200:
                raise PriceError(f"Sklep zwrócił HTTP {response.status_code}.")
            return parse_price(response.content)
    except requests.RequestException as exc:
        raise PriceError("Sklep nie odpowiada lub połączenie zostało przerwane.") from exc

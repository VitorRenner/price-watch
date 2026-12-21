import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from price_watch.models import Product

# A number: integer, with or without thousands separators, and up to 2 decimals.
NUMBER = re.compile(
    r"(?P<int>[1-9]\d{0,2}(?:(?P<sep>[.,])\d{3})(?:(?P=sep)\d{3})*|\d+)"
    r"(?:(?!(?P=sep))[.,](?P<dec>\d{1,2}))?"
)


def to_cents(text: str) -> int:
    """Convert a price string like "£51.77" or "R$ 1.234,56" to integer cents."""
    found = re.findall(r"\d[\d.,]*", text)
    match = NUMBER.fullmatch(found[0]) if len(found) == 1 else None
    # ".99" would be read as 99 units and "-5" would lose its sign: refuse both.
    if match is None or "-" in text or re.search(r"(?<![^\W_])[.,]\d", text):
        raise ValueError(f"invalid price: {text!r}")
    units = int(match["int"].replace(".", "").replace(",", ""))
    cents = int((match["dec"] or "").ljust(2, "0"))
    return units * 100 + cents


def parse_listing(html: str, page_url: str) -> tuple[list[Product], str | None]:
    """Parse a catalog listing page into products and the next page URL (None on the last page)."""
    doc = BeautifulSoup(html, "html.parser")
    products: list[Product] = []

    for card in doc.select("article.product_pod"):
        link = card.select_one("h3 a")
        price = card.select_one("p.price_color")
        stock = card.select_one("p.availability")
        if link is None or price is None or stock is None:
            raise ValueError(f"unexpected page layout: incomplete product card on {page_url}")
        href, title = link.get("href"), link.get("title")
        if not href or not title or "/" not in href:
            raise ValueError(f"unexpected page layout: bad product link on {page_url}")
        price_text = price.get_text(strip=True)
        availability = stock.get_text(strip=True)

        products.append(
            Product(
                id=href.split("/")[-2],
                title=title,
                url=urljoin(page_url, href),
                price_cents=to_cents(price_text),
                in_stock="In stock" in availability,
            )
        )

    next_link = doc.select_one("li.next a")
    if next_link and not next_link.get("href"):
        raise ValueError(f"unexpected page layout: next link without href on {page_url}")
    next_url = urljoin(page_url, next_link["href"]) if next_link else None
    return products, next_url
from decimal import Decimal, InvalidOperation
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from price_watch.models import Product


def to_cents(text: str) -> int:
    """Convert a price string like "£51.77" to integer cents (5177)."""
    cleaned = "".join(c for c in text if c.isdigit() or c == ".")
    if not cleaned:
        raise ValueError(f"invalid price: {text!r}")
    try:
        value = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"invalid price: {text!r}") from exc
    return int(value * 100)


def parse_listing(html: str, page_url: str) -> tuple[list[Product], str | None]:
    """Parse a catalog listing page into products and the next page URL (None on the last page)."""
    doc = BeautifulSoup(html, "html.parser")
    products: list[Product] = []

    for card in doc.select("article.product_pod"):
        link = card.select_one("h3 a")
        href = link["href"]
        price_text = card.select_one("p.price_color").get_text(strip=True)
        availability = card.select_one("p.availability").get_text(strip=True)

        products.append(
            Product(
                id=href.split("/")[-2],
                title=link["title"],
                url=urljoin(page_url, href),
                price_cents=to_cents(price_text),
                in_stock="In stock" in availability,
            )
        )

    next_link = doc.select_one("li.next a")
    next_url = urljoin(page_url, next_link["href"]) if next_link else None
    return products, next_url
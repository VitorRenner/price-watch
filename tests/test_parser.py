from pathlib import Path

import pytest

from price_watch.parser import parse_listing, to_cents

PAGE_URL = "https://books.toscrape.com/catalogue/page-1.html"
FIXTURE = Path(__file__).parent / "fixtures" / "catalogue_page_1.html"


def load_fixture() -> str:
    return FIXTURE.read_text(encoding="utf-8")


# ---------- parse_listing ----------

def test_page_has_20_products():
    products, _ = parse_listing(load_fixture(), PAGE_URL)
    assert len(products) == 20


def test_first_product_is_complete():
    products, _ = parse_listing(load_fixture(), PAGE_URL)
    p = products[0]
    assert p.title == "A Light in the Attic"  # full title, not the truncated "..." text
    assert p.url == "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"
    assert p.id == "a-light-in-the-attic_1000"
    assert p.price_cents == 5177
    assert p.in_stock is True


def test_finds_next_page():
    _, next_url = parse_listing(load_fixture(), PAGE_URL)
    assert next_url == "https://books.toscrape.com/catalogue/page-2.html"


def test_last_page_has_no_next():
    html = "<html><body></body></html>"  # no li.next and no products
    products, next_url = parse_listing(html, PAGE_URL)
    assert products == []
    assert next_url is None


# ---------- to_cents ----------

def test_to_cents_converts_pounds():
    assert to_cents("£51.77") == 5177
    assert to_cents("£0.99") == 99
    assert to_cents("£10.00") == 1000


def test_to_cents_invalid_raises():
    with pytest.raises(ValueError):
        to_cents("abc")
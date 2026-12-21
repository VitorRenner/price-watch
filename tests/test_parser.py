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




@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("R$ 59,90", 5990),
        ("R$ 1.234,56", 123456),
        ("US$ 1,299.00", 129900),
        ("$1,234,567.8", 123456780),
        ("€ 12,50", 1250),
        ("R$ 1.234", 123400),
        ("£7", 700),
    ],
)
def test_to_cents_reads_each_format(text, cents):
    assert to_cents(text) == cents


@pytest.mark.parametrize(
    "text", ["", "$.99", "€,50", "-£5.00", "10x R$ 5,90", "£10 £8", "1.23.45", "0.999", "51.7700", "1,234,56"]
)
def test_to_cents_refuses_ambiguous_text(text):
    with pytest.raises(ValueError):
        to_cents(text)


def test_card_without_price_is_a_value_error():
    html = '<article class="product_pod"><h3><a href="a/b/c" title="x">x</a></h3></article>'
    with pytest.raises(ValueError, match="unexpected page layout"):
        parse_listing(html, PAGE_URL)


def test_next_link_without_href_is_a_value_error():
    with pytest.raises(ValueError, match="unexpected page layout"):
        parse_listing('<ul><li class="next"><a>next</a></li></ul>', PAGE_URL)

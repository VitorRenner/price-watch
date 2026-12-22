"""Generate a fictional grocery wholesaler whose prices and stock change from one day to the next.

The demo sandbox never changes, so this is what lets "diff" and the sheet show real results.
The same day always produces the same pages.

    python -m price_watch.fake_store --day 2 --out demo_site
    python -m price_watch.fake_store --day 60 --backfill 29 --db data/demo.db
"""

import argparse
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from price_watch.parser import parse_listing
from price_watch.storage import connect, finish_run, save_products, start_run

PRODUCTS = 40  # constant, so every run has the same scope
PER_PAGE = 20
# Absolute and fictional, so the sheet never shows links to the local server.
PRODUCT_URL = "https://store.example/product-{number}/index.html"

# (product, [(variant, base price in dollars)]). Generic names: no real brand is quoted.
LINES = [
    ("Long Grain Rice", [("25 lb", 26), ("50 lb", 42), ("100 lb", 79), ("200 lb", 149)]),
    ("Pinto Beans", [("20 lb", 27), ("50 lb", 52), ("100 lb", 96), ("200 lb", 185)]),
    ("All-Purpose Flour", [("50 lb", 28), ("100 lb", 52), ("200 lb", 98), ("500 lb", 235)]),
    ("Granulated Sugar", [("25 lb", 28), ("50 lb", 46), ("100 lb", 88), ("200 lb", 169)]),
    ("Vegetable Oil", [("6 x 48 oz", 34), ("4 x 1 gal", 48), ("6 x 1 gal", 69), ("12 x 1 gal", 132)]),
    ("Spaghetti", [("12 x 1 lb", 24), ("20 x 1 lb", 34), ("40 x 1 lb", 65), ("80 x 1 lb", 124)]),
    ("Ground Coffee", [("6 x 12 oz", 42), ("12 x 12 oz", 79), ("6 x 30 oz", 92), ("24 x 12 oz", 149)]),
    ("Tomato Sauce", [("24 x 15 oz", 27), ("48 x 8 oz", 32), ("6 x 105 oz", 36), ("48 x 15 oz", 52)]),
    ("Canned Corn", [("24 x 15 oz", 26), ("6 x 106 oz", 38), ("48 x 15 oz", 50), ("96 x 15 oz", 97)]),
    ("Canned Tuna", [("24 x 5 oz", 31), ("48 x 5 oz", 58), ("6 x 66 oz", 79), ("96 x 5 oz", 112)]),
    ("Shelf-Stable Milk", [("12 x 32 oz", 28), ("24 x 32 oz", 54), ("48 x 32 oz", 105), ("96 x 32 oz", 206)]),
    ("Orange Juice", [("24 x 10 oz", 27), ("8 x 64 oz", 34), ("48 x 10 oz", 52), ("16 x 64 oz", 66)]),
    ("Potato Chips", [("50 x 1 oz", 28), ("24 x 5 oz", 46), ("104 x 1 oz", 55), ("48 x 5 oz", 89)]),
    ("Corn Flakes", [("8 x 12 oz", 25), ("12 x 12 oz", 36), ("12 x 18 oz", 48), ("24 x 12 oz", 69)]),
    ("Table Salt", [("24 x 26 oz", 24), ("4 x 25 lb", 38), ("48 x 26 oz", 46), ("8 x 25 lb", 74)]),
    ("Dish Soap", [("12 x 19 oz", 29), ("4 x 1 gal", 44), ("24 x 19 oz", 56), ("8 x 1 gal", 85)]),
    ("Laundry Detergent", [("6 x 50 oz", 39), ("4 x 100 oz", 48), ("12 x 50 oz", 75), ("8 x 100 oz", 93)]),
    ("Bleach", [("6 x 1 gal", 26), ("12 x 1 gal", 49), ("24 x 1 gal", 94), ("48 x 1 gal", 182)]),
    ("Toilet Paper", [("48 rolls", 34), ("80 rolls", 52), ("96 rolls", 64), ("192 rolls", 122)]),
    ("Paper Towels", [("12 rolls", 26), ("24 rolls", 48), ("30 rolls", 57), ("60 rolls", 109)]),
]
# Variant by variant, so neighbours in the catalogue are different products.
CATALOG = [(f"{name} {v[i][0]}", v[i][1]) for i in range(4) for name, v in LINES]


def price_cents(number: int, day: int) -> int:
    """List price, revised every 20 days, with a promotion in 5 of every 20 days.

    7 and 20 share no factor, so any 40 neighbours hold every phase twice: there is
    always something going up and something going down.
    """
    phase = number * 7 + day
    revision = (number * 11 + (phase + 10) // 20 * 17) % 11 - 4  # -4% to +6%
    discount = 6 + (number * 13 + phase // 20 * 5) % 14 if phase % 20 < 5 else 0  # 6% to 19%
    base = CATALOG[number % len(CATALOG)][1]
    return base * (100 + revision) * (100 - discount) // 10_000 * 100 + 90  # ends in .90


def card(number: int, day: int) -> str:
    title = CATALOG[number % len(CATALOG)][0]
    dollars, cents = divmod(price_cents(number, day), 100)
    stock = "Out of stock" if (number * 3 + day) % 20 < 2 else "In stock"
    url = PRODUCT_URL.format(number=number % len(CATALOG))
    return (
        '<article class="product_pod">'
        f'<h3><a href="{url}" title="{title}">{title}</a></h3>'
        f'<p class="price_color">${dollars}.{cents:02d}</p>'
        f'<p class="availability">{stock}</p>'
        "</article>"
    )


def render_pages(day: int) -> dict[str, str]:
    """Return {file name: html}. Each day the oldest product leaves and a new one arrives."""
    numbers = range(day, day + PRODUCTS)
    chunks = [numbers[i : i + PER_PAGE] for i in range(0, PRODUCTS, PER_PAGE)]
    pages = {}
    for page, chunk in enumerate(chunks, start=1):
        cards = "\n".join(card(number, day) for number in chunk)
        if page < len(chunks):
            cards += f'\n<ul><li class="next"><a href="page-{page + 1}.html">next</a></li></ul>'
        pages[f"page-{page}.html"] = (
            '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
            f"<title>Demo Supplier</title></head>\n<body>\n<h1>Demo Supplier (fictional)</h1>\n"
            f"{cards}\n</body></html>\n"
        )
    return pages


def backfill(db_path: str, day: int, days: int, today: date) -> None:
    """Create a database with one run for each of the days before `day`, for a new demo.

    It refuses an existing file: simulated days must never mix with a collected history.
    """
    if Path(db_path).exists():
        raise FileExistsError(f"{db_path} already exists")
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    try:
        for ago in range(days, 0, -1):
            when = f"{today - timedelta(days=ago)}T09:17:00+00:00"
            pages = render_pages(day - ago)
            products = [p for html in pages.values() for p in parse_listing(html, PRODUCT_URL)[0]]
            run_id = start_run(conn, when)
            save_products(conn, run_id, products, when)
            finish_run(conn, run_id, "ok", len(pages), len(products), errors=0, now=when)
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate the demo store pages.")
    parser.add_argument("--day", type=int, default=1, help="which day of the store to build")
    parser.add_argument("--out", default="demo_site", help="output folder")
    parser.add_argument("--backfill", type=int, metavar="N",
                        help="instead of pages, create --db with the N days before --day")
    parser.add_argument("--db", default="data/demo.db", help="new database for --backfill")
    args = parser.parse_args(argv)
    if args.day < 1:
        print("error: --day must be at least 1", file=sys.stderr)
        return 2
    if args.backfill is not None:
        if not 1 <= args.backfill < args.day:
            print("error: --backfill must be at least 1 and less than --day", file=sys.stderr)
            return 2
        try:
            backfill(args.db, args.day, args.backfill, datetime.now(UTC).date())
        except FileExistsError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"{args.backfill} simulated days written to {args.db}")
        return 0

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, html in render_pages(args.day).items():
        (out / name).write_text(html, encoding="utf-8")
    print(f"day {args.day}: {PRODUCTS} products written to {out}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())

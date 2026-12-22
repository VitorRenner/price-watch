"""Generate a fictional wholesale supplier whose prices and stock change from one day to the next.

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
    ("Corrugated Boxes", [("25 pack", 29), ("50 pack", 52), ("100 pack", 96), ("250 pack", 219)]),
    ("Packing Tape", [("6 rolls", 24), ("12 rolls", 39), ("36 rolls", 99), ("72 rolls", 179)]),
    ("Stretch Wrap", [("1 roll", 26), ("4 rolls", 79), ("8 rolls", 149), ("16 rolls", 279)]),
    ("Nitrile Gloves", [("S case", 74), ("M case", 76), ("L case", 78), ("XL case", 82)]),
    ("Wood Screws", [("1 lb", 24), ("5 lb", 39), ("10 lb", 69), ("25 lb", 149)]),
    ("Hex Bolts", [("50 pack", 28), ("100 pack", 49), ("250 pack", 109), ("500 pack", 199)]),
    ("LED Tube Lights", [("4 pack", 34), ("10 pack", 75), ("25 pack", 169), ("50 pack", 319)]),
    ("Copper Wire", [("50 ft", 38), ("100 ft", 69), ("250 ft", 159), ("500 ft", 299)]),
    ("PVC Pipe", [("5 pack", 32), ("10 pack", 59), ("25 pack", 139), ("50 pack", 259)]),
    ("Safety Glasses", [("12 pack", 29), ("24 pack", 54), ("48 pack", 99), ("144 pack", 269)]),
    ("Hand Soap", [("1 gal", 24), ("4 gal", 72), ("5 gal", 86), ("15 gal", 229)]),
    ("Paper Towels", [("6 rolls", 28), ("12 rolls", 49), ("24 rolls", 89), ("48 rolls", 165)]),
    ("Trash Bags", [("100 count", 27), ("250 count", 52), ("500 count", 94), ("1000 count", 175)]),
    ("Pallet Labels", [("500 count", 25), ("1000 count", 42), ("2500 count", 89), ("5000 count", 159)]),
    ("Storage Bins", [("Small", 34), ("Medium", 48), ("Large", 69), ("Extra Large", 98)]),
    ("Cable Ties", [("100 pack", 24), ("500 pack", 45), ("1000 pack", 79), ("5000 pack", 289)]),
    ("Degreaser", [("1 gal", 26), ("4 gal", 88), ("5 gal", 105), ("55 gal", 749)]),
    ("Work Gloves", [("6 pairs", 27), ("12 pairs", 48), ("36 pairs", 129), ("72 pairs", 239)]),
    ("Steel Shelving", [("3 tier", 79), ("4 tier", 109), ("5 tier", 149), ("6 tier", 199)]),
    ("Hand Trucks", [("Folding", 59), ("Standard", 89), ("Heavy Duty", 159), ("Convertible", 229)]),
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

"""Generate a fictional store whose prices and stock change from one day to the next.

The demo sandbox never changes, so this is what lets "diff" and the sheet show real results.
The same day always produces the same pages.

    python -m price_watch.fake_store --day 2 --out demo_site
"""

import argparse
import sys
from pathlib import Path

PRODUCTS = 40  # constant, so every run has the same scope
PER_PAGE = 20
# Absolute and fictional, so the sheet never shows links to the local server.
PRODUCT_URL = "https://store.example/product-{number}/index.html"

ADJECTIVES = ["Amber", "Basic", "Compact", "Deluxe", "Eco", "Folding", "Grand", "Handy"]
ITEMS = ["Backpack", "Kettle", "Lamp", "Notebook", "Speaker", "Bottle", "Chair", "Clock"]


def price_cents(number: int, day: int) -> int:
    """Base price of a product, with a discount or a raise on some days."""
    base = 999 + (number * 737) % 9000
    if (number + day) % 10 == 0:
        return base * 90 // 100
    if (number + day) % 10 == 5:
        return base * 115 // 100
    return base


def card(number: int, day: int) -> str:
    title = f"{ADJECTIVES[number % 8]} {ITEMS[number // 8 % 8]} #{number}"
    cents = price_cents(number, day)
    stock = "Out of stock" if (number + day) % 13 == 0 else "In stock"
    return (
        '<article class="product_pod">'
        f'<h3><a href="{PRODUCT_URL.format(number=number)}" title="{title}">{title}</a></h3>'
        f'<p class="price_color">£{cents // 100}.{cents % 100:02d}</p>'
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
            f"<title>Demo Store</title></head>\n<body>\n<h1>Demo Store (fictional)</h1>\n"
            f"{cards}\n</body></html>\n"
        )
    return pages


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate the demo store pages.")
    parser.add_argument("--day", type=int, default=1, help="which day of the store to build")
    parser.add_argument("--out", default="demo_site", help="output folder")
    args = parser.parse_args(argv)
    if args.day < 1:
        print("error: --day must be at least 1", file=sys.stderr)
        return 2

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, html in render_pages(args.day).items():
        (out / name).write_text(html, encoding="utf-8")
    print(f"day {args.day}: {PRODUCTS} products written to {out}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())

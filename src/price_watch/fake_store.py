"""Generate a fictional pet shop whose prices and stock change from one day to the next.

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

# (product, [(variant, base price in reais)]). Generic names: no real brand is quoted.
LINES = [
    ("Ração Cães Adultos", [("3 kg", 64), ("10 kg", 159), ("15 kg", 219), ("20 kg", 269)]),
    ("Coleira Ajustável", [("P", 29), ("M", 34), ("G", 39), ("GG", 45)]),
    ("Areia Higiênica", [("4 kg", 29), ("8 kg", 49), ("12 kg", 69), ("20 kg", 105)]),
    ("Cama Pet Redonda", [("P", 79), ("M", 109), ("G", 149), ("GG", 199)]),
    ("Ração Gatos Castrados", [("1 kg", 39), ("3 kg", 94), ("7,5 kg", 189), ("10 kg", 239)]),
    ("Arranhador", [("Compacto", 49), ("Torre", 129), ("Duplo", 189), ("Com Rede", 259)]),
    ("Tapete Higiênico", [("7 un", 24), ("30 un", 59), ("60 un", 99), ("90 un", 139)]),
    ("Caixa de Transporte", [("N1", 89), ("N2", 119), ("N3", 169), ("N4", 249)]),
    ("Ração Filhotes", [("1 kg", 34), ("3 kg", 79), ("10 kg", 179), ("15 kg", 239)]),
    ("Peitoral Antipuxão", [("P", 49), ("M", 59), ("G", 69), ("GG", 79)]),
    ("Fonte de Água", [("1,5 L", 99), ("2 L", 129), ("2,5 L", 159), ("3 L", 189)]),
    ("Shampoo Neutro", [("300 ml", 24), ("500 ml", 32), ("1 L", 49), ("5 L", 119)]),
    ("Comedouro Inox", [("350 ml", 24), ("700 ml", 32), ("1,5 L", 45), ("Duplo", 79)]),
    ("Petisco Natural", [("100 g", 24), ("250 g", 39), ("500 g", 69), ("1 kg", 119)]),
    ("Guia Retrátil", [("3 m", 39), ("5 m", 59), ("8 m", 89), ("10 m", 109)]),
    ("Casinha Plástica", [("N1", 99), ("N2", 149), ("N3", 219), ("N4", 319)]),
    ("Brinquedo Mordedor", [("Osso", 24), ("Bola", 29), ("Corda", 34), ("Pneu", 44)]),
    ("Aquário de Vidro", [("10 L", 79), ("20 L", 119), ("40 L", 199), ("60 L", 289)]),
    ("Escova Removedora", [("P", 29), ("M", 37), ("G", 45), ("Elétrica", 129)]),
    ("Portão de Segurança", [("70 cm", 119), ("80 cm", 139), ("100 cm", 179), ("120 cm", 219)]),
]
# Variant by variant, so neighbours in the store are different products.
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
    return base * (100 + revision) * (100 - discount) // 10_000 * 100 + 90  # ends in ,90


def card(number: int, day: int) -> str:
    title = CATALOG[number % len(CATALOG)][0]
    reais, cents = divmod(price_cents(number, day), 100)
    stock = "Out of stock" if (number * 3 + day) % 20 < 2 else "In stock"
    url = PRODUCT_URL.format(number=number % len(CATALOG))
    return (
        '<article class="product_pod">'
        f'<h3><a href="{url}" title="{title}">{title}</a></h3>'
        f'<p class="price_color">R$ {reais},{cents:02d}</p>'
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
            '<!DOCTYPE html>\n<html lang="pt-BR"><head><meta charset="utf-8">'
            f"<title>Demo Store</title></head>\n<body>\n<h1>Demo Store (fictional)</h1>\n"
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

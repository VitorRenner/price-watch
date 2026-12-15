# Price Watch

[![CI](https://github.com/VitorRenner/price-watch/actions/workflows/ci.yml/badge.svg)](https://github.com/VitorRenner/price-watch/actions/workflows/ci.yml)

> Your competitors change prices every week. Price Watch checks their catalog on a schedule, keeps the full price history and tells you only what changed.

A small, production-style web scraping pipeline in Python: it downloads a product catalog politely, parses every product, and stores each run in SQLite so you can see how prices and stock change over time.

The demo target is [books.toscrape.com](https://books.toscrape.com), a public sandbox built for scraping practice (1,000 books, no personal data).

## What it does

- **Scrapes** catalog listing pages and follows the "next" link until the end (or a page limit).
- **Parses** each product: title, URL, price (in integer cents) and stock status.
- **Stores** every run in SQLite: one row per product, plus one price snapshot per product per run.
- **Reports** each run: pages, products, errors and status, with a non-zero exit code on failure.

## Architecture

```mermaid
flowchart LR
    CLI["cli.py<br/>price-watch scrape"] --> F["fetcher.py<br/>robots.txt, rate limit, retries"]
    F -->|HTML| P["parser.py<br/>HTML to Product"]
    P -->|products| S["storage.py<br/>SQLite"]
    S --> DB[("products<br/>runs<br/>price_snapshots")]
```

| Module | Responsibility |
|---|---|
| `fetcher.py` | HTTP client that respects `robots.txt`, waits between requests and retries temporary failures (timeouts, 429, 5xx) with exponential backoff |
| `parser.py` | Pure function: HTML in, list of `Product` out. No network, easy to test |
| `storage.py` | SQLite schema, idempotent writes and run tracking |
| `cli.py` | Wires everything together into one command |

### Data model

```
products         (id, title, url, first_seen, last_seen)
runs             (id, started_at, finished_at, status, pages, items, errors)
price_snapshots  (product_id, run_id, price_cents, in_stock, captured_at)
                  PRIMARY KEY (product_id, run_id)
```

## Quick start

Requires [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for you).

```bash
git clone https://github.com/VitorRenner/price-watch.git
cd price-watch
uv sync
uv run price-watch scrape --pages 2
```

Output:

```
2 pages, 40 products, 0 errors, run #1 (ok)
```

Run it again and the history grows without duplicating products:

```
2 pages, 40 products, 0 errors, run #2 (ok)
```

### See the price history

```bash
sqlite3 -header -column data/price_watch.db "
  SELECT p.title, s.price_cents / 100.0 AS price_gbp, s.in_stock, r.started_at
  FROM price_snapshots s
  JOIN products p ON p.id = s.product_id
  JOIN runs r ON r.id = s.run_id
  WHERE p.id = 'a-light-in-the-attic_1000'
  ORDER BY r.id;"
```

```
title                 price_gbp  in_stock  started_at
--------------------  ---------  --------  -------------------------
A Light in the Attic      51.77         1  2026-12-15T20:08:21+00:00
A Light in the Attic      51.77         1  2026-12-15T20:09:01+00:00
```

## Configuration

Every option works as a command-line flag or an environment variable (handy for schedulers and CI).

| Flag | Environment variable | Default |
|---|---|---|
| `--pages` | `PRICEWATCH_MAX_PAGES` | `2` |
| `--db` | `PRICEWATCH_DB_PATH` | `data/price_watch.db` |
| `--url` | `PRICEWATCH_START_URL` | `https://books.toscrape.com/catalogue/page-1.html` |
| `--delay` | `PRICEWATCH_DELAY_SECONDS` | `1.0` |

Exit codes: `0` run ok, `1` run failed (for example, a page could not be downloaded), `2` invalid arguments.

## Engineering highlights

- **Idempotent runs:** re-running never duplicates data. The database enforces one snapshot per product per run (`PRIMARY KEY (product_id, run_id)` + `INSERT OR IGNORE`).
- **Full price history** with first-seen / last-seen tracking for every product.
- **Polite scraping by design:** respects `robots.txt`, rate-limited, retries with exponential backoff, and stops at once on permanent errors like 404.
- **Safe partial failures:** results are saved page by page in transactions, so a failure on page 5 keeps pages 1 to 4.
- **Money as integers:** prices are stored in cents with `Decimal` parsing, so there are no floating-point rounding errors.
- **27 automated tests** that run offline: a saved HTML fixture for the parser, an in-memory SQLite database, and a fake website (`httpx.MockTransport`) for timeouts, 503s and `robots.txt` rules.
- **CI on every push:** GitHub Actions runs `ruff` and `pytest` on a clean machine, with actions pinned by commit SHA.

## Development

```bash
uv run pytest          # 27 tests, no internet needed
uv run ruff check .    # lint
```

```
src/price_watch/   fetcher.py, parser.py, storage.py, cli.py, models.py
tests/             one test file per module + fixtures/
```

## Compliance notes

- Scrapes only a public sandbox site with **no personal data**.
- Reads and respects `robots.txt`. If the rules can't be read (server error), it plays safe and does not scrape.
- Waits between requests (1 second by default) and identifies itself with a clear User-Agent that links to this repository.
- Does not bypass logins, CAPTCHAs or anti-bot protection.
- The database and `.env` files are git-ignored, so no scraped data or secrets go into the repository.

For a real client, the target site's terms of use and data protection laws (LGPD in Brazil, GDPR in Europe) are checked before any scraping starts.

## Roadmap

- [x] Scrape, parse and store price history (CLI)
- [x] CI with lint and tests
- [ ] Detect changes between runs (new, removed, price up/down, back in stock)
- [ ] Export products and changes to Google Sheets
- [ ] Email / Telegram alerts when something changes
- [ ] Daily schedule on GitHub Actions

## Author

Built by **Vitor Renner**, data engineer focused on Python ETL pipelines, web scraping and automation.
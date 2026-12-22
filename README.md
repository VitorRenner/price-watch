# PriceFarol

[![CI](https://github.com/VitorRenner/price-watch/actions/workflows/ci.yml/badge.svg)](https://github.com/VitorRenner/price-watch/actions/workflows/ci.yml)
[![Daily run](https://github.com/VitorRenner/price-watch/actions/workflows/daily.yml/badge.svg)](https://github.com/VitorRenner/price-watch/actions/workflows/daily.yml)

> Your suppliers change prices and run out of stock without telling you. PriceFarol checks their catalog on a schedule, keeps the full history and tells you only what changed, before you reorder.
>
> Built for grocery stores, supermarkets, wholesalers and their buyers. The repository and the command keep the original name, `price-watch`.

**Live demo:** [the dashboard](https://pricefarol.pages.dev/) and [the Google Sheet](https://docs.google.com/spreadsheets/d/1g8dwKqtV18va46RnCz4kPYEle1jIW-OI5LUBV5UJPBw/edit) updated every day by GitHub Actions (read-only). The supplier, products and prices are fictional.

A small, production-style web scraping pipeline in Python: it downloads a product catalog politely, stores every run in SQLite, compares it with the previous one, publishes the results to Google Sheets and sends the changes to Telegram.

```
new            All-Purpose Flour 200 lb  - -> US$100.90
removed        All-Purpose Flour 50 lb  US$26.90 -> -
price_up       Ground Coffee 12 x 12 oz  US$73.90 -> US$79.90
price_down     Orange Juice 8 x 64 oz  US$34.90 -> US$30.90
back_in_stock  Corn Flakes 12 x 12 oz  US$34.90 -> US$34.90
out_of_stock   Paper Towels 24 rolls  US$46.90 -> US$46.90
...
run #30 vs run #29: 12 change(s)
```

## What it does

- **Scrapes** catalog listing pages, following the "next" link until the end (or a page limit).
- **Stores** every run in SQLite, so the price and stock history is never lost.
- **Detects changes:** new and removed products, price up or down, out of stock and back in stock.
- **Publishes** the current catalog and the change history to Google Sheets.
- **Exports** the same data to Excel and CSV files.
- **Alerts** you on Telegram when something changes.
- **Runs every day** on GitHub Actions, with no server to maintain.

## Try the demo

Requires [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for you).

Real catalogs change slowly and scraping practice sites never change, so the project ships with a **fictional grocery wholesaler** (prices in dollars) whose prices and stock are different every day.

```bash
export PRICEWATCH_CURRENCY=USD
git clone https://github.com/VitorRenner/price-watch.git
cd price-watch
uv sync

uv run python -m price_watch.fake_store --day 1
uv run python -m http.server 8765 --bind 127.0.0.1 --directory demo_site > /dev/null 2>&1 &
uv run price-watch scrape --url http://127.0.0.1:8765/page-1.html --db data/demo.db

uv run python -m price_watch.fake_store --day 2
uv run price-watch scrape --url http://127.0.0.1:8765/page-1.html --db data/demo.db
uv run price-watch diff --db data/demo.db

kill %1
```

The first block of commands builds day 1 and serves it on your machine, the second builds day 2 and compares both, and `kill %1` stops the local server.

To scrape a public site instead, run `uv run price-watch scrape`: it reads two pages of [books.toscrape.com](https://books.toscrape.com), a sandbox built for scraping practice.

## Daily run

The [daily workflow](.github/workflows/daily.yml) runs at 09:17 UTC and can also be started by hand from the Actions tab. It:

1. restores the price history from the [`data` branch](https://github.com/VitorRenner/price-watch/tree/data) (on the first run, it simulates the previous 29 days so the demo does not open empty);
2. generates the supplier catalog for the current day and scrapes it;
3. writes the changes to the run summary;
4. updates the Google Sheet, when `PRICEWATCH_SHEET_ID` is set, logging in without a key;
5. sends a Telegram alert, when the two Telegram secrets are set;
6. saves the history back to the `data` branch;
7. publishes the dashboard to GitHub Pages and, when the two Cloudflare secrets are set, to [pricefarol.pages.dev](https://pricefarol.pages.dev/).

## Google Sheets export

1. In Google Cloud, enable the **Google Sheets API**, create a **service account** and download its JSON key.
2. Create a spreadsheet and share it, as **Editor**, with the `client_email` found in the key.
3. Set the two variables (the key is only needed on your machine):

| Variable | Value |
|---|---|
| `GOOGLE_SERVICE_ACCOUNT_JSON` | the content of the JSON key (not the file path) |
| `PRICEWATCH_SHEET_ID` | the part of the sheet URL between `/d/` and `/edit` |

On your machine, copy `.env.example` to `.env`, fill it in and run:

```bash
uv run --env-file .env price-watch scrape --sheet
```

On GitHub, only `PRICEWATCH_SHEET_ID` is a repository secret (Settings → Secrets and variables → Actions). The daily workflow logs in with [Workload Identity Federation](https://github.com/google-github-actions/auth#workload-identity-federation-through-a-service-account), so no key is stored: Google trusts this repository's `master` branch. In a fork, replace the two values in the "Log in to Google" step with your own.

The sheet gets two tabs: **Products** (the latest run) and **Changes** (the full history, newest first).

## Telegram alerts

1. In Telegram, talk to [@BotFather](https://t.me/BotFather), send `/newbot` and copy the bot token.
2. Send any message to your new bot, then open `https://api.telegram.org/bot<token>/getUpdates` and copy the `chat.id` value.
3. Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`, in `.env` on your machine or as repository secrets on GitHub.

```bash
uv run --env-file .env price-watch scrape --telegram
```

The message is sent only when something changed since the previous successful run.

## Export to Excel and CSV

```bash
uv run price-watch export --db data/demo.db --out export
```

It writes `price_watch.xlsx` (tabs **Products** and **Changes**), `products.csv` and `changes.csv` from what is already in the database. Product titles are always stored as text, never as formulas. If your Excel expects `;` as the CSV separator (common in Brazil and Europe), open the `.xlsx` file.

## Dashboard

```bash
uv run price-watch site --db data/demo.db --out site   # writes site/data.js
open site/index.html
```

[`site/index.html`](site/index.html) is a static page that reads only `data.js` (prices and stock per day). The daily workflow builds it and publishes it to GitHub Pages (Settings, Pages, Source: GitHub Actions). To publish it to Cloudflare Pages too, create a Pages project, set the `CLOUDFLARE_API_TOKEN` (permission: Cloudflare Pages, Edit) and `CLOUDFLARE_ACCOUNT_ID` secrets, and use your project name in the workflow. It is built for whoever buys and restocks for a grocery store, supermarket or wholesaler and wants to know **what changed since the last visit** before looking at anything else: a digest with price drops, rises and stock changes, a watchlist, and the full history of each product. The notice and contact button at the top belong to the demo: set `CONTACT` to `""` in `site/index.html` to hide them. The client owns the code, the data and the page, with no monthly SaaS fee and no login.

**Privacy by design (LGPD/GDPR).** The page has no cookies, no analytics, no web fonts or scripts from third parties, so visiting it sends nothing to anyone. The data file holds product titles, prices and stock, and nothing about people. Stars and the last visit are kept in the visitor's own browser (`localStorage`) and never leave it.

## Configuration

| Command | Flag | Environment variable | Default |
|---|---|---|---|
| `scrape` | `--pages` | `PRICEWATCH_MAX_PAGES` | `2` |
| `scrape`, `diff`, `export` | `--db` | `PRICEWATCH_DB_PATH` | `data/price_watch.db` |
| `scrape` | `--url` | `PRICEWATCH_START_URL` | `https://books.toscrape.com/catalogue/page-1.html` |
| `scrape` | `--delay` | `PRICEWATCH_DELAY_SECONDS` | `1.0` |
| `scrape` | `--sheet` | | off |
| `scrape` | `--telegram` | | off |
| `diff` | `--run` | | latest run |
| `export` | `--out` | | `export` |
| all | | `PRICEWATCH_CURRENCY` (`GBP`, `BRL`, `USD`, `EUR`) | `GBP` |

Exit codes: `0` ok, `1` the run failed (for example, a page could not be downloaded), `2` invalid arguments.

## Architecture

```mermaid
flowchart LR
    CLI["cli.py"] --> F["fetcher.py<br/>robots.txt, rate limit, retries"]
    F -->|HTML| P["parser.py<br/>HTML to Product"]
    P -->|products| S["storage.py<br/>SQLite"]
    S --> D["diff.py<br/>compare two runs"]
    D --> R["terminal report"]
    D --> G["sheets.py<br/>Google Sheets"]
    D --> T["telegram.py<br/>alerts"]
    D --> E["export.py<br/>Excel and CSV"]
```

| Module | Responsibility |
|---|---|
| `fetcher.py` | HTTP client that respects `robots.txt`, waits between requests and retries temporary failures (timeouts, 429, 5xx) with exponential backoff |
| `parser.py` | Pure function: HTML in, list of `Product` out |
| `storage.py` | SQLite schema, writes and run tracking |
| `diff.py` | Pure function: two runs in, list of changes out |
| `sheets.py` | Writes the two tabs of the spreadsheet |
| `telegram.py` | Builds and sends the alert, without ever logging the bot token |
| `export.py` | Writes the Excel and CSV files |
| `money.py` | Currency shown in the reports (no exchange conversion) |
| `cli.py` | The `scrape`, `diff` and `export` commands |
| `fake_store.py` | Generates the fictional supplier used in the demo |

### Data model

```
products         (id, title, url, first_seen, last_seen)
runs             (id, started_at, finished_at, status, pages, items, errors)
price_snapshots  (product_id, run_id, price_cents, in_stock, captured_at)
                  PRIMARY KEY (product_id, run_id)
```

## Engineering highlights

- **No duplicates:** one row per product and one snapshot per product per run, enforced by the database.
- **Safe partial failures:** results are saved page by page, so a failure on page 5 keeps pages 1 to 4. Failed runs are never used in comparisons.
- **No false alarms:** if two runs scraped a different number of pages, "new" and "removed" are not reported.
- **Money as integers:** prices are stored in cents, so there are no floating-point rounding errors.
- **Spreadsheet safety:** values are written as plain data, so a product title is never run as a formula.
- **Tests that run offline:** a saved HTML page, an in-memory database, a fake website for timeouts and errors, and a fake spreadsheet.
- **CI on every push to `master` and every pull request:** `ruff` and `pytest`, with actions pinned by commit SHA.

## Development

```bash
uv run pytest
uv run ruff check .
```

The tests need no internet connection.

## Compliance notes

- Scrapes only a fictional supplier and a public sandbox site, with **no personal data**.
- Reads and respects `robots.txt`. If the rules can't be read (server error), it does not scrape.
- Waits between requests (1 second by default) and identifies itself with a User-Agent that links to this repository.
- Does not bypass logins, CAPTCHAs or anti-bot protection.
- Databases and `.env` files are git-ignored on the code branches. The `data` branch holds only demo data.

For a real client, the target site's terms of use and data protection laws (LGPD in Brazil, GDPR in Europe) are checked before any scraping starts.

## Adapting it to a real supplier

The page layout is read in [`parser.py`](src/price_watch/parser.py), so supporting another site starts with its selectors. Prices in pounds, reais, dollars and euros are already understood; set `PRICEWATCH_CURRENCY` to choose the symbol shown in the reports. Storage and comparison stay the same as long as each product has an id, a title, a price and a stock status.

## Roadmap

- [x] Scrape, parse and store price history
- [x] Detect changes between runs
- [x] Export products and changes to Google Sheets
- [x] Daily schedule on GitHub Actions
- [x] Telegram alerts when something changes
- [x] Export to Excel and CSV
- [x] Web dashboard on GitHub Pages
- [ ] Email alerts

## License

[MIT](LICENSE)

## Author

Built by **Vitor Renner**, Software Engineering student focused on Python ETL pipelines, web scraping and automation.

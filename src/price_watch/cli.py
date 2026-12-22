import argparse
import os
import sqlite3
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from price_watch.diff import compare, format_price
from price_watch.export import export_files
from price_watch.fetcher import Fetcher, FetchError
from price_watch.money import current_currency
from price_watch.parser import parse_listing
from price_watch.sheets import open_spreadsheet, sync
from price_watch.site_data import build_site_data, to_script
from price_watch.storage import (
    connect,
    finish_run,
    get_run,
    latest_run_id,
    ok_runs,
    previous_ok_run_id,
    save_products,
    snapshots_for_run,
    start_run,
)
from price_watch.telegram import build_message, send_message

DEFAULT_START_URL = "https://books.toscrape.com/catalogue/page-1.html"
DEFAULT_DB_PATH = "data/price_watch.db"
TELEGRAM_VARIABLES = ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")


class PageFetcher(Protocol):
    """Anything with a get(url) -> html method (the real Fetcher or a fake in tests)."""

    def get(self, url: str) -> str: ...


@dataclass(frozen=True)
class RunResult:
    run_id: int
    status: str
    pages: int
    items: int
    errors: int


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def run_scrape(fetcher: PageFetcher, db_path: str, start_url: str, max_pages: int) -> RunResult:
    """Scrape up to max_pages listing pages and save everything as one run."""
    conn = connect(db_path)
    try:
        run_id = start_run(conn, utc_now())
        url: str | None = start_url
        pages = items = errors = 0

        while url and pages < max_pages:
            try:
                html = fetcher.get(url)
                products, url = parse_listing(html, url)
            except (FetchError, ValueError) as exc:  # network failure or unexpected HTML
                print(f"error: {exc}", file=sys.stderr)
                errors += 1
                break
            save_products(conn, run_id, products, utc_now())  # save page by page
            pages += 1
            items += len(products)

        if errors == 0 and items == 0:  # the site changed or is down for maintenance
            print(f"error: no products found: {start_url}", file=sys.stderr)
            errors += 1

        status = "ok" if errors == 0 else "failed"
        finish_run(conn, run_id, status, pages, items, errors, utc_now())
        return RunResult(run_id, status, pages, items, errors)
    finally:
        conn.close()


def show_diff(db_path: str, run_id: int | None = None, currency: str = "GBP") -> int:
    """Print what changed in a run compared with the previous successful run."""
    if not Path(db_path).exists():
        print("no runs yet, nothing to compare")
        return 0

    conn = connect(db_path)
    try:
        run_id = run_id or latest_run_id(conn)
        if run_id is None:
            print("no runs yet, nothing to compare")
            return 0
        run = get_run(conn, run_id)
        if run is None:
            print(f"error: run #{run_id} not found", file=sys.stderr)
            return 2
        status, pages = run
        if status != "ok":
            print(f"error: run #{run_id} did not finish ok ({status}), nothing to compare",
                  file=sys.stderr)
            return 1
        previous_id = previous_ok_run_id(conn, run_id)
        if previous_id is None:
            print(f"run #{run_id} is the first ok run, nothing to compare")
            return 0

        _, previous_pages = get_run(conn, previous_id)
        changes = compare(
            snapshots_for_run(conn, previous_id),
            snapshots_for_run(conn, run_id),
            same_scope=pages == previous_pages,  # else "new"/"removed" would be false
        )
    finally:
        conn.close()

    for change in changes:
        print(
            f"{change.kind:<14} {change.title}  "
            f"{format_price(change.old_price_cents, currency)} -> "
            f"{format_price(change.new_price_cents, currency)}"
        )
    print(f"run #{run_id} vs run #{previous_id}: {len(changes)} change(s)")
    return 0


def publish_to_sheet(db_path: str, spreadsheet=None, currency: str = "GBP") -> None:
    """Sync the sheet. A failure is reported but does not fail the run: data is in the DB."""
    conn = connect(db_path)
    try:
        if spreadsheet is None:
            spreadsheet = open_spreadsheet(
                os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", ""), os.environ["PRICEWATCH_SHEET_ID"]
            )
        sync(spreadsheet, conn, currency)
        print("sheet updated")
    except PermissionError:  # HTTP 403 from Google, raised without a message
        print(
            "error: sheet sync failed: permission denied. Check that you share the sheet with "
            "the service account's client_email as Editor and that the Sheets API is enabled.",
            file=sys.stderr,
        )
    except Exception as exc:  # noqa: BLE001 - network, permissions, bad credentials...
        print(f"error: sheet sync failed: {type(exc).__name__}: {exc}", file=sys.stderr)
    finally:
        conn.close()


def notify_telegram(db_path: str, send=send_message, currency: str = "GBP") -> None:
    """Send what changed in the latest ok run. Like the sheet, a failure does not fail the run."""
    conn = connect(db_path)
    try:
        runs = ok_runs(conn)
        if len(runs) < 2:
            print("telegram: first ok run, nothing to compare")
            return
        (previous_id, previous_pages, _), (run_id, pages, _) = runs[-2:]
        changes = compare(
            snapshots_for_run(conn, previous_id),
            snapshots_for_run(conn, run_id),
            same_scope=pages == previous_pages,
        )
    finally:
        conn.close()

    if not changes:
        print("telegram: no changes, nothing sent")
        return
    try:
        token, chat_id = (os.environ[name] for name in TELEGRAM_VARIABLES)
        send(token, chat_id, build_message(changes, currency))
        print("telegram alert sent")
    except Exception as exc:  # noqa: BLE001 - network, wrong token or chat id...
        print(f"error: telegram alert failed: {exc}", file=sys.stderr)


def export_results(db_path: str, out_dir: str, currency: str = "GBP") -> int:
    """Write the Excel and CSV files from what is already in the database."""
    paths = []
    if Path(db_path).exists():  # connect() would create an empty database
        conn = None
        try:
            conn = connect(db_path)
            paths = export_files(conn, Path(out_dir), currency)
        except (OSError, sqlite3.Error) as exc:  # no permission, not a database...
            print(f"error: export failed: {exc}", file=sys.stderr)
            return 1
        finally:
            if conn:
                conn.close()
    if not paths:
        print("no ok run yet, nothing to export")
    for path in paths:
        print(f"written: {path}")
    return 0


def write_site_data(db_path: str, out_dir: str, currency: str = "GBP") -> int:
    """Write data.js, the only file the dashboard needs besides index.html."""
    if not Path(db_path).exists():  # connect() would create an empty database
        print("no ok run yet, nothing to publish")
        return 0
    conn = None
    try:
        conn = connect(db_path)
        data = build_site_data(conn, currency)
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "data.js").write_text(to_script(data), encoding="utf-8")
    except (OSError, sqlite3.Error) as exc:
        print(f"error: site data failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if conn:
            conn.close()
    print(f"written: {out / 'data.js'} ({len(data['days'])} days, {len(data['products'])} products)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="price-watch", description="Track catalog prices.")
    commands = parser.add_subparsers(dest="command", required=True)

    scrape = commands.add_parser("scrape", help="scrape listing pages and save a new run")
    scrape.add_argument("--pages", type=int, default=int(os.getenv("PRICEWATCH_MAX_PAGES", "2")))
    scrape.add_argument("--db", default=os.getenv("PRICEWATCH_DB_PATH", DEFAULT_DB_PATH))
    scrape.add_argument("--url", default=os.getenv("PRICEWATCH_START_URL", DEFAULT_START_URL))
    scrape.add_argument(
        "--delay", type=float, default=float(os.getenv("PRICEWATCH_DELAY_SECONDS", "1.0"))
    )

    scrape.add_argument("--sheet", action="store_true", help="publish the results to Google Sheets")
    scrape.add_argument("--telegram", action="store_true", help="send the changes to Telegram")

    diff = commands.add_parser("diff", help="show what changed since the previous ok run")
    diff.add_argument("--run", type=int, default=None, help="run id (default: latest run)")
    diff.add_argument("--db", default=os.getenv("PRICEWATCH_DB_PATH", DEFAULT_DB_PATH))

    export = commands.add_parser("export", help="write the results to Excel and CSV files")
    export.add_argument("--db", default=os.getenv("PRICEWATCH_DB_PATH", DEFAULT_DB_PATH))
    export.add_argument("--out", default="export", help="output folder (default: export)")

    site = commands.add_parser("site", help="write the data file for the web dashboard")
    site.add_argument("--db", default=os.getenv("PRICEWATCH_DB_PATH", DEFAULT_DB_PATH))
    site.add_argument("--out", default="site", help="output folder (default: site)")
    return parser


def main(
    argv: list[str] | None = None,
    fetcher: PageFetcher | None = None,
    spreadsheet=None,
    send=send_message,
) -> int:
    args = build_parser().parse_args(argv)
    try:
        currency = current_currency()
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.command == "export":
        return export_results(args.db, args.out, currency)
    if args.command == "site":
        return write_site_data(args.db, args.out, currency)
    if args.command == "diff":
        return show_diff(args.db, args.run, currency)

    if args.pages < 1:
        print("error: --pages must be at least 1", file=sys.stderr)
        return 2
    if args.sheet and spreadsheet is None and not os.getenv("PRICEWATCH_SHEET_ID"):
        print("error: --sheet needs PRICEWATCH_SHEET_ID", file=sys.stderr)
        return 2
    if args.telegram:
        missing = [name for name in TELEGRAM_VARIABLES if not os.getenv(name)]
        if missing:
            print(f"error: --telegram needs {', '.join(missing)}", file=sys.stderr)
            return 2

    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    fetcher = fetcher or Fetcher(delay_seconds=args.delay)
    result = run_scrape(fetcher, args.db, args.url, args.pages)

    print(
        f"{result.pages} pages, {result.items} products, {result.errors} errors, "
        f"run #{result.run_id} ({result.status})"
    )
    if args.sheet and result.status == "ok":
        publish_to_sheet(args.db, spreadsheet, currency)
    if args.telegram and result.status == "ok":
        notify_telegram(args.db, send, currency)
    return 0 if result.status == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())

"""Publish the catalog and the change history to a Google Sheet."""

import json
import sqlite3
from itertools import pairwise

import google.auth
import gspread
from gspread.exceptions import WorksheetNotFound

from price_watch.diff import compare
from price_watch.models import Product
from price_watch.storage import ok_runs, products_for_run, snapshots_for_run

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def open_spreadsheet(credentials_json: str, sheet_id: str) -> gspread.Spreadsheet:
    """Log in and open the sheet.

    With a service account key (JSON content, not a file path), use it. Without one, use
    Google's default credentials: that is what keyless login on GitHub Actions provides.
    """
    if credentials_json:
        client = gspread.service_account_from_dict(json.loads(credentials_json))
    else:
        credentials, _ = google.auth.default(scopes=SCOPES)
        client = gspread.authorize(credentials)
    client.set_timeout(30)  # the default waits forever
    return client.open_by_key(sheet_id)


def products_header(currency: str) -> list[str]:
    return ["title", f"price_{currency.lower()}", "in_stock", "url", "last_checked_utc"]


def changes_header(currency: str) -> list[str]:
    code = currency.lower()
    return ["detected_at_utc", "change", "title", f"old_price_{code}", f"new_price_{code}"]


def _amount(cents: int | None) -> float | str:
    """A number, so the column can be sorted; empty cell when there is no price."""
    return "" if cents is None else cents / 100


def product_rows(products: list[Product], checked_at: str) -> list[list]:
    return [[p.title, _amount(p.price_cents), p.in_stock, p.url, checked_at] for p in products]


def change_rows(conn: sqlite3.Connection) -> list[list]:
    """Every change between consecutive ok runs, newest first."""
    rows = []
    for previous, current in reversed(list(pairwise(ok_runs(conn)))):
        previous_id, previous_pages, _ = previous
        run_id, pages, finished_at = current
        changes = compare(
            snapshots_for_run(conn, previous_id),
            snapshots_for_run(conn, run_id),
            same_scope=pages == previous_pages,
        )
        rows += [
            [
                finished_at,
                str(c.kind),
                c.title,
                _amount(c.old_price_cents),
                _amount(c.new_price_cents),
            ]
            for c in changes
        ]
    return rows


def write_tab(
    spreadsheet: gspread.Spreadsheet, name: str, header: list[str], rows: list[list]
) -> None:
    """Replace the content of one tab, creating it if needed.

    Resizing first drops leftover rows without ever leaving the public tab empty.
    Values are sent as RAW (gspread's default), so a title is never run as a formula.
    """
    values = [header, *rows]
    try:
        tab = spreadsheet.worksheet(name)
    except WorksheetNotFound:
        tab = spreadsheet.add_worksheet(name, rows=len(values), cols=len(header))
    tab.resize(rows=len(values), cols=len(header))
    tab.update(values, "A1")


def sync(
    spreadsheet: gspread.Spreadsheet, conn: sqlite3.Connection, currency: str = "GBP"
) -> None:
    """Write the latest ok run to "Products" and the whole history to "Changes"."""
    runs = ok_runs(conn)
    if not runs:
        return
    run_id, _, finished_at = runs[-1]
    products = products_for_run(conn, run_id)
    write_tab(spreadsheet, "Products", products_header(currency), product_rows(products, finished_at))
    write_tab(spreadsheet, "Changes", changes_header(currency), change_rows(conn))

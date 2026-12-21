"""Export the latest catalog and the change history to Excel and CSV files."""

import csv
import sqlite3
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from price_watch.sheets import (
    change_rows,
    changes_header,
    product_rows,
    products_header,
)
from price_watch.storage import ok_runs, products_for_run

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _clean(value):
    """Drop the control characters that Excel cannot store."""
    return ILLEGAL_CHARACTERS_RE.sub("", value) if isinstance(value, str) else value


def _csv_safe(value):
    """A leading quote stops spreadsheet programs from running a text as a formula."""
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return f"'{value}"
    return value


def _write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    # utf-8-sig so Excel reads the accents and currency symbols.
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows([_csv_safe(_clean(value)) for value in row] for row in rows)


def _write_xlsx(path: Path, tabs: dict[str, tuple[list[str], list[list]]]) -> None:
    book = Workbook()
    book.remove(book.active)  # start without the default empty tab
    for name, (header, rows) in tabs.items():
        sheet = book.create_sheet(name)
        for row in [header, *rows]:
            sheet.append([_clean(value) for value in row])
        for cells in sheet.iter_rows():
            for cell in cells:
                if isinstance(cell.value, str):
                    cell.data_type = "s"  # plain text, never a formula
                elif isinstance(cell.value, float):
                    cell.number_format = "0.00"
    book.save(path)


def export_files(conn: sqlite3.Connection, out_dir: Path, currency: str = "GBP") -> list[Path]:
    """Write the .xlsx and .csv files. Returns [] when there is no successful run yet."""
    runs = ok_runs(conn)
    if not runs:
        return []
    run_id, _, finished_at = runs[-1]
    tabs = {
        "Products": (
            products_header(currency),
            product_rows(products_for_run(conn, run_id), finished_at),
        ),
        "Changes": (changes_header(currency), change_rows(conn)),
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    workbook = out_dir / "price_watch.xlsx"
    _write_xlsx(workbook, tabs)
    paths = [workbook]
    for name, (header, rows) in tabs.items():
        path = out_dir / f"{name.lower()}.csv"
        _write_csv(path, header, rows)
        paths.append(path)
    return paths

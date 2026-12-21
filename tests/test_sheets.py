import google.auth
import gspread
import pytest
from gspread.exceptions import WorksheetNotFound

from price_watch.models import Product
from price_watch.sheets import (
    changes_header,
    open_spreadsheet,
    product_rows,
    products_header,
    sync,
)
from price_watch.storage import connect, finish_run, save_products, start_run

T1 = "2026-12-15T10:00:00+00:00"
T2 = "2026-12-16T10:00:00+00:00"
T3 = "2026-12-17T10:00:00+00:00"


class FakeWorksheet:
    """Keeps the cells in memory, like one tab of a spreadsheet."""

    def __init__(self, values=None):
        self.values = values or []

    def resize(self, rows, cols):
        self.values = [row[:cols] for row in self.values[:rows]]

    def update(self, values, range_name):
        assert range_name == "A1"
        self.values = values + self.values[len(values):]


class FakeSpreadsheet:
    def __init__(self, tabs=None):
        self.tabs = tabs or {}

    def worksheet(self, title):
        if title not in self.tabs:
            raise WorksheetNotFound(title)
        return self.tabs[title]

    def add_worksheet(self, title, rows, cols):
        self.tabs[title] = FakeWorksheet()
        return self.tabs[title]


@pytest.fixture
def conn():
    connection = connect(":memory:")
    yield connection
    connection.close()


def make_product(price_cents=5177) -> Product:
    return Product("book-1", "Book One", "https://example.com/book-1", price_cents, True)


def make_run(conn, price_cents: int, finished_at: str) -> None:
    run_id = start_run(conn, finished_at)
    save_products(conn, run_id, [make_product(price_cents)], finished_at)
    finish_run(conn, run_id, "ok", pages=1, items=1, errors=0, now=finished_at)


def test_product_rows_use_pounds_and_keep_the_url():
    assert product_rows([make_product()], T1) == [
        ["Book One", 51.77, True, "https://example.com/book-1", T1]
    ]


def test_first_run_has_products_and_no_changes(conn):
    make_run(conn, 5177, T1)
    spreadsheet = FakeSpreadsheet()
    sync(spreadsheet, conn)  # both tabs are missing, so they are created
    assert spreadsheet.tabs["Products"].values == [
        products_header("GBP"),
        ["Book One", 51.77, True, "https://example.com/book-1", T1],
    ]
    assert spreadsheet.tabs["Changes"].values == [changes_header("GBP")]


def test_changes_are_listed_newest_first_without_duplicates(conn):
    make_run(conn, 5177, T1)
    make_run(conn, 4500, T2)
    make_run(conn, 4800, T3)
    spreadsheet = FakeSpreadsheet()
    sync(spreadsheet, conn)
    sync(spreadsheet, conn)  # running again must not add rows
    assert spreadsheet.tabs["Changes"].values == [
        changes_header("GBP"),
        [T3, "price_up", "Book One", 45.0, 48.0],
        [T2, "price_down", "Book One", 51.77, 45.0],
    ]


def test_old_rows_are_removed(conn):
    make_run(conn, 5177, T1)
    old = FakeWorksheet([["old"]] * 10)
    sync(FakeSpreadsheet({"Products": old}), conn)
    assert len(old.values) == 2  # header + 1 product


def test_without_an_ok_run_nothing_is_written(conn):
    spreadsheet = FakeSpreadsheet()
    sync(spreadsheet, conn)
    assert spreadsheet.tabs == {}


def test_google_requests_have_a_timeout(monkeypatch):
    class FakeClient:
        timeout = None

        def set_timeout(self, timeout):
            self.timeout = timeout

        def open_by_key(self, key):
            return (key, self.timeout)

    monkeypatch.setattr(gspread, "service_account_from_dict", lambda info: FakeClient())
    assert open_spreadsheet("{}", "sheet-id") == ("sheet-id", 30)


def test_without_a_key_the_default_google_credentials_are_used(monkeypatch):
    """This is how GitHub Actions logs in: there is no key to pass around."""
    seen = {}

    class FakeClient:
        def set_timeout(self, timeout):
            seen["timeout"] = timeout

        def open_by_key(self, key):
            return key

    def fake_default(scopes):
        seen["scopes"] = scopes
        return "credentials", "project"

    def fake_authorize(credentials):
        seen["credentials"] = credentials
        return FakeClient()

    monkeypatch.setattr(google.auth, "default", fake_default)
    monkeypatch.setattr(gspread, "authorize", fake_authorize)

    assert open_spreadsheet("", "sheet-id") == "sheet-id"
    assert seen == {
        "scopes": ["https://www.googleapis.com/auth/spreadsheets"],
        "credentials": "credentials",
        "timeout": 30,
    }


def test_headers_name_the_currency():
    assert products_header("BRL")[1] == "price_brl"
    assert changes_header("BRL")[3:] == ["old_price_brl", "new_price_brl"]

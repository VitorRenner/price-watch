import sqlite3
from pathlib import Path

from test_sheets import FakeSpreadsheet

from price_watch.cli import main, run_scrape
from price_watch.fetcher import FetchError

PAGE_1 = "https://books.toscrape.com/catalogue/page-1.html"
PAGE_2 = "https://books.toscrape.com/catalogue/page-2.html"
PAGE_1_HTML = (Path(__file__).parent / "fixtures" / "catalogue_page_1.html").read_text(
    encoding="utf-8"
)
LAST_PAGE_HTML = "<html><body></body></html>"  # no products and no next link


class FakeFetcher:
    """Returns HTML from a dict; raises FetchError for any URL it doesn't know."""

    def __init__(self, pages: dict[str, str]):
        self.pages = pages
        self.requested: list[str] = []

    def get(self, url: str) -> str:
        self.requested.append(url)
        if url not in self.pages:
            raise FetchError(f"HTTP 503: {url}")
        return self.pages[url]


def count(db_path: Path, table: str) -> int:
    with sqlite3.connect(db_path) as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_follows_next_page_until_the_end(tmp_path):
    fetcher = FakeFetcher({PAGE_1: PAGE_1_HTML, PAGE_2: LAST_PAGE_HTML})
    result = run_scrape(fetcher, str(tmp_path / "test.db"), PAGE_1, max_pages=5)
    assert fetcher.requested == [PAGE_1, PAGE_2]  # stopped because page 2 has no next link
    assert (result.status, result.pages, result.items, result.errors) == ("ok", 2, 20, 0)


def test_stops_at_max_pages(tmp_path):
    fetcher = FakeFetcher({PAGE_1: PAGE_1_HTML, PAGE_2: LAST_PAGE_HTML})
    result = run_scrape(fetcher, str(tmp_path / "test.db"), PAGE_1, max_pages=1)
    assert fetcher.requested == [PAGE_1]
    assert result.pages == 1


def test_fetch_error_marks_run_failed_but_keeps_saved_pages(tmp_path):
    db = tmp_path / "test.db"
    fetcher = FakeFetcher({PAGE_1: PAGE_1_HTML})  # page 2 will fail
    result = run_scrape(fetcher, str(db), PAGE_1, max_pages=5)
    assert (result.status, result.pages, result.errors) == ("failed", 1, 1)
    assert count(db, "products") == 20  # page 1 was saved before the error


def test_main_prints_summary_and_returns_0(tmp_path, capsys):
    db = tmp_path / "data" / "test.db"  # folder doesn't exist yet: main must create it
    fetcher = FakeFetcher({PAGE_1: PAGE_1_HTML, PAGE_2: LAST_PAGE_HTML})
    code = main(["scrape", "--pages", "2", "--db", str(db)], fetcher=fetcher)
    assert code == 0
    assert "2 pages, 20 products, 0 errors, run #1 (ok)" in capsys.readouterr().out
    assert count(db, "runs") == 1


def test_main_returns_1_when_run_fails(tmp_path):
    fetcher = FakeFetcher({})  # every page fails
    code = main(["scrape", "--db", str(tmp_path / "test.db")], fetcher=fetcher)
    assert code == 1


def test_second_run_adds_history_not_duplicates(tmp_path):
    db = str(tmp_path / "test.db")
    pages = {PAGE_1: PAGE_1_HTML, PAGE_2: LAST_PAGE_HTML}
    main(["scrape", "--db", db], fetcher=FakeFetcher(pages))
    main(["scrape", "--db", db], fetcher=FakeFetcher(pages))
    assert count(Path(db), "products") == 20
    assert count(Path(db), "price_snapshots") == 40


# ---------- diff command ----------

def test_diff_shows_price_change_between_two_runs(tmp_path, capsys):
    db = str(tmp_path / "test.db")
    cheaper_page_1 = PAGE_1_HTML.replace("£51.77", "£45.00", 1)
    main(["scrape", "--db", db], fetcher=FakeFetcher({PAGE_1: PAGE_1_HTML, PAGE_2: LAST_PAGE_HTML}))
    main(["scrape", "--db", db], fetcher=FakeFetcher({PAGE_1: cheaper_page_1, PAGE_2: LAST_PAGE_HTML}))
    capsys.readouterr()  # drop the scrape summaries

    assert main(["diff", "--db", db]) == 0
    out = capsys.readouterr().out
    assert "price_down     A Light in the Attic  £51.77 -> £45.00" in out
    assert "run #2 vs run #1: 1 change(s)" in out


def test_diff_with_one_run_has_nothing_to_compare(tmp_path, capsys):
    db = str(tmp_path / "test.db")
    main(["scrape", "--db", db], fetcher=FakeFetcher({PAGE_1: PAGE_1_HTML, PAGE_2: LAST_PAGE_HTML}))
    assert main(["diff", "--db", db]) == 0
    assert "run #1 is the first ok run, nothing to compare" in capsys.readouterr().out


def test_diff_refuses_a_failed_run(tmp_path):
    db = str(tmp_path / "test.db")
    main(["scrape", "--db", db], fetcher=FakeFetcher({}))  # run #1 fails
    assert main(["diff", "--db", db]) == 1


def test_diff_without_database(tmp_path, capsys):
    assert main(["diff", "--db", str(tmp_path / "missing.db")]) == 0
    assert "no runs yet" in capsys.readouterr().out


# ---------- scrape --sheet ----------

ONE_PAGE = {PAGE_1: PAGE_1_HTML, PAGE_2: LAST_PAGE_HTML}


class BrokenSpreadsheet:
    def worksheet(self, title):
        raise RuntimeError("API is down")


def test_scrape_with_sheet_fills_both_tabs(tmp_path):
    spreadsheet = FakeSpreadsheet()
    args = ["scrape", "--sheet", "--db", str(tmp_path / "test.db")]
    assert main(args, fetcher=FakeFetcher(ONE_PAGE), spreadsheet=spreadsheet) == 0
    assert len(spreadsheet.tabs["Products"].values) == 21  # header + 20 books
    assert len(spreadsheet.tabs["Changes"].values) == 1  # header only


def test_failed_scrape_does_not_touch_the_sheet(tmp_path):
    spreadsheet = FakeSpreadsheet()
    args = ["scrape", "--sheet", "--db", str(tmp_path / "test.db")]
    assert main(args, fetcher=FakeFetcher({}), spreadsheet=spreadsheet) == 1
    assert spreadsheet.tabs == {}


def test_sheet_failure_is_logged_and_keeps_the_exit_code(tmp_path, capsys):
    args = ["scrape", "--sheet", "--db", str(tmp_path / "test.db")]
    assert main(args, fetcher=FakeFetcher(ONE_PAGE), spreadsheet=BrokenSpreadsheet()) == 0
    assert "error: sheet sync failed: RuntimeError: API is down" in capsys.readouterr().err


def test_sheet_without_credentials_stops_before_scraping(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("GOOGLE_SERVICE_ACCOUNT_JSON", raising=False)
    monkeypatch.delenv("PRICEWATCH_SHEET_ID", raising=False)
    fetcher = FakeFetcher(ONE_PAGE)
    assert main(["scrape", "--sheet", "--db", str(tmp_path / "test.db")], fetcher=fetcher) == 2
    assert fetcher.requested == []
    err = capsys.readouterr().err
    assert "--sheet needs PRICEWATCH_SHEET_ID" in err


def test_run_without_products_fails_and_keeps_the_sheet(tmp_path, capsys):
    spreadsheet = FakeSpreadsheet()
    args = ["scrape", "--sheet", "--db", str(tmp_path / "test.db")]
    fetcher = FakeFetcher({PAGE_1: LAST_PAGE_HTML})  # HTTP 200, but no products
    assert main(args, fetcher=fetcher, spreadsheet=spreadsheet) == 1
    assert spreadsheet.tabs == {}
    assert "no products found" in capsys.readouterr().err


def test_permission_error_says_how_to_fix_it(tmp_path, capsys):
    class PrivateSpreadsheet:
        def worksheet(self, title):
            raise PermissionError  # what gspread raises on HTTP 403, with no message

    args = ["scrape", "--sheet", "--db", str(tmp_path / "test.db")]
    assert main(args, fetcher=FakeFetcher(ONE_PAGE), spreadsheet=PrivateSpreadsheet()) == 0
    assert "share the sheet with the service account" in capsys.readouterr().err


def scrape_twice_with_telegram(tmp_path, monkeypatch, send) -> int:
    """Two runs with one price change between them. Returns the second exit code."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    args = ["scrape", "--telegram", "--pages", "1", "--db", str(tmp_path / "test.db")]
    main(args, fetcher=FakeFetcher({PAGE_1: PAGE_1_HTML}), send=send)
    changed = PAGE_1_HTML.replace("51.77", "40.00")
    return main(args, fetcher=FakeFetcher({PAGE_1: changed}), send=send)


def test_telegram_gets_the_changes_but_nothing_on_the_first_run(tmp_path, monkeypatch):
    sent = []

    assert scrape_twice_with_telegram(tmp_path, monkeypatch, lambda *args: sent.append(args)) == 0

    assert len(sent) == 1
    token, chat_id, text = sent[0]
    assert (token, chat_id) == ("token", "42")
    assert "price_down: A Light in the Attic £51.77 -> £40.00" in text


def test_telegram_failure_is_logged_and_keeps_the_exit_code(tmp_path, monkeypatch, capsys):
    def fail(*args):
        raise RuntimeError("chat not found")

    assert scrape_twice_with_telegram(tmp_path, monkeypatch, fail) == 0
    assert "telegram alert failed: chat not found" in capsys.readouterr().err


def test_telegram_without_credentials_stops_before_scraping(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    fetcher = FakeFetcher({PAGE_1: PAGE_1_HTML})

    code = main(["scrape", "--telegram", "--db", str(tmp_path / "test.db")], fetcher=fetcher)

    assert code == 2
    assert fetcher.requested == []
    assert "--telegram needs TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID" in capsys.readouterr().err


def test_unexpected_layout_marks_the_run_failed(tmp_path):
    db = tmp_path / "test.db"
    broken = '<article class="product_pod"></article>'
    result = run_scrape(FakeFetcher({PAGE_1: broken}), str(db), PAGE_1, max_pages=1)
    assert (result.status, result.errors) == ("failed", 1)


def test_currency_is_case_insensitive_in_the_report(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("PRICEWATCH_CURRENCY", "brl")
    db = str(tmp_path / "test.db")
    cheaper = PAGE_1_HTML.replace("£51.77", "£45.00", 1)
    for page in (PAGE_1_HTML, cheaper):
        main(["scrape", "--pages", "1", "--db", db], fetcher=FakeFetcher({PAGE_1: page}))
    main(["diff", "--db", db])
    assert "R$51.77 -> R$45.00" in capsys.readouterr().out


def test_unknown_currency_stops_before_scraping(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("PRICEWATCH_CURRENCY", "XYZ")
    fetcher = FakeFetcher(ONE_PAGE)
    assert main(["scrape", "--db", str(tmp_path / "test.db")], fetcher=fetcher) == 2
    assert fetcher.requested == []
    assert "PRICEWATCH_CURRENCY" in capsys.readouterr().err


def test_empty_currency_means_the_default(tmp_path, monkeypatch):
    monkeypatch.setenv("PRICEWATCH_CURRENCY", "")
    assert main(["diff", "--db", str(tmp_path / "missing.db")]) == 0

import sqlite3
from pathlib import Path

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

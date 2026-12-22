import json

from price_watch.cli import main
from price_watch.models import Product
from price_watch.site_data import build_site_data
from price_watch.storage import connect, finish_run, save_products, start_run


def add_run(conn, when, products, status="ok", pages=1):
    run_id = start_run(conn, when)
    save_products(conn, run_id, products, when)
    finish_run(conn, run_id, status, pages=pages, items=len(products), errors=0, now=when)


def product(price, in_stock=True, title="Book"):
    return Product("p1", title, "https://example.com/p1", price, in_stock)


def test_one_point_per_day_and_the_last_run_of_a_day_wins():
    conn = connect(":memory:")
    add_run(conn, "2026-12-21T09:00:00+00:00", [product(1000)])
    add_run(conn, "2026-12-21T20:00:00+00:00", [product(1100)])
    add_run(conn, "2026-12-22T09:00:00+00:00", [product(900, in_stock=False)])
    data = build_site_data(conn, "BRL")
    assert data["currency"] == "BRL"
    assert [d["date"] for d in data["days"]] == ["2026-12-21", "2026-12-22"]
    assert data["products"][0]["hist"] == [[0, 1100, 1], [1, 900, 0]]


def test_failed_runs_are_ignored():
    conn = connect(":memory:")
    add_run(conn, "2026-12-21T09:00:00+00:00", [product(1000)])
    add_run(conn, "2026-12-22T09:00:00+00:00", [product(1)], status="failed")
    assert len(build_site_data(conn, "GBP")["days"]) == 1


def test_no_run_gives_an_empty_page_not_an_error():
    assert build_site_data(connect(":memory:"), "GBP")["days"] == []


def test_the_data_has_only_catalog_fields():
    conn = connect(":memory:")
    add_run(conn, "2026-12-21T09:00:00+00:00", [product(1000)])
    text = json.dumps(build_site_data(conn, "GBP"))
    assert "example.com" not in text  # product links are not needed by the page
    assert set(build_site_data(conn, "GBP")["products"][0]) == {"id", "title", "hist"}


def test_site_command_writes_data_js(tmp_path, monkeypatch):
    monkeypatch.delenv("PRICEWATCH_CURRENCY", raising=False)
    db = tmp_path / "x.db"
    conn = connect(db)
    add_run(conn, "2026-12-21T09:00:00+00:00", [product(1000, title="</script>")])
    conn.close()
    assert main(["site", "--db", str(db), "--out", str(tmp_path / "out")]) == 0
    text = (tmp_path / "out" / "data.js").read_text(encoding="utf-8")
    assert text.startswith("window.PW_DATA = ")
    assert "</script>" not in text  # a title must not be able to close the script tag

from datetime import date

import pytest

from price_watch.diff import compare
from price_watch.fake_store import CATALOG, backfill, main, render_pages
from price_watch.models import ChangeKind, Snapshot
from price_watch.parser import parse_listing
from price_watch.site_data import build_site_data
from price_watch.storage import connect

BASE_URL = "http://localhost:8000/"


def snapshots(day: int) -> dict[str, Snapshot]:
    """Read one day of the store the same way the scraper does."""
    pages = render_pages(day)
    name: str | None = "page-1.html"
    found: dict[str, Snapshot] = {}
    while name:
        products, next_url = parse_listing(pages[name], BASE_URL + name)
        for p in products:
            found[p.id] = Snapshot(p.id, p.title, p.price_cents, p.in_stock)
        name = next_url.removeprefix(BASE_URL) if next_url else None
    return found


def test_product_links_do_not_depend_on_where_the_store_is_served():
    products, _ = parse_listing(render_pages(1)["page-1.html"], BASE_URL + "page-1.html")

    assert products[0].url == "https://store.example/product-1/index.html"
    assert products[0].id == "product-1"


def test_store_has_two_pages_of_twenty_products():
    assert sorted(render_pages(1)) == ["page-1.html", "page-2.html"]
    assert len(snapshots(1)) == 40


@pytest.mark.parametrize("day", range(1, 121))
def test_every_new_day_shows_every_kind_of_change(day):
    changes = compare(snapshots(day), snapshots(day + 1))

    assert {change.kind for change in changes} == set(ChangeKind)


def test_main_writes_the_pages(tmp_path):
    out = tmp_path / "site"

    assert main(["--day", "2", "--out", str(out)]) == 0
    assert (out / "page-1.html").read_text(encoding="utf-8") == render_pages(2)["page-1.html"]


def test_main_rejects_day_zero(tmp_path, capsys):
    assert main(["--day", "0", "--out", str(tmp_path)]) == 2
    assert "--day must be at least 1" in capsys.readouterr().err


def test_products_are_unique_and_prices_are_in_dollars():
    assert len({title for title, _ in CATALOG}) == len(CATALOG)
    assert "$" in render_pages(1)["page-1.html"]
    assert "R$" not in render_pages(1)["page-1.html"]


def test_prices_do_not_all_move_by_the_same_percentage():
    before, after = snapshots(40), snapshots(47)
    moves = {
        round(after[i].price_cents / before[i].price_cents, 3) for i in before.keys() & after.keys()
    }

    assert len(moves) >= 6


def test_backfill_stores_one_ok_run_per_past_day(tmp_path):
    db = tmp_path / "demo.db"
    backfill(str(db), day=60, days=29, today=date(2026, 12, 22))

    conn = connect(db)
    data = build_site_data(conn, "USD")
    assert len(data["days"]) == 29
    assert (data["days"][0]["date"], data["days"][-1]["date"]) == ("2026-11-23", "2026-12-21")
    last = {p["id"]: p["hist"][-1] for p in data["products"]}
    assert all(last[i][1] == snap.price_cents for i, snap in snapshots(59).items())


def test_backfill_never_touches_an_existing_history(tmp_path):
    db = tmp_path / "demo.db"
    db.write_bytes(b"real history")

    with pytest.raises(FileExistsError):
        backfill(str(db), day=60, days=29, today=date(2026, 12, 22))
    assert db.read_bytes() == b"real history"


def test_main_rejects_a_backfill_before_day_one(tmp_path, capsys):
    assert main(["--day", "5", "--backfill", "5", "--db", str(tmp_path / "x.db")]) == 2
    assert "--backfill" in capsys.readouterr().err

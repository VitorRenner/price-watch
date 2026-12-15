import sqlite3

import pytest

from price_watch.models import Product
from price_watch.storage import connect, finish_run, save_products, start_run

T1 = "2026-12-15T10:00:00+00:00"
T2 = "2026-12-16T10:00:00+00:00"


@pytest.fixture
def conn():
    connection = connect(":memory:")  # fresh in-memory database for each test
    yield connection
    connection.close()


def make_product(id="book-1", title="Book One", price_cents=1000, in_stock=True) -> Product:
    return Product(
        id=id,
        title=title,
        url=f"https://example.com/{id}/index.html",
        price_cents=price_cents,
        in_stock=in_stock,
    )


def count(conn: sqlite3.Connection, table: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


# ---------- schema ----------

def test_connect_creates_tables(conn):
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    tables = {row[0] for row in rows}
    assert {"products", "runs", "price_snapshots"} <= tables


# ---------- runs ----------

def test_start_run_creates_running_run(conn):
    run_id = start_run(conn, T1)
    status, started_at = conn.execute(
        "SELECT status, started_at FROM runs WHERE id = ?", (run_id,)
    ).fetchone()
    assert status == "running"
    assert started_at == T1


def test_finish_run_saves_status_and_counts(conn):
    run_id = start_run(conn, T1)
    finish_run(conn, run_id, status="ok", pages=2, items=40, errors=0, now=T2)
    row = conn.execute(
        "SELECT status, pages, items, errors, finished_at FROM runs WHERE id = ?", (run_id,)
    ).fetchone()
    assert row == ("ok", 2, 40, 0, T2)


# ---------- products and snapshots ----------

def test_save_products_inserts_products_and_snapshots(conn):
    run_id = start_run(conn, T1)
    save_products(conn, run_id, [make_product("a"), make_product("b")], T1)
    assert count(conn, "products") == 2
    assert count(conn, "price_snapshots") == 2


def test_saving_same_run_twice_does_not_duplicate(conn):
    run_id = start_run(conn, T1)
    products = [make_product("a"), make_product("b")]
    save_products(conn, run_id, products, T1)
    save_products(conn, run_id, products, T1)  # a retry must be safe (idempotent)
    assert count(conn, "products") == 2
    assert count(conn, "price_snapshots") == 2


def test_two_runs_keep_price_history(conn):
    run_1 = start_run(conn, T1)
    save_products(conn, run_1, [make_product("a", title="Old title", price_cents=1000)], T1)
    run_2 = start_run(conn, T2)
    save_products(conn, run_2, [make_product("a", title="New title", price_cents=900)], T2)

    assert count(conn, "products") == 1
    prices = conn.execute(
        "SELECT price_cents FROM price_snapshots WHERE product_id = 'a' ORDER BY run_id"
    ).fetchall()
    assert prices == [(1000,), (900,)]

    title, first_seen, last_seen = conn.execute(
        "SELECT title, first_seen, last_seen FROM products WHERE id = 'a'"
    ).fetchone()
    assert title == "New title"  # latest title wins
    assert first_seen == T1  # first_seen never changes
    assert last_seen == T2  # last_seen moves forward
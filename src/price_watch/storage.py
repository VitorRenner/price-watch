import sqlite3
from pathlib import Path

from price_watch.models import Product, Snapshot

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    pages INTEGER NOT NULL DEFAULT 0,
    items INTEGER NOT NULL DEFAULT 0,
    errors INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS price_snapshots (
    product_id TEXT NOT NULL REFERENCES products(id),
    run_id INTEGER NOT NULL REFERENCES runs(id),
    price_cents INTEGER NOT NULL,
    in_stock INTEGER NOT NULL,
    captured_at TEXT NOT NULL,
    PRIMARY KEY (product_id, run_id)
);
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Open the database, turn on foreign keys and create the tables if needed."""
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def start_run(conn: sqlite3.Connection, now: str) -> int:
    """Register a new scrape run and return its id."""
    with conn:
        cursor = conn.execute(
            "INSERT INTO runs (started_at, status) VALUES (?, 'running')", (now,)
        )
    return cursor.lastrowid


def finish_run(
    conn: sqlite3.Connection,
    run_id: int,
    status: str,
    pages: int,
    items: int,
    errors: int,
    now: str,
) -> None:
    """Close a run with its final status and counters."""
    with conn:
        conn.execute(
            "UPDATE runs SET status = ?, pages = ?, items = ?, errors = ?, finished_at = ? "
            "WHERE id = ?",
            (status, pages, items, errors, now, run_id),
        )


def save_products(
    conn: sqlite3.Connection, run_id: int, products: list[Product], now: str
) -> None:
    """Upsert products and store one price snapshot per product for this run."""
    with conn:  # one transaction: all rows are saved, or none
        for p in products:
            conn.execute(
                "INSERT INTO products (id, title, url, first_seen, last_seen) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET "
                "title = excluded.title, url = excluded.url, last_seen = excluded.last_seen",
                (p.id, p.title, p.url, now, now),
            )
            conn.execute(
                "INSERT OR IGNORE INTO price_snapshots "
                "(product_id, run_id, price_cents, in_stock, captured_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (p.id, run_id, p.price_cents, int(p.in_stock), now),
            )

def get_run(conn: sqlite3.Connection, run_id: int) -> tuple[str, int] | None:
    """Return (status, pages) for a run, or None if it doesn't exist."""
    row = conn.execute("SELECT status, pages FROM runs WHERE id = ?", (run_id,)).fetchone()
    return (row[0], row[1]) if row else None


def latest_run_id(conn: sqlite3.Connection) -> int | None:
    """Return the id of the most recent run, or None if there are no runs."""
    return conn.execute("SELECT MAX(id) FROM runs").fetchone()[0]


def previous_ok_run_id(conn: sqlite3.Connection, run_id: int) -> int | None:
    """Return the last successful run before run_id (failed runs are skipped)."""
    row = conn.execute(
        "SELECT id FROM runs WHERE id < ? AND status = 'ok' ORDER BY id DESC LIMIT 1",
        (run_id,),
    ).fetchone()
    return row[0] if row else None


def snapshots_for_run(conn: sqlite3.Connection, run_id: int) -> dict[str, Snapshot]:
    """Return every product saved in one run, keyed by product id."""
    rows = conn.execute(
        "SELECT s.product_id, p.title, s.price_cents, s.in_stock "
        "FROM price_snapshots s JOIN products p ON p.id = s.product_id "
        "WHERE s.run_id = ?",
        (run_id,),
    ).fetchall()
    return {
        product_id: Snapshot(product_id, title, price_cents, bool(in_stock))
        for product_id, title, price_cents, in_stock in rows
    }


def ok_runs(conn: sqlite3.Connection) -> list[tuple[int, int, str]]:
    """Return (id, pages, finished_at) for every successful run, oldest first."""
    return conn.execute(
        "SELECT id, pages, finished_at FROM runs WHERE status = 'ok' ORDER BY id"
    ).fetchall()


def products_for_run(conn: sqlite3.Connection, run_id: int) -> list[Product]:
    """Return the catalog as saved in one run, ordered by title."""
    rows = conn.execute(
        "SELECT p.id, p.title, p.url, s.price_cents, s.in_stock "
        "FROM price_snapshots s JOIN products p ON p.id = s.product_id "
        "WHERE s.run_id = ? ORDER BY p.title, p.id",
        (run_id,),
    ).fetchall()
    return [
        Product(product_id, title, url, price_cents, bool(in_stock))
        for product_id, title, url, price_cents, in_stock in rows
    ]

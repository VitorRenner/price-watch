"""Build the data file read by the static dashboard (site/index.html)."""

import json
import sqlite3
from datetime import UTC, datetime

from price_watch.storage import ok_runs, snapshots_for_run


def build_site_data(conn: sqlite3.Connection, currency: str) -> dict:
    """One point per product per UTC day (the last ok run of that day), nothing else."""
    run_of_day: dict[str, tuple[int, int]] = {}
    for run_id, pages, finished_at in ok_runs(conn):  # oldest first: a later run overrides
        run_of_day[finished_at[:10]] = (run_id, pages)

    dates = sorted(run_of_day)
    products: dict[str, dict] = {}
    for day, date in enumerate(dates):
        for snap in snapshots_for_run(conn, run_of_day[date][0]).values():
            entry = products.setdefault(snap.product_id, {"id": snap.product_id, "hist": []})
            entry["title"] = snap.title
            entry["hist"].append([day, snap.price_cents, int(snap.in_stock)])
    return {
        "currency": currency,
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "days": [{"date": d, "pages": run_of_day[d][1]} for d in dates],
        "products": [
            {"id": p["id"], "title": p["title"], "hist": p["hist"]}
            for p in sorted(products.values(), key=lambda p: p["id"])
        ],
    }


def to_script(data: dict) -> str:
    """A .js file works from file:// and from GitHub Pages; '<' is escaped so a title
    like '</script>' cannot break out of the page."""
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return f"window.PW_DATA = {body};\n"

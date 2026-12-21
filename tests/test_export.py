import csv

from openpyxl import load_workbook

from price_watch.cli import main
from price_watch.export import export_files
from price_watch.models import Product
from price_watch.storage import connect, finish_run, save_products, start_run

NOW = "2026-12-21T10:00:00+00:00"


def db_with(title: str):
    conn = connect(":memory:")
    run_id = start_run(conn, NOW)
    save_products(conn, run_id, [Product("p1", title, "https://example.com/p1", 5177, True)], NOW)
    finish_run(conn, run_id, "ok", pages=1, items=1, errors=0, now=NOW)
    return conn


def test_writes_workbook_and_csv_files(tmp_path):
    paths = export_files(db_with("Book One"), tmp_path, "BRL")
    assert sorted(p.name for p in paths) == ["changes.csv", "price_watch.xlsx", "products.csv"]
    book = load_workbook(tmp_path / "price_watch.xlsx")
    assert book.sheetnames == ["Products", "Changes"]
    assert book["Products"]["B1"].value == "price_brl"
    assert book["Products"]["B2"].value == 51.77


def test_titles_never_become_formulas(tmp_path):
    export_files(db_with("=1+1"), tmp_path)
    cell = load_workbook(tmp_path / "price_watch.xlsx")["Products"]["A2"]
    assert (cell.value, cell.data_type) == ("=1+1", "s")
    with (tmp_path / "products.csv").open(encoding="utf-8-sig", newline="") as file:
        assert list(csv.reader(file))[1][0] == "'=1+1"


def test_control_characters_do_not_break_the_export(tmp_path):
    export_files(db_with("Bad\x07Title"), tmp_path)
    assert load_workbook(tmp_path / "price_watch.xlsx")["Products"]["A2"].value == "BadTitle"


def test_export_without_database_creates_nothing(tmp_path, capsys):
    db, out = tmp_path / "missing.db", tmp_path / "out"
    assert main(["export", "--db", str(db), "--out", str(out)]) == 0
    assert "no ok run yet, nothing to export" in capsys.readouterr().out
    assert not db.exists() and not out.exists()


def test_export_to_an_unwritable_path_returns_1(tmp_path, capsys):
    db = tmp_path / "test.db"
    conn = connect(db)
    run_id = start_run(conn, NOW)
    finish_run(conn, run_id, "ok", pages=1, items=0, errors=0, now=NOW)
    conn.close()
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert main(["export", "--db", str(db), "--out", str(blocker)]) == 1
    assert "error: export failed" in capsys.readouterr().err


def test_export_of_a_file_that_is_not_a_database_returns_1(tmp_path, capsys):
    db = tmp_path / "test.db"
    db.write_text("not a database " * 100)
    assert main(["export", "--db", str(db), "--out", str(tmp_path / "out")]) == 1
    assert "error: export failed" in capsys.readouterr().err

# Exportação CSV/Excel e outras moedas: plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** ler preços em GBP, BRL, USD e EUR sem gravar valor errado, falhar com clareza em layout inesperado e exportar os resultados em `.xlsx` e `.csv`.

**Architecture:** a leitura continua em `parser.py`; um módulo novo `money.py` define a moeda; um módulo novo `export.py` reaproveita `product_rows` e `change_rows` de `sheets.py`.

**Tech Stack:** Python 3.12, httpx, BeautifulSoup, SQLite, openpyxl (novo), pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-12-21-exportacao-e-moedas-design.md`

## Global Constraints

- `PRICEWATCH_CURRENCY`: `GBP` (padrão), `BRL`, `USD`, `EUR`. Sem conversão cambial.
- Com o padrão, saída, colunas e demo ficam idênticas às atuais.
- Única dependência nova: `openpyxl`.
- Fora do escopo: entrada por planilha, e-mail, front-end, sites novos, Playwright, troca do SQLite.
- README e mensagens do programa em inglês, como o resto do projeto.
- **Commits são do Vitor:** não commitar; ao fim de cada tarefa, entregar os comandos.
- Cada tarefa termina com `uv run pytest` e `uv run ruff check .` limpos.

## Review Focus

1. Texto com dois números (`10x R$ 5,90`, `£10 £8`): deve falhar, não juntar os dígitos (Tarefa 1).
2. `PRICEWATCH_CURRENCY=brl` ou `XYZ`: minúsculas valem; desconhecida sai com código 2 antes de coletar (Tarefa 3).
3. Título com caractere de controle: a exportação não pode quebrar (Tarefa 4).
4. Arquivo de saída que não pode ser gravado (aberto no Excel, pasta que é um arquivo): mensagem e código 1, sem traceback (Tarefa 4).
5. Banco inexistente no `export`: não criar o banco nem a pasta (Tarefa 4).

---

### Task 1: leitura de preços

**Files:**
- Modify: `src/price_watch/parser.py` (`to_cents`)
- Test: `tests/test_parser.py`

**Interfaces:**
- Produces: `to_cents(text: str) -> int` (assinatura inalterada).

- [ ] **Step 1: testes que falham**

```python
@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("£51.77", 5177), ("R$ 59,90", 5990), ("R$ 1.234,56", 123456),
        ("US$ 1,299.00", 129900), ("$1,234,567.8", 123456780), ("€ 12,50", 1250),
        ("R$ 1.234", 123400), ("£7", 700),
    ],
)
def test_to_cents_reads_each_format(text, cents):
    assert to_cents(text) == cents


@pytest.mark.parametrize(
    "text", ["", "abc", "10x R$ 5,90", "£10 £8", "1.23.45", "0.999", "51.7700", "1,234,56"]
)
def test_to_cents_refuses_ambiguous_text(text):
    with pytest.raises(ValueError):
        to_cents(text)
```

- [ ] **Step 2:** `uv run pytest tests/test_parser.py` → FAIL (`R$ 59,90` dá 599000).
- [ ] **Step 3: implementar**

Exigir exatamente um trecho `\d[\d.,]*` no texto e validá-lo com:

```python
NUMBER = re.compile(
    r"(?P<int>[1-9]\d{0,2}(?:(?P<sep>[.,])\d{3})(?:(?P=sep)\d{3})*|\d+)"
    r"(?:(?!(?P=sep))[.,](?P<dec>\d{1,2}))?"
)
```

Usar `fullmatch`. Os centavos são `int` sem separadores vezes 100, mais `dec` completado à direita
até 2 dígitos. A expressão foi conferida contra todos os casos do Step 1.

- [ ] **Step 4:** `uv run pytest tests/test_parser.py` → PASS.
- [ ] **Step 5:** entregar ao Vitor: `git add src/price_watch/parser.py tests/test_parser.py && git commit -m "fix: read BRL, USD and EUR prices and refuse ambiguous text"`

### Task 2: layout inesperado

**Files:**
- Modify: `src/price_watch/parser.py` (`parse_listing`)
- Test: `tests/test_parser.py`, `tests/test_cli.py`

**Interfaces:**
- Produces: `parse_listing` levanta `ValueError("unexpected page layout: ...")` quando falta link, `href`, `title`, preço ou disponibilidade. O `run_scrape` já captura `ValueError`.

- [ ] **Step 1: testes que falham**

```python
# tests/test_parser.py
def test_card_without_price_is_a_value_error():
    html = '<article class="product_pod"><h3><a href="a/b/c" title="x">x</a></h3></article>'
    with pytest.raises(ValueError, match="unexpected page layout"):
        parse_listing(html, PAGE_URL)


# tests/test_cli.py
def test_unexpected_layout_marks_the_run_failed(tmp_path):
    db = tmp_path / "test.db"
    broken = '<article class="product_pod"></article>'
    result = run_scrape(FakeFetcher({PAGE_1: broken}), str(db), PAGE_1, max_pages=1)
    assert (result.status, result.errors) == ("failed", 1)
```

- [ ] **Step 2:** `uv run pytest` → FAIL com `AttributeError`/`TypeError`.
- [ ] **Step 3: implementar** a checagem de cada elemento antes do uso.
- [ ] **Step 4:** `uv run pytest` → PASS.
- [ ] **Step 5:** `git add src/price_watch/parser.py tests/test_parser.py tests/test_cli.py && git commit -m "fix: fail the run on an unexpected page layout"`

### Task 3: moeda configurável

**Files:**
- Create: `src/price_watch/money.py`
- Modify: `src/price_watch/diff.py`, `cli.py`, `telegram.py`, `sheets.py`, `.env.example`
- Modify: `.github/workflows/daily.yml` apenas se necessário (com o padrão, não é)
- Test: `tests/test_diff.py`, `tests/test_cli.py`, `tests/test_sheets.py`

**Interfaces:**
- Produces:
  - `money.SYMBOLS = {"GBP": "£", "BRL": "R$", "USD": "US$", "EUR": "€"}`
  - `money.current_currency() -> str`: lê `PRICEWATCH_CURRENCY`, padrão `GBP`, em maiúsculas; desconhecida levanta `ValueError`
  - `diff.format_price(cents: int | None, currency: str = "GBP") -> str`
  - `telegram.build_message(changes, currency: str = "GBP") -> str`
  - `sheets.products_header(currency) -> list[str]` e `sheets.changes_header(currency) -> list[str]` (substituem as constantes)
  - `sheets.sync(spreadsheet, conn, currency: str = "GBP") -> None`

- [ ] **Step 1: testes que falham**

```python
# tests/test_diff.py
def test_format_price_uses_the_currency_symbol():
    assert format_price(123456, "BRL") == "R$1234.56"
    assert format_price(5177) == "£51.77"


# tests/test_sheets.py (importar products_header e changes_header)
def test_headers_name_the_currency():
    assert products_header("BRL")[1] == "price_brl"
    assert changes_header("BRL")[3:] == ["old_price_brl", "new_price_brl"]


# tests/test_cli.py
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
```

- [ ] **Step 2:** `uv run pytest` → FAIL.
- [ ] **Step 3: implementar.** `main` chama `current_currency()` uma vez, antes de qualquer coleta, e repassa o valor. Trocar os usos das constantes nos testes por `products_header("GBP")` e `changes_header("GBP")`. Documentar a variável em `.env.example`.
- [ ] **Step 4:** `uv run pytest && uv run ruff check .` → PASS.
- [ ] **Step 5:** `git add src tests .env.example && git commit -m "feat: choose the currency with PRICEWATCH_CURRENCY"`

### Task 4: comando `export`

**Files:**
- Create: `src/price_watch/export.py`, `tests/test_export.py`
- Modify: `src/price_watch/cli.py`, `pyproject.toml`, `uv.lock` (`uv add openpyxl`), `.gitignore` (`export/`), `README.md`

**Interfaces:**
- Consumes: `ok_runs`, `products_for_run`, `product_rows`, `change_rows`, `products_header`, `changes_header`.
- Produces:
  - `export.export_files(conn, out_dir: Path, currency: str = "GBP") -> list[Path]`: `[]` sem execução `ok`, sem criar a pasta
  - CLI: `price-watch export [--db PATH] [--out DIR]`, `--out` padrão `export`

- [ ] **Step 1: testes que falham**

```python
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
```

- [ ] **Step 2:** `uv add openpyxl`, depois `uv run pytest tests/test_export.py` → FAIL (módulo não existe).
- [ ] **Step 3: implementar.** CSV em `utf-8-sig`. Em todo `str`: remover `openpyxl.cell.cell.ILLEGAL_CHARACTERS_RE`; no xlsx, forçar `cell.data_type = "s"`; no CSV, prefixar `'` se começar com `=`, `+`, `-`, `@`, tab ou CR. Colunas de preço com `number_format = "0.00"`. A CLI captura `OSError`.
- [ ] **Step 4:** `uv run pytest && uv run ruff check .` → PASS.
- [ ] **Step 5: README.** Seção "Export to Excel and CSV", `PRICEWATCH_CURRENCY` na tabela de configuração, `export.py` e `money.py` na arquitetura, e corrigir "Adapting it to another store" (preços não são mais só em libras). Avisar que o Excel em pt-BR abre melhor o `.xlsx` que o CSV.
- [ ] **Step 6:** rodar a demo do README e `uv run price-watch export --db data/demo.db`; conferir os três arquivos.
- [ ] **Step 7:** `git add src tests pyproject.toml uv.lock .gitignore README.md && git commit -m "feat: export products and changes to Excel and CSV"`

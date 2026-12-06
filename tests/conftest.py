import csv
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.models.columns import ACCOUNTS, TRANSACTIONS
from src.services.excel_service import ExcelService

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "analytics"


def _coerce(field: str):
    """
    Restores a CSV field to the type Graph would have sent.
    Input: one raw CSV cell as text.
    Output: int or float for numeric cells, "" for an empty cell, the text otherwise.
    Graph sends numbers as numbers and blank cells as empty strings; a CSV holds
    everything as text, so without this the fixture would feed serial dates in as
    strings and every date comparison would silently fail.
    """
    if field == "":
        return ""
    try:
        return int(field)
    except ValueError:
        pass
    try:
        return float(field)
    except ValueError:
        return field


def _load_table(path: Path, columns: dict) -> list:
    """
    Loads one fixture sheet from CSV.
    Input: the CSV path and the column map the table must match (TRANSACTIONS or ACCOUNTS).
    Output: rows of cells, positionally identical to what Graph returns.
    Fails when the header names a known column at the wrong index, so the fixture also
    guards the column map itself.
    """
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        for index, name in enumerate(header):
            assert columns.get(name, index) == index, (
                f"{path.name}: column {name!r} is at index {index}, "
                f"but the model expects {columns[name]}"
            )
        return [[_coerce(cell) for cell in row] for row in reader]


@pytest.fixture
def excel_service() -> ExcelService:
    """
    Builds an ExcelService backed by the fixture workbook.
    Input: none. The workbook lives in tests/fixtures/analytics/ as CSV sheets whose
    shapes match the Accounts and Transactions tables.
    Output: an ExcelService whose get_table_rows is the only replaced method. Graph's
    transport is faked; Account/Transaction parsing, Perspective and analytics all run
    for real.
    """
    svc = ExcelService.__new__(ExcelService)
    svc.file_path = "fixtures/Expenses.xlsx"
    svc._categories_cache = {}
    svc._columns_cache = {}
    svc._account_types_cache = {}
    svc._accounts_cache = None
    svc._account_currencies_cache = None
    svc._exchange_rates_cache = None
    svc._table_rows_cache = {}

    tables = {
        "Accounts": _load_table(FIXTURES / "accounts.csv", ACCOUNTS),
        "Transactions": _load_table(FIXTURES / "transactions.csv", TRANSACTIONS),
    }
    svc.get_table_rows = lambda table_name, force_refresh=False: tables.get(table_name, [])
    return svc

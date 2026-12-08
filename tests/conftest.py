import csv
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.models.columns import ACCOUNTS, TRANSACTIONS
from src.services.excel_service import ExcelService

FIXTURES_ROOT = Path(__file__).resolve().parent / "fixtures"
FIXTURES = FIXTURES_ROOT / "analytics"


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


def _load_classification(path: Path) -> list:
    """
    Loads one single-column classification sheet (RecievableTable.csv and friends).
    Input: the CSV path; its first row is a header such as "Account".
    Output: one-cell rows, which is what get_account_types reads.
    """
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        next(reader)
        return [[_coerce(row[0])] for row in reader if row]


def _load_aliases(path: Path) -> list:
    """
    Loads the DescriptionAliases sheet.
    Input: the CSV path; its first row is a header such as "description,group".
    Output: two-cell rows, which is what get_description_aliases reads.
    """
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        next(reader)
        return [[_coerce(cell) for cell in row] for row in reader if row]


def build_fixture_service(directory: Path) -> ExcelService:
    """
    Builds an ExcelService backed by one directory of CSV sheets.
    Input: a directory holding accounts.csv, transactions.csv and any <Name>Table.csv
    classification list.
    Output: an ExcelService whose get_table_rows is the only replaced method. Graph's
    transport is faked; Account/Transaction parsing, Perspective and analytics all run
    for real.
    """
    tables = {
        "Accounts": _load_table(directory / "accounts.csv", ACCOUNTS),
        "Transactions": _load_table(directory / "transactions.csv", TRANSACTIONS),
    }
    for path in directory.glob("*Table.csv"):
        tables[path.stem] = _load_classification(path)
    if (directory / "DescriptionAliases.csv").exists():
        tables["DescriptionAliases"] = _load_aliases(directory / "DescriptionAliases.csv")

    svc = ExcelService.__new__(ExcelService)
    svc.file_path = "fixtures/Expenses.xlsx"
    svc._categories_cache = {}
    svc._columns_cache = {}
    svc._account_types_cache = None
    svc._accounts_cache = None
    svc._account_currencies_cache = None
    svc._exchange_rates_cache = None
    svc._table_rows_cache = {}
    svc.get_table_rows = lambda table_name, force_refresh=False: tables.get(table_name, [])
    return svc


@pytest.fixture
def excel_service() -> ExcelService:
    """
    Builds an ExcelService backed by the analytics fixture workbook.
    Input: none. The workbook lives in tests/fixtures/analytics/ as CSV sheets whose
    shapes match the Accounts and Transactions tables.
    Output: an ExcelService whose get_table_rows is the only replaced method. Graph's
    transport is faked; Account/Transaction parsing, Perspective and analytics all run
    for real.
    """
    return build_fixture_service(FIXTURES)


@pytest.fixture
def running_balance_service() -> ExcelService:
    """
    Builds an ExcelService backed by the running-balance fixture workbook.
    Input: none. tests/fixtures/running_balance/ holds one receivable account in
    RecievableTable.csv plus its five transactions.
    Output: an ExcelService over that workbook, same seam as excel_service, so an account's
    kind comes from the classification sheet rather than being asserted by the test.
    """
    return build_fixture_service(FIXTURES_ROOT / "running_balance")


@pytest.fixture
def aliases_service() -> ExcelService:
    """
    Builds an ExcelService backed by the alias fixture workbook.
    Input: none. tests/fixtures/aliases/ holds one account, four transactions and a
    DescriptionAliases sheet naming two of those descriptions as one group.
    Output: an ExcelService over that workbook, same seam as excel_service, so the alias
    table is read by the real get_description_aliases rather than handed to the test.
    """
    return build_fixture_service(FIXTURES_ROOT / "aliases")

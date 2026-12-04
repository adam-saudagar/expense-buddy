import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.services.excel_service import ExcelService

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "analytics"


@pytest.fixture
def excel_service() -> ExcelService:
    """
    Builds an ExcelService backed by the fixture workbook.
    Input: none. The workbook lives in tests/fixtures/analytics/ as JSON rows in the
    exact shape Graph returns.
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
        "Accounts": json.loads((FIXTURES / "accounts.json").read_text()),
        "Transactions": json.loads((FIXTURES / "transactions.json").read_text()),
    }
    svc.get_table_rows = lambda table_name, force_refresh=False: tables.get(table_name, [])
    return svc

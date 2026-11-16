"""Regression tests for compute_budget_overview on workbooks without budget data.

A workbook whose Transactions rows carry no numeric budget_left made
compute_budget_overview subtract None, so /analytics raised TypeError and 500'd.
These tests need no workbook and no credentials.
"""

from src.core.utils import get_current_date
from src.web.analytics_service import compute_budget_overview


def _tx(description: str, amount_eur: float, budget_left=None, allowance=None, serial: int = 46000) -> dict:
    """
    Builds one transaction dict shaped like ExcelService.get_viewer_transactions output.

    Input: description, EUR amount, optional budget cells, and an Excel serial date.
    Output: a dict the analytics functions accept.
    """
    return {
        "date": get_current_date(),
        "serial_date": serial,
        "description": description,
        "type": "Expense",
        "category": "Groceries",
        "amount": amount_eur,
        "amount_eur": amount_eur,
        "budget_left": budget_left,
        "budget_allowance": allowance,
    }


def test_survives_rows_without_a_budget_left_cell():
    overview = compute_budget_overview([_tx("Coffee", 12.0), _tx("Rent", 300.0)])
    assert overview["budget_left"] == 0.0
    assert overview["total_spent_eur"] == 0.0
    assert overview["status"] in ("safe", "warning", "danger")


def test_defaults_missing_budget_left_to_zero_when_an_allowance_exists():
    overview = compute_budget_overview([_tx("Coffee", 12.0, allowance=500.0)])
    assert overview["budget_allowance"] == 500.0
    assert overview["budget_left"] == 0.0


def test_still_prefers_the_latest_numeric_budget_left():
    transactions = [
        _tx("Older", 1.0, budget_left=100.0, serial=46000),
        _tx("Newer", 2.0, budget_left=80.0, allowance=500.0, serial=46001),
    ]
    overview = compute_budget_overview(transactions)
    assert overview["budget_left"] == 80.0
    assert overview["total_spent_eur"] == 420.0

"""Append-and-observe tests for the write paths.

These are the only tests that mutate the workbook, and they run exclusively
against the throwaway copy: `graph_client` has no delete call, so every assertion
here is relative to a count taken earlier in the same test.
"""

import time

import pytest

from src.core.utils import excel_serial_to_date, get_current_date

pytestmark = pytest.mark.write


def test_expense_row_cells(service, marker):
    category = _pick(service.get_categories(force_refresh=True), "expense categories")
    account = _pick(service.get_accounts(force_refresh=True), "accounts")
    before = _row_count(service)
    description = f"[TEST] expense {marker}"
    service.add_expense_transaction(get_current_date(), description, category, account, 1.23)
    rows = _wait_for_rows(service, lambda r: len(r) == before + 1)
    assert len(rows) == before + 1
    added = [r for r in rows if len(r) > 1 and str(r[1]).strip() == description]
    assert len(added) == 1, "appended row not found exactly once"
    row = added[0]
    assert str(row[2]).strip() == "Expense"
    assert str(row[3]).strip() == category
    assert str(row[4]).strip() == account
    assert _cell(row, 6) == pytest.approx(1.23, abs=0.01)


def test_income_row_cells(service, marker):
    category = _pick(service.get_income_categories(force_refresh=True), "income categories")
    account = _pick(service.get_accounts(force_refresh=True), "accounts")
    before = _row_count(service)
    description = f"[TEST] income {marker}"
    service.add_income_transaction(get_current_date(), description, category, account, 2.00)
    rows = _wait_for_rows(service, lambda r: len(r) == before + 1)
    assert len(rows) == before + 1
    row = _find(rows, description)
    assert str(row[2]).strip() == "Income"
    assert str(row[5]).strip() == account
    assert _cell(row, 6) == pytest.approx(2.00, abs=0.01)


def test_transfer_row_cells(service, marker):
    accounts = service.get_accounts(force_refresh=True)
    if len(accounts) < 2:
        pytest.skip("workbook copy needs at least two accounts for a transfer")
    currencies = service.get_account_currencies(force_refresh=True)
    category = _pick(service.get_transfer_categories(force_refresh=True), "transfer categories")
    source, destination = accounts[0], accounts[1]
    target = 3.00 if currencies.get(source) != currencies.get(destination) else None
    before = _row_count(service)
    description = f"[TEST] transfer {marker}"
    service.add_transfer_transaction(
        get_current_date(), description, category, source, destination, 3.00, target_amount=target
    )
    rows = _wait_for_rows(service, lambda r: len(r) == before + 1)
    assert len(rows) == before + 1
    row = _find(rows, description)
    assert str(row[2]).strip() == "Transfer"
    assert str(row[4]).strip() == source
    assert str(row[5]).strip() == destination


def test_backdated_row_is_inserted_chronologically(service, marker):
    rows = service.get_table_rows("Transactions", force_refresh=True)
    serials = sorted(
        int(r[0]) for r in rows if r and isinstance(r[0], (int, float)) and 30000 <= r[0] <= 75000
    )
    if len(serials) < 2 or serials[0] == serials[-1]:
        pytest.skip("workbook copy needs at least two distinct transaction dates")
    # A date strictly inside the existing range: _insert_transaction_row appends when
    # nothing older exists, so a date before the oldest row would never exercise placement.
    target_serial = serials[len(serials) // 2]
    while target_serial in serials and target_serial > serials[0]:
        target_serial -= 1
    account = _pick(service.get_accounts(force_refresh=True), "accounts")
    category = _pick(service.get_categories(force_refresh=True), "expense categories")
    description = f"[TEST] backdated {marker}"
    service.add_expense_transaction(
        excel_serial_to_date(target_serial), description, category, account, 0.50
    )
    refreshed = _wait_for_rows(
        service, lambda r: any(len(x) > 1 and str(x[1]).strip() == description for x in r)
    )
    index = next(i for i, r in enumerate(refreshed) if len(r) > 1 and str(r[1]).strip() == description)
    assert index < len(refreshed) - 1, "row was appended instead of placed chronologically"
    assert refreshed[index][0] == target_serial
    assert refreshed[index][0] < serials[-1]


def test_appended_rows_carry_the_test_marker(service):
    rows = service.get_table_rows("Transactions", force_refresh=True)
    marked = [str(r[1]) for r in rows if len(r) > 1 and str(r[1]).startswith("[TEST]")]
    assert all(description.startswith("[TEST] ") for description in marked)


def _wait_for_rows(service, predicate, timeout: float = 45.0, interval: float = 2.0) -> list:
    """
    Polls the Transactions table until an append becomes visible.

    Input: the service, a predicate over the row list, and timeout/interval in seconds.
    Output: the rows once the predicate holds, or the last read when it times out.
    Microsoft Graph reads are not guaranteed to observe an append immediately, so a
    single forced refresh right after a write can legitimately return the old table.
    """
    deadline = time.monotonic() + timeout
    rows = service.get_table_rows("Transactions", force_refresh=True)
    while not predicate(rows) and time.monotonic() < deadline:
        time.sleep(interval)
        rows = service.get_table_rows("Transactions", force_refresh=True)
    return rows


def _row_count(service) -> int:
    """
    Counts the rows currently in the Transactions table.

    Input: the ExcelService bound to the workbook copy.
    Output: the row count, read fresh so a just-appended row is included.
    """
    return len(service.get_table_rows("Transactions", force_refresh=True))


def _pick(values: list, what: str):
    """
    Returns the first value of a workbook-driven list.

    Input: the list and a human-readable name for what it holds.
    Output: its first element; skips the test when the copy has none.
    """
    if not values:
        pytest.skip(f"workbook copy has no {what}")
    return values[0]


def _find(rows: list, description: str):
    """
    Returns the single row carrying a given description.

    Input: workbook rows and the description to look for.
    Output: the matching row, or an assertion failure when it is not unique.
    """
    matches = [row for row in rows if len(row) > 1 and str(row[1]).strip() == description]
    assert len(matches) == 1, "appended row not found exactly once"
    return matches[0]


def _cell(row: list, index: int) -> float | None:
    """
    Coerces a workbook cell to a number.

    Input: a workbook row and a column index.
    Output: the value as float (accepting numeric strings), or None.
    """
    value = row[index] if index < len(row) else None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None

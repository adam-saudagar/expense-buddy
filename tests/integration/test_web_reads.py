"""Reconciles the web layer against the rows the workbook actually contains.

Balances are Excel formulas, so every expectation here is derived from a fresh
read of the same workbook inside the same test — there are no hardcoded money
values anywhere in this module.
"""

import calendar
from collections import defaultdict
from datetime import datetime

import pytest

from src.core.utils import get_current_date
from src.services.excel_service import ExcelService
from src.web.analytics_service import (
    compute_budget_overview,
    compute_monthly_cashflow_series,
    compute_net_worth_series,
)
from src.web.helpers import compute_currency_totals, filter_and_paginate_transactions


def _admin_context(service) -> tuple[list, list, dict]:
    """
    Builds the inputs the admin analytics route uses.

    Input: the ExcelService bound to the workbook.
    Output: (accounts, transactions, rates) — the same three values, built the
    same way, as `src/web/routes/analytics.py`.
    """
    accounts = service.get_viewer_accounts("admin", force_refresh=True)
    transactions = service.get_viewer_transactions(
        [a["name"] for a in accounts], is_admin=True, force_refresh=True
    )
    return accounts, transactions, service.get_exchange_rates(force_refresh=True)


def test_currency_totals_balance_matches_accounts_table(service):
    accounts, _, _ = _admin_context(service)
    totals = compute_currency_totals(accounts, is_admin=True)
    expected = defaultdict(float)
    for row in service.get_table_rows("Accounts", force_refresh=True):
        balance = ExcelService._parse_balance(row[5] if len(row) > 5 else None)
        if balance is None:
            continue
        expected[str(row[1]).strip() if len(row) > 1 and row[1] else "EUR"] += balance
    for currency, amount in expected.items():
        assert abs(totals[currency]["balance"] - amount) < 0.01, currency


def test_admin_viewer_net_equals_balance(service):
    accounts, _, _ = _admin_context(service)
    for currency, data in compute_currency_totals(accounts, is_admin=True).items():
        assert data["viewer_net"] == pytest.approx(data["balance"])
        assert data["label"] in ("Settled", "Net Surplus", "Net Deficit")


def test_viewer_net_deducts_receivables_and_payables(service):
    viewers = [
        v["username"]
        for v in service.get_viewers(force_refresh=True)
        if v["username"].lower() != "admin"
    ]
    if not viewers:
        pytest.skip("workbook has no non-admin viewers")
    accounts = service.get_viewer_accounts(viewers[0], force_refresh=True)
    totals = compute_currency_totals(accounts, is_admin=False)
    for currency, data in totals.items():
        due = sum(
            a["current_balance"]
            for a in accounts
            if a["currency"] == currency and a["account_type"] in ("recievable", "payable")
        )
        assert data["viewer_net"] == pytest.approx(data["balance"] - 2 * due)


def test_net_worth_series_is_well_formed(service):
    accounts, transactions, rates = _admin_context(service)
    data = compute_net_worth_series(accounts, transactions, rates)
    assert len(data["dates"]) == len(data["net_worth"])
    assert len(data["dates"]) == len(data["assets"]) == len(data["liabilities"])
    if data["dates"]:
        assert data["current_net_worth"] == pytest.approx(data["net_worth"][-1])


def test_cashflow_series_lengths_match(service):
    _, transactions, _ = _admin_context(service)
    data = compute_monthly_cashflow_series(transactions, months_limit=12)
    assert len(data["months"]) == len(data["labels"])
    assert len(data["months"]) == len(data["income"]) == len(data["expense"]) == len(data["net"])
    for income, expense, net in zip(data["income"], data["expense"], data["net"]):
        assert net == pytest.approx(income - expense, abs=0.01)


# NOTE: this test is the messenger for a pre-existing bug in
# src/web/analytics_service.py: compute_budget_overview() subtracts a None budget_left
# whenever no Transactions row carries a numeric column-11 value, so /analytics 500s.
# If it fails on a real workbook, fix the service, not this test.
def test_budget_overview_reports_current_month_shape(service):
    _, transactions, _ = _admin_context(service)
    overview = compute_budget_overview(transactions)
    today = datetime.strptime(get_current_date(), "%Y-%m-%d").date()
    assert overview["days_in_month"] == calendar.monthrange(today.year, today.month)[1]
    assert overview["day_of_month"] == today.day
    assert overview["total_spent_eur"] >= 0


def test_pagination_covers_every_transaction(service):
    _, transactions, _ = _admin_context(service)
    _, total_count, total_pages, _ = filter_and_paginate_transactions(
        transactions, page=1, per_page=25
    )
    assert total_count == len(transactions)
    assert total_pages == max(1, (total_count + 24) // 25)
    seen = 0
    for page in range(1, total_pages + 1):
        items, _, _, current = filter_and_paginate_transactions(
            transactions, page=page, per_page=25
        )
        assert current == page
        seen += len(items)
    assert seen == total_count


def test_search_filters_without_losing_rows(service):
    _, transactions, _ = _admin_context(service)
    described = [t for t in transactions if t.get("description", "").strip()]
    if not described:
        pytest.skip("workbook has no described transactions")
    term = described[0]["description"].split()[0]
    items, total, _, _ = filter_and_paginate_transactions(transactions, q=term, per_page=10_000)
    assert 0 < total <= len(transactions)
    assert all(
        term.lower()
        in f"{i['description']} {i['category']} {i['date']} {i['display_account']}".lower()
        for i in items
    )

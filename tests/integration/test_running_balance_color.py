import re

import pytest

from src.models.account import AccountKind
from src.models.perspective import Perspective
from src.web.helpers import filter_and_paginate_transactions
from src.web.history import annotate_running_balances
from src.web.templates import templates

# One receivable account ("Friend Loan": money bob owes alice) and five rows, all in
# tests/fixtures/running_balance/. The figures and colours below are worked out by hand
# from the perspective rules, not recorded from output.
#
#   2026-12-01  lend 75 (expense)         0 + 75 =  75   red    bob owes
#   2026-12-02  bob repays 25 (income)    75 - 25 =  50   red
#   2026-12-03  lend 10 (expense)         50 + 10 =  60   red
#   2026-12-04  bob repays 75 (income)    60 - 75 = -15   green  bob has overpaid
#   2026-12-05  bob repays 25 (income)   -15 - 25 = -40   green
#
# A viewer reads an amount-due account backwards, so lending raises what bob owes and a
# repayment lowers it. Those figures are the account's own, so the admin reading the same
# workbook sees the same numbers; only the colours differ, because the admin's positive
# receivable is an asset. The card ends on the derived balance, -40, which is a
# credit for the viewer and an overpayment for the admin.

# The Balance cell is the only span carrying these three classes together.
BALANCE_CELL = re.compile(
    r'<span class="font-semibold text-xs tracking-tight (text-[a-z]+-\d+)">\s*([^<]+?)\s*</span>'
)


def _series(service):
    """
    Input: the running-balance fixture repository.
    Output: (the receivable account, its rows annotated with that account's running
    balance), built through the same repository calls the dashboard route makes.
    """
    accounts = service.get_viewer_accounts("alice")
    loan = next(account for account in accounts if account.name == "Friend Loan")
    views = service.get_viewer_transactions(["Friend Loan"], is_admin=False)
    return loan, annotate_running_balances(views, loan)


def _account_view_for(account, perspective: Perspective, balance=None):
    """
    Input: the fixture AccountView, a perspective to read it from, and an optional
    balance override (used to check the overpaid card).
    Output: AccountView decorated with that perspective's colour and status label.
    """
    return perspective.account_view(
        account_id=account.id,
        name=account.name,
        currency=account.currency,
        kind=account.kind,
        opening=account.initial,
        total_in=account.total_in,
        total_out=account.total_out,
        description=account.description,
        viewer=account.viewer,
        balance=account.current_balance if balance is None else balance,
    )


def _balance_cells(rows, loan, perspective: Perspective = Perspective.VIEWER):
    """
    Input: annotated rows, the account they belong to and the perspective to read from.
    Output: [(colour class, rendered text)] for every Balance cell, in table order.
    """
    page, total, pages, current = filter_and_paginate_transactions(rows, account="Friend Loan")
    html = templates.env.get_template("partials/transactions_table.html").render(
        transactions=page,
        total_count=total,
        total_pages=pages,
        current_page=current,
        query="",
        selected_account="Friend Loan",
        selected_direction="",
        is_admin=perspective is Perspective.ADMIN,
        viewer="alice",
        balance_account=_account_view_for(loan, perspective),
    )
    return BALANCE_CELL.findall(html)


def test_receivable_balance_column_is_red_while_money_is_owed(running_balance_repo):
    """The history table's Balance column runs red over the series, green once overpaid."""
    loan, rows = _series(running_balance_repo)
    assert loan.kind is AccountKind.RECEIVABLE          # the classification sheet reached the model
    assert len(rows) == 5

    # the table hands rows over newest first, so reversing them gives the sheet's order
    assert [row.balance for row in reversed(rows)] == [-75.0, -50.0, -60.0, 15.0, 40.0]

    # one cell per history row, newest first; the value is the balance after that row
    assert _balance_cells(rows, loan) == [
        ("text-rose-400", "€40.00"),
        ("text-rose-400", "€15.00"),
        ("text-emerald-400", "€60.00"),
        ("text-emerald-400", "€50.00"),
        ("text-emerald-400", "€75.00"),
    ]


def test_balance_column_does_not_depend_on_the_perspective(running_balance_repo):
    """The admin reads the same balances; only the colour rule flips."""
    _, viewer_rows = _series(running_balance_repo)
    accounts = running_balance_repo.get_viewer_accounts("alice")
    loan = next(account for account in accounts if account.name == "Friend Loan")
    admin_rows = annotate_running_balances(
        running_balance_repo.get_viewer_transactions(["Friend Loan"], is_admin=True), loan
    )

    assert [row.balance for row in admin_rows] == [row.balance for row in viewer_rows]

    # an admin's positive receivable is an asset, so the colours are the mirror image
    assert _balance_cells(admin_rows, loan, Perspective.ADMIN) == [
        ("text-emerald-400", "€40.00"),
        ("text-emerald-400", "€15.00"),
        ("text-rose-400", "-€60.00"),
        ("text-rose-400", "-€50.00"),
        ("text-rose-400", "-€75.00"),
    ]


def test_receivable_card_matches_the_newest_balance_row(running_balance_repo):
    """The card and the newest history row tell the same story about the same account."""
    loan, rows = _series(running_balance_repo)

    assert loan.balance == rows[0].balance == 40.0     # the invariant the column promises

    owed = _account_view_for(loan, Perspective.VIEWER)
    assert (owed.color, owed.status_label, owed.is_positive_good) == ("rose", "Amount Due", False)

    credit = _account_view_for(loan, Perspective.VIEWER, balance=-40.0)
    assert (credit.color, credit.status_label) == ("emerald", "Credit / Overpaid")


def test_balance_column_disappears_without_an_account_filter(running_balance_repo):
    """No account filter means no Balance column and no balances attached."""
    _, rows = _series(running_balance_repo)
    unannotated = annotate_running_balances([row.transaction for row in rows], None)
    assert all(row.balance is None for row in unannotated)

    html = templates.env.get_template("partials/transactions_table.html").render(
        transactions=unannotated,
        total_count=len(unannotated),
        total_pages=1,
        current_page=1,
        query="",
        selected_account="",
        selected_direction="",
        is_admin=False,
        viewer="alice",
        balance_account=None,
    )
    assert ">Balance</th>" not in html
    assert BALANCE_CELL.findall(html) == []


@pytest.mark.parametrize(
    "name, kind",
    [
        ("Cash Wallet", AccountKind.CURRENT),
        ("Savings Account", AccountKind.SAVING),
        ("Friend Loan", AccountKind.RECEIVABLE),
        ("Rent Owed", AccountKind.PAYABLE),
    ],
)
def test_newest_balance_row_equals_the_stored_balance(running_balance_repo, name, kind):
    """
    Every account kind: the last history balance is the balance the card shows, and the
    fixture's own arithmetic (opening + in - out) matches that derived figure.
    """
    account = next(a for a in running_balance_repo.get_viewer_accounts("alice") if a.name == name)
    assert account.kind is kind
    assert account.balance == account.opening + account.total_in - account.total_out

    for is_admin in (False, True):
        rows = annotate_running_balances(
            running_balance_repo.get_viewer_transactions([name], is_admin=is_admin), account
        )
        assert rows, f"{name}: no rows"
        assert rows[0].balance == account.balance, f"{name}: column ends {rows[0].balance}, card says {account.balance}"

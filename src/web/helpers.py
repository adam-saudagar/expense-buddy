from typing import List, Optional, Tuple

from src.core.money import is_zero
from src.models.analytics import CurrencyTotal, CurrencyTotals
from src.models.perspective import AccountView, Perspective, TransactionView
from src.web.history import TransactionRow


def filter_active_accounts(accounts: List[AccountView]) -> List[AccountView]:
    """
    Removes settled accounts from a viewer account list for display.
    Input: AccountView cards from Perspective.account_view.
    Output: cards whose balance is not effectively zero.
    """
    return [acc for acc in accounts if not is_zero(acc.account.balance)]


def compute_currency_totals(accounts: List[AccountView], perspective: Perspective) -> CurrencyTotals:
    """
    Computes total balance, net position, total in, and total out per currency.
    Input: AccountView cards and the perspective they are read from.
    Output: CurrencyTotals in order of first appearance; viewer_net applies
    Perspective.signed_balance, so a viewer's receivable or payable counts against them
    rather than for them.
    """
    is_admin = perspective is Perspective.ADMIN
    accumulator: dict[str, dict] = {}

    for acc in accounts:
        curr = acc.currency or "EUR"
        if curr not in accumulator:
            accumulator[curr] = {
                "balance": 0.0,
                "viewer_net": 0.0,
                "total_in": 0.0,
                "total_out": 0.0,
                "count": 0,
            }

        accumulator[curr]["balance"] += acc.current_balance
        accumulator[curr]["total_in"] += acc.total_in
        accumulator[curr]["total_out"] += acc.total_out
        accumulator[curr]["count"] += 1
        accumulator[curr]["viewer_net"] += perspective.signed_balance(acc.account)

    items = []
    for curr, data in accumulator.items():
        net = data["viewer_net"]
        if is_zero(net):
            color, label = "neutral", "Settled"
        elif net > 0:
            color = "emerald"
            label = "Net Surplus" if is_admin else "Net Asset / Credit"
        else:
            color = "rose"
            label = "Net Deficit" if is_admin else "Net Due"

        items.append(CurrencyTotal(
            currency=curr,
            balance=data["balance"],
            viewer_net=net,
            total_in=data["total_in"],
            total_out=data["total_out"],
            count=data["count"],
            color=color,
            label=label,
        ))

    return CurrencyTotals(items=items)


def filter_and_paginate_transactions(
    rows: List[TransactionRow],
    q: Optional[str] = None,
    account: Optional[str] = None,
    direction: Optional[str] = None,
    page: int = 1,
    per_page: int = 25,
) -> Tuple[List[TransactionRow], int, int, int]:
    """
    Filters rows by account, direction and full-text search, then pages them.
    Input: annotated rows plus the filter values and page size.
    Output: (page rows, total_count, total_pages, current_page).
    """
    filtered = rows
    if account and account.strip():
        acc_lower = account.strip().lower()
        filtered = [
            row for row in filtered
            if row.transaction.viewer_account.lower() == acc_lower
            or acc_lower in row.transaction.display_account.lower()
        ]
    if direction and direction.strip():
        dir_lower = direction.strip().lower()
        filtered = [row for row in filtered if row.transaction.viewer_flow.lower() == dir_lower]
    if q and q.strip():
        search_terms = q.strip().lower().split()

        def matches(tx: TransactionView) -> bool:
            content = f"{tx.description} {tx.category} {tx.date} {tx.display_account}".lower()
            return all(term in content for term in search_terms)

        filtered = [row for row in filtered if matches(row.transaction)]

    total_count = len(filtered)
    total_pages = max(1, (total_count + per_page - 1) // per_page)
    current_page = max(1, min(page, total_pages))
    start_idx = (current_page - 1) * per_page
    end_idx = start_idx + per_page
    paginated_txs = filtered[start_idx:end_idx]

    return paginated_txs, total_count, total_pages, current_page

from typing import List, Optional, Tuple

from src.core.money import is_zero, parse_balance


def filter_active_accounts(accounts: list) -> list:
    """
    Removes settled accounts from a viewer account list for display.
    Input: account dicts from ExcelService.get_viewer_accounts.
    Output: accounts that are not settled. An account whose balance could not be read is
    kept, so it shows an 'Unreadable' warning instead of silently disappearing.
    """
    kept = []
    for acc in accounts:
        if not acc.get("balance_known", True):
            kept.append(acc)
        elif not is_zero(parse_balance(acc.get("current_balance"))):
            kept.append(acc)
    return kept


def compute_currency_totals(accounts: list, is_admin: bool = False) -> dict:
    """
    Computes total balance, net position, total in, and total out per currency.
    Applies perspective adjustments:
    - Non-admin: receivable and payable balances are sign-reversed
      (deducted from net), matching their "amount due" presentation
    - Admin: every account balance is added as-is
    """
    totals = {}
    for acc in accounts:
        curr = acc.get("currency", "EUR") or "EUR"
        if curr not in totals:
            totals[curr] = {
                "balance": 0.0,
                "viewer_net": 0.0,
                "total_in": 0.0,
                "total_out": 0.0,
                "count": 0,
            }

        bal = parse_balance(acc.get("current_balance")) or 0.0
        acc_type = acc.get("account_type", "current")

        totals[curr]["balance"] += bal
        totals[curr]["total_in"] += float(acc.get("total_in", 0.0) or 0.0)
        totals[curr]["total_out"] += float(acc.get("total_out", 0.0) or 0.0)
        totals[curr]["count"] += 1

        # Perspective adjustment for viewer net position:
        if not is_admin and acc_type in ("recievable", "payable"):
            totals[curr]["viewer_net"] -= bal
        else:
            totals[curr]["viewer_net"] += bal

    for curr, data in totals.items():
        net = data["viewer_net"]
        if is_zero(net):
            data["color"] = "neutral"
            data["label"] = "Settled"
        elif net > 0:
            data["color"] = "emerald"
            data["label"] = "Net Asset / Credit" if not is_admin else "Net Surplus"
        else:
            data["color"] = "rose"
            data["label"] = "Net Due" if not is_admin else "Net Deficit"

    return totals


def filter_and_paginate_transactions(
    all_txs: list,
    q: Optional[str] = None,
    account: Optional[str] = None,
    direction: Optional[str] = None,
    page: int = 1,
    per_page: int = 25,
) -> Tuple[List[dict], int, int, int]:
    """
    Filters transactions by account, direction, and full-text search query.
    Returns: (paginated_transactions, total_count, total_pages, current_page)
    """
    filtered = all_txs
    if account and account.strip():
        acc_lower = account.strip().lower()
        filtered = [
            tx for tx in filtered
            if tx.get("viewer_account", "").lower() == acc_lower or acc_lower in tx.get("display_account", "").lower()
        ]
    if direction and direction.strip():
        dir_lower = direction.strip().lower()
        filtered = [tx for tx in filtered if tx.get("direction", "").lower() == dir_lower]
    if q and q.strip():
        search_terms = q.strip().lower().split()

        def matches(tx):
            content = f"{tx.get('description', '')} {tx.get('category', '')} {tx.get('date', '')} {tx.get('display_account', '')}".lower()
            return all(term in content for term in search_terms)

        filtered = [tx for tx in filtered if matches(tx)]

    total_count = len(filtered)
    total_pages = max(1, (total_count + per_page - 1) // per_page)
    current_page = max(1, min(page, total_pages))
    start_idx = (current_page - 1) * per_page
    end_idx = start_idx + per_page
    paginated_txs = filtered[start_idx:end_idx]

    return paginated_txs, total_count, total_pages, current_page

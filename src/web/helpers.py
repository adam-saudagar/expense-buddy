from typing import List, Optional, Tuple


def filter_active_accounts(accounts: list) -> list:
    """
    Removes settled accounts from a viewer account list for display.
    Input: account dicts from ExcelService.get_viewer_accounts.
    Output: accounts whose current balance is not effectively zero.
    """
    return [
        acc for acc in accounts
        if abs(float(acc.get("current_balance", 0.0) or 0.0)) >= 0.001
    ]


def compute_currency_totals(accounts: list, is_admin: bool = False) -> dict:
    """
    Computes total balance, net position, total in, and total out per currency.
    Applies perspective adjustments:
    - Non-admin: receivable balance is debt owed to admin (deducted from net);
      payable balances stay signed, so a negative balance reduces the net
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

        bal = float(acc.get("current_balance", 0.0) or 0.0)
        acc_type = acc.get("account_type", "current")

        totals[curr]["balance"] += bal
        totals[curr]["total_in"] += float(acc.get("total_in", 0.0) or 0.0)
        totals[curr]["total_out"] += float(acc.get("total_out", 0.0) or 0.0)
        totals[curr]["count"] += 1

        # Perspective adjustment for viewer net position:
        if not is_admin and acc_type == "recievable":
            totals[curr]["viewer_net"] -= bal
        else:
            totals[curr]["viewer_net"] += bal

    for curr, data in totals.items():
        net = data["viewer_net"]
        if abs(net) < 0.001:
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

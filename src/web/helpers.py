from typing import List, Optional, Tuple

from src.models.perspective import TransactionView
from src.web.history import TransactionRow


def filter_and_paginate_transactions(
    rows: List[TransactionRow],
    q: Optional[str] = None,
    account: Optional[str] = None,
    page: int = 1,
    per_page: int = 25,
) -> Tuple[List[TransactionRow], int, int, int]:
    """
    Filters rows by account and full-text search, then pages them.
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

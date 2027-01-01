"""
The transaction history table's row model.

A row is one transaction as a viewer reads it plus that account's balance after it, which
is why it lives here rather than in `models/`: the balance belongs to the filtered account,
not to the transaction, and only the portal's history table draws it.
"""

from dataclasses import dataclass
from typing import List, Optional

from src.models.perspective import AccountView, TransactionView
from src.services.ledger import account_effect


@dataclass(frozen=True)
class TransactionRow:
    """
    Input: one transaction as this viewer reads it, plus the filtered account's balance
    after it.
    Output: the pair the history table draws, so a row can carry a balance the
    transaction itself knows nothing about. The balance is None while no account filter
    is active.
    """

    transaction: TransactionView
    balance: Optional[float]


def _involves(tx: TransactionView, account_name: str) -> bool:
    """
    Input: one transaction view and an account name.
    Output: True when that account is either side of the transaction (masked sides read
    as "—", which no account name matches).
    """
    name = account_name.strip().lower()
    return name in {
        tx.viewer_account.strip().lower(),
        tx.from_account.strip().lower(),
        tx.to_account.strip().lower(),
    }


def _balance_delta(tx: TransactionView, account: AccountView) -> float:
    """
    Input: one transaction view and the account the history is filtered by.
    Output: how much this transaction moves that account's own balance, positive when
    the balance grows. The side is read from the row's canonical accounts rather than
    from TransactionView.viewer_flow, which is the viewer's reading of the flow and
    would make the balance depend on who is looking; the delta itself comes from the
    same ledger rule used for card balances and analytics.
    """
    name = account.name.strip().lower()
    receives = tx.to_account.strip().lower() == name
    sends = tx.from_account.strip().lower() == name
    return account_effect(receives, sends, tx.amount, tx.target_amount)


def annotate_running_balances(
    txs: List[TransactionView],
    account: Optional[AccountView],
) -> List[TransactionRow]:
    """
    Input: every transaction of this viewer and the account the history is filtered by
    (None when nothing is filtered).
    Output: the same transactions in the same order as rows, each carrying that account's
    balance after it, accumulated from zero over the account's whole history (opening
    balances are themselves opening transfer rows) in the account's own sign convention
    — so the figures are the same whoever is looking, and a search filter hides rows
    without re-basing them. Every balance is None when no account is filtered.
    """
    if account is None:
        return [TransactionRow(transaction=tx, balance=None) for tx in txs]

    involved = [tx for tx in txs if _involves(tx, account.name)]

    # id() keys the balances: two identical transactions are equal and would collide in a
    # dict keyed by the view itself, and the figures must not shift between pages.
    balances: dict[int, float] = {}
    running = 0.0
    for tx in sorted(involved, key=lambda t: (t.date, t.id)):
        running += _balance_delta(tx, account)
        balances[id(tx)] = running

    involved_ids = set(balances)
    return [
        TransactionRow(
            transaction=tx,
            balance=balances[id(tx)] if id(tx) in involved_ids else None,
        )
        for tx in txs
    ]

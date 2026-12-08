"""
The transaction history table's row model.

A row is one transaction as a viewer reads it plus that account's balance after it, which
is why it lives here rather than in `models/`: the balance belongs to the filtered account,
not to the transaction, and only the portal's history table draws it.
"""

from dataclasses import dataclass
from typing import List, Optional

from src.models.account import Account
from src.models.perspective import AMOUNT_DUE_KINDS, TransactionView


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


def _signed_amount(tx: TransactionView, account: Account) -> float:
    """
    Input: one transaction view and the account the history is filtered by.
    Output: how much this transaction moves that account's own balance, positive when
    the balance grows. The side is read from the row's accounts rather than from
    TransactionView.direction, which is the viewer's reading of the flow and would make
    the balance depend on who is looking; the account's kind decides the sign, because an
    amount-due account grows when money leaves it (lending grows a receivable) while a
    cash account grows when money arrives. A transfer counts its target amount when the
    account receives, since that figure is already in the account's currency.
    """
    name = account.name.strip().lower()
    receives = tx.to_account.strip().lower() == name
    sends = tx.from_account.strip().lower() == name
    if receives == sends:            # neither side, or a self-transfer: nothing moves
        return 0.0

    incoming = tx.target_amount if (receives and tx.target_amount > 0) else tx.amount
    grows_when_arriving = account.kind not in AMOUNT_DUE_KINDS
    return incoming if receives == grows_when_arriving else -incoming


def annotate_running_balances(
    txs: List[TransactionView],
    account: Optional[Account],
) -> List[TransactionRow]:
    """
    Input: every transaction of this viewer and the account the history is filtered by
    (None when nothing is filtered).
    Output: the same transactions in the same order as rows, each carrying that account's
    balance after it, accumulated from its opening balance over the account's whole
    history in the account's own sign convention — so the figures are the same whoever is
    looking, and a search filter hides rows without re-basing them. Every balance is None
    when no account is filtered.
    """
    if account is None:
        return [TransactionRow(transaction=tx, balance=None) for tx in txs]

    involved = [tx for tx in txs if _involves(tx, account.name)]

    # id() keys the balances: two identical transactions are equal and would collide in a
    # dict keyed by the view itself, and the figures must not shift between pages.
    balances: dict[int, float] = {}
    running = account.opening
    for tx in sorted(involved, key=lambda t: t.serial_date):
        running += _signed_amount(tx, account)
        balances[id(tx)] = running

    involved_ids = set(balances)
    return [
        TransactionRow(
            transaction=tx,
            balance=balances[id(tx)] if id(tx) in involved_ids else None,
        )
        for tx in txs
    ]

from dataclasses import dataclass
from enum import Enum
from typing import Dict, Mapping

from src.models.account import AccountKind
from src.models.transaction import BudgetSnapshot, Transaction, TransactionKind

# Accounts whose positive balance means money is owed rather than held.
_AMOUNT_DUE_KINDS = (AccountKind.RECEIVABLE, AccountKind.PAYABLE)


@dataclass(frozen=True)
class TransactionView:
    """
    One transaction as a particular viewer reads it.

    Input: built by Perspective.view.
    Output: flat fields a surface draws directly. The account sides are masked to "—"
    when they are not this viewer's business, and `amount` is the figure to display
    (the destination amount for money arriving). No colours or copy: those belong to
    the templates.
    """

    transaction: Transaction
    date: str
    description: str
    category: str
    kind: TransactionKind
    from_account: str
    to_account: str
    display_account: str
    viewer_account: str
    direction: str
    currency: str
    amount: float
    target_amount: float
    amount_eur: float
    serial_date: int
    budget: BudgetSnapshot


class Perspective(Enum):
    """
    Whose point of view a figure is shown from.

    The admin view follows normal account semantics. A non-admin viewer reads
    receipts and payables backwards: for them a positive balance is money owed, so
    money moving *into* such an account is outgoing from their pocket.
    """

    ADMIN = "admin"
    VIEWER = "viewer"

    @classmethod
    def of(cls, viewer: str) -> "Perspective":
        """
        Maps a session username to a perspective.
        Input: the viewer name stored in the session (may be None or padding).
        Output: ADMIN for the "admin" user, VIEWER for everyone else.
        """
        return cls.ADMIN if (viewer or "").strip().lower() == "admin" else cls.VIEWER

    def direction(self, tx: Transaction, kinds: Mapping[str, AccountKind],
                  is_from: bool, is_to: bool) -> str:
        """
        Classifies the money movement as this viewer experiences it.
        Input: the transaction, an account-name -> kind map (lowercased names), and
        whether each side belongs to this viewer.
        Output: "transfer" when both sides are theirs, otherwise "incoming"/"outgoing"
        with an amount-due account reading inverted for a VIEWER.
        """
        if is_from and is_to:
            return "transfer"
        if is_to:
            kind = kinds.get(tx.to_account.lower(), AccountKind.CURRENT)
            if self is Perspective.VIEWER and kind in _AMOUNT_DUE_KINDS:
                return "outgoing"
            return "incoming"
        kind = kinds.get(tx.from_account.lower(), AccountKind.CURRENT)
        if self is Perspective.VIEWER and kind in _AMOUNT_DUE_KINDS:
            return "incoming"
        return "outgoing"

    def display_account(self, tx: Transaction, is_from: bool, is_to: bool) -> str:
        """
        Chooses the account label for one row.
        Input: the transaction and whether each side belongs to this viewer.
        Output: "From ➔ To" for the admin and for transfers, otherwise this viewer's
        own side alone.
        """
        if is_from and is_to:
            return f"{tx.from_account} ➔ {tx.to_account}"
        own = tx.to_account if is_to else tx.from_account
        other = tx.from_account if is_to else tx.to_account
        if self is Perspective.ADMIN and other and other != "-":
            return f"{tx.from_account} ➔ {tx.to_account}"
        return own

    def view(self, tx: Transaction, kinds: Mapping[str, AccountKind],
             is_from: bool, is_to: bool, currency: str,
             rates: Dict[str, float]) -> TransactionView:
        """
        Builds the row a surface draws.
        Input: the transaction, the account-kind map, both membership flags, the
        transaction's currency, and exchange rates.
        Output: a TransactionView with both sides masked to what this viewer may see,
        the direction and label for their perspective, the amount to display, and the
        EUR figure.
        """
        both = is_from and is_to
        show_other_side = self is Perspective.ADMIN
        if is_to and not is_from and tx.target_amount > 0:
            display_amount = tx.target_amount
        else:
            display_amount = tx.amount
        return TransactionView(
            transaction=tx,
            date=tx.date,
            description=tx.description,
            category=tx.category,
            kind=tx.kind,
            from_account=tx.from_account if (show_other_side or is_from) else "—",
            to_account=tx.to_account if (show_other_side or is_to) else "—",
            display_account=self.display_account(tx, is_from, is_to),
            viewer_account=tx.from_account if both else (tx.to_account if is_to else tx.from_account),
            direction=self.direction(tx, kinds, is_from, is_to),
            currency=currency,
            amount=display_amount,
            target_amount=tx.target_amount,
            amount_eur=tx.amount_eur(rates, currency),
            serial_date=tx.serial(),
            budget=tx.budget,
        )

from dataclasses import dataclass
from enum import Enum
from typing import Dict, Mapping, Optional

from src.core.money import is_zero
from src.models.account import AccountKind
from src.models.transaction import TransactionKind
from src.services.ledger import to_eur

# Accounts whose positive balance means money is owed rather than held. Their balance also
# moves the opposite way to cash: lending grows a receivable, taking money grows a payable.
AMOUNT_DUE_KINDS = (AccountKind.RECEIVABLE, AccountKind.PAYABLE)


@dataclass(frozen=True)
class AccountView:
    """
    One account as a particular viewer reads it.

    Input: built by Perspective.account_view from an account's stored fields and its
    derived incoming/outgoing totals.
    Output: the flat fields an account card draws directly — including the status label
    and colour derived from the perspective rules.
    """

    id: int
    name: str
    currency: str
    kind: AccountKind
    initial: float
    total_in: float
    total_out: float
    current_balance: float
    description: str
    viewer: str
    is_positive_good: bool
    color: str
    status_label: str

    @property
    def account_type(self) -> str:
        """Input: none. Output: the account kind as the string templates compare against."""
        return self.kind.value

    @property
    def opening(self) -> float:
        """Input: none. Output: the opening balance (alias of initial, for history replay)."""
        return self.initial

    @property
    def balance(self) -> float:
        """Input: none. Output: the current balance (alias of current_balance)."""
        return self.current_balance


@dataclass(frozen=True)
class TransactionView:
    """
    One transaction as a particular viewer reads it.

    Input: built by Perspective.view from a stored transaction row and its related
    accounts.
    Output: flat fields a surface draws directly. The account sides are masked to "—"
    when they are not this viewer's business, and `amount` is the figure to display
    (the destination amount for money arriving). No colours or copy: those belong to
    the templates. `viewer_flow` is this viewer's reading of the movement, not a fact
    about the ledger — anything arithmetic must use the account sides instead.
    """

    id: int
    date: str
    description: str
    category: str
    kind: TransactionKind
    from_account: str
    to_account: str
    display_account: str
    viewer_account: str
    viewer_flow: str
    currency: str
    amount: float
    display_amount: float
    target_amount: float
    amount_eur: float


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
    def of(cls, viewer: Optional[str]) -> "Perspective":
        """
        Maps a session username to a perspective.
        Input: the viewer name stored in the session (may be None or padding).
        Output: ADMIN for the "admin" user, VIEWER for everyone else.
        """
        return cls.ADMIN if (viewer or "").strip().lower() == "admin" else cls.VIEWER

    def signed_balance(self, account: AccountView) -> float:
        """
        Returns an account's balance as this perspective contributes to net position.
        Input: an AccountView.
        Output: the balance as-is for the admin; negated for a viewer's receivable or
        payable account, where a positive balance is money owed rather than held.
        """
        if self is Perspective.VIEWER and account.kind in AMOUNT_DUE_KINDS:
            return -account.balance
        return account.balance

    def account_view(
        self,
        *,
        account_id: int,
        name: str,
        currency: str,
        kind: AccountKind,
        opening: float,
        total_in: float,
        total_out: float,
        description: str,
        viewer: str,
        balance: float,
    ) -> AccountView:
        """
        Builds the card a surface draws for one account.
        Input: the account's stored fields, its derived incoming/outgoing totals and
        its balance (all computed by the repository/ledger before presentation).
        Output: an AccountView with the status label and colour this viewer should see;
        receivables and payables read as amounts due for a viewer and as normal balances
        for the admin. No balances are calculated here.
        """
        current_balance = round(balance, 2)
        is_admin = self is Perspective.ADMIN
        amount_due = kind in AMOUNT_DUE_KINDS
        is_positive_good = True if is_admin else not amount_due

        if is_zero(current_balance):
            color, status_label = "neutral", "Settled"
        elif current_balance > 0:
            color = "emerald" if is_positive_good else "rose"
            if is_admin:
                status_label = "Receivable" if kind is AccountKind.RECEIVABLE else "Available"
            else:
                status_label = "Amount Due" if amount_due else "Available"
        else:
            color = "rose" if is_positive_good else "emerald"
            if is_admin:
                status_label = "Overpaid" if kind is AccountKind.RECEIVABLE else "Overdrawn"
            else:
                status_label = "Credit / Overpaid" if amount_due else "Overdrawn"

        return AccountView(
            id=account_id,
            name=name,
            currency=currency,
            kind=kind,
            initial=opening,
            total_in=total_in,
            total_out=total_out,
            current_balance=current_balance,
            description=description,
            viewer=viewer,
            is_positive_good=is_positive_good,
            color=color,
            status_label=status_label,
        )

    def viewer_flow(
        self,
        from_account: str,
        to_account: str,
        kinds: Mapping[str, AccountKind],
        is_from: bool,
        is_to: bool,
    ) -> str:
        """
        Classifies the money movement as this viewer experiences it.
        Input: the transaction's account names, an account-name -> kind map (lowercased
        names), and whether each side belongs to this viewer.
        Output: "transfer" when both sides are theirs, otherwise "incoming"/"outgoing"
        with an amount-due account reading inverted for a VIEWER. This is a reading, not
        a fact: a balance must be derived from the account sides, never from here.
        """
        if is_from and is_to:
            return "transfer"
        if is_to:
            kind = kinds.get(to_account.lower(), AccountKind.CURRENT)
            if self is Perspective.VIEWER and kind in AMOUNT_DUE_KINDS:
                return "outgoing"
            return "incoming"
        kind = kinds.get(from_account.lower(), AccountKind.CURRENT)
        if self is Perspective.VIEWER and kind in AMOUNT_DUE_KINDS:
            return "incoming"
        return "outgoing"

    def display_account(
        self, from_account: str, to_account: str, is_from: bool, is_to: bool
    ) -> str:
        """
        Chooses the account label for one row.
        Input: the transaction's account names and whether each side belongs to this
        viewer.
        Output: "From ➔ To" for the admin and for transfers, otherwise this viewer's
        own side alone.
        """
        if is_from and is_to:
            return f"{from_account} ➔ {to_account}"
        own = to_account if is_to else from_account
        other = from_account if is_to else to_account
        if self is Perspective.ADMIN and other and other != "-":
            return f"{from_account} ➔ {to_account}"
        return own

    def view(
        self,
        *,
        transaction_id: int,
        date: str,
        description: str,
        category: str,
        kind: TransactionKind,
        from_account: str,
        to_account: str,
        amount: float,
        target_amount: float,
        is_from: bool,
        is_to: bool,
        currency: str,
        rates: Dict[str, float],
        kinds: Mapping[str, AccountKind],
    ) -> TransactionView:
        """
        Builds the row a surface draws.
        Input: the transaction's stored fields (absent account sides pass "-"), both
        membership flags, the transaction's currency, exchange rates and the account
        kind map.
        Output: a TransactionView with both sides masked to what this viewer may see,
        the flow and label for their perspective, the amount to display, and the EUR
        figure converted from the original amount by the currency's rate.
        """
        both = is_from and is_to
        show_other_side = self is Perspective.ADMIN
        display_amount = (
            target_amount
            if is_to and not is_from and target_amount > 0
            else amount
        )
        return TransactionView(
            id=transaction_id,
            date=date,
            description=description,
            category=category,
            kind=kind,
            from_account=from_account if (show_other_side or is_from) else "—",
            to_account=to_account if (show_other_side or is_to) else "—",
            display_account=self.display_account(
                from_account, to_account, is_from, is_to
            ),
            viewer_account=from_account if both else (to_account if is_to else from_account),
            viewer_flow=self.viewer_flow(
                from_account, to_account, kinds, is_from, is_to
            ),
            currency=currency,
            amount=amount,
            display_amount=display_amount,
            target_amount=target_amount,
            amount_eur=to_eur(amount, currency, rates),
        )

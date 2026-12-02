import logging
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from src.core.money import parse_balance
from src.core.utils import EXCEL_EPOCH, excel_serial_to_date
from src.models.columns import TRANSACTIONS

logger = logging.getLogger("expense-buddy.models.transaction")


class TransactionKind(str, Enum):
    """The three kinds of row the Transactions table holds."""

    EXPENSE = "expense"
    INCOME = "income"
    TRANSFER = "transfer"


@dataclass(frozen=True)
class BudgetSnapshot:
    """
    The workbook's budget figures as stamped on one row.

    These are Excel formula outputs, not properties of the transaction itself, which is
    why they are nested instead of flattened onto Transaction.
    """

    left: float
    allowance: float


def _cell(values: List[Any], name: str) -> Any:
    """Reads one named cell from a raw table row, or None when the row is short."""
    index = TRANSACTIONS[name]
    return values[index] if len(values) > index else None


def _text(value: Any) -> str:
    """Normalizes a raw cell to stripped text, empty string when absent."""
    if value is None:
        return ""
    return str(value).strip()


def _money(values: List[Any], name: str) -> float:
    """Reads a raw cell as money, falling back to 0.0 when it cannot be parsed."""
    parsed = parse_balance(_cell(values, name))
    return 0.0 if parsed is None else parsed


@dataclass(frozen=True)
class Transaction:
    """
    One row of the Transactions table, typed.

    Input: built by from_row from a raw Graph row.
    Output: immutable value object; no display state, no colours, no viewer knowledge.
    """

    date: str
    kind: TransactionKind
    category: str
    from_account: str
    to_account: str
    amount: float
    target_amount: float
    description: str
    sheet_eur: float
    budget: BudgetSnapshot

    @classmethod
    def from_row(cls, values: List[Any]) -> Optional["Transaction"]:
        """
        Builds a Transaction from one raw Graph table row.
        Input: the row as a list of cell values, in workbook column order.
        Output: a Transaction, or None when the row has no date and is therefore
        corrupt (the caller logs and skips it).
        """
        raw_date = _cell(values, "date")
        if isinstance(raw_date, (int, float)):
            date = excel_serial_to_date(raw_date)
        else:
            date = _text(raw_date)
        if not date:
            return None

        kind_text = _text(_cell(values, "kind")).lower()
        try:
            kind = TransactionKind(kind_text)
        except ValueError:
            kind = TransactionKind.EXPENSE

        description = _text(_cell(values, "description")) or _text(_cell(values, "category")) or "Transaction"

        return cls(
            date=date,
            kind=kind,
            category=_text(_cell(values, "category")) or "General",
            from_account=_text(_cell(values, "from_account")),
            to_account=_text(_cell(values, "to_account")),
            amount=_money(values, "amount"),
            target_amount=_money(values, "target_amount"),
            description=description,
            sheet_eur=_money(values, "sheet_eur"),
            budget=BudgetSnapshot(
                left=_money(values, "budget_left"),
                allowance=_money(values, "allowance"),
            ),
        )

    def serial(self) -> int:
        """
        Returns the Excel serial day number for this transaction's date.
        Input: none (uses self.date).
        Output: integer days since 1899-12-30, for the workbook write path only.
        """
        return (datetime.strptime(self.date, "%Y-%m-%d") - EXCEL_EPOCH).days

    def amount_eur(self, rates: Dict[str, float], currency: str) -> float:
        """
        Returns this transaction's amount in EUR.
        Input: exchange rates keyed by currency (EUR = 1.0), and the currency of the
        account the money moved to or from.
        Output: the sheet's own EUR figure for expenses when it has one, otherwise the
        amount converted by the currency's rate.
        """
        if self.kind is TransactionKind.EXPENSE and self.sheet_eur > 0:
            return round(self.sheet_eur, 2)
        rate = rates.get((currency or "EUR").upper(), 1.0) or 1.0
        if rate <= 0:
            rate = 1.0
        return round(self.amount / rate, 2)

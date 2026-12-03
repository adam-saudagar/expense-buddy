import logging
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from src.core.utils import EXCEL_EPOCH, excel_serial_to_date
from src.models.columns import TRANSACTIONS
from src.models.rows import cell, money, text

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
        raw_date = cell(values, TRANSACTIONS["date"])
        if isinstance(raw_date, (int, float)):
            date = excel_serial_to_date(raw_date)
        else:
            date = text(raw_date)
        if not date:
            return None

        kind_text = text(cell(values, TRANSACTIONS["kind"])).lower()
        try:
            kind = TransactionKind(kind_text)
        except ValueError:
            kind = TransactionKind.EXPENSE

        description = (
            text(cell(values, TRANSACTIONS["description"]))
            or text(cell(values, TRANSACTIONS["category"]))
            or "Transaction"
        )

        return cls(
            date=date,
            kind=kind,
            category=text(cell(values, TRANSACTIONS["category"])) or "General",
            from_account=text(cell(values, TRANSACTIONS["from_account"])),
            to_account=text(cell(values, TRANSACTIONS["to_account"])),
            amount=money(cell(values, TRANSACTIONS["amount"])),
            target_amount=money(cell(values, TRANSACTIONS["target_amount"])),
            description=description,
            sheet_eur=money(cell(values, TRANSACTIONS["sheet_eur"])),
            budget=BudgetSnapshot(
                left=money(cell(values, TRANSACTIONS["budget_left"])),
                allowance=money(cell(values, TRANSACTIONS["allowance"])),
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

from enum import Enum


class TransactionKind(str, Enum):
    """The three kinds of transaction row: expense, income or transfer."""

    EXPENSE = "expense"
    INCOME = "income"
    TRANSFER = "transfer"

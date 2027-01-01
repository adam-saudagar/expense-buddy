from enum import Enum


class AccountKind(str, Enum):
    """How an account is classified: current, receivable, payable or saving."""

    CURRENT = "current"
    RECEIVABLE = "receivable"
    PAYABLE = "payable"
    SAVING = "saving"

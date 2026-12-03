from dataclasses import dataclass
from enum import Enum
from typing import Any, List, Optional

from src.models.columns import ACCOUNTS
from src.models.rows import cell, money, text


class AccountKind(str, Enum):
    """
    How an account is classified by the workbook's four classification tables.
    Note RECEIVABLE's value is spelled "recievable" on purpose: the workbook table is
    literally named `RecievableTable`, and this is the single place that typo is mapped
    to a correctly spelled name everywhere else.
    """

    CURRENT = "current"
    RECEIVABLE = "recievable"
    PAYABLE = "payable"
    SAVING = "saving"


@dataclass(frozen=True)
class Account:
    """
    One row of the Accounts table, typed.

    Input: built by from_row from a raw Graph row plus its classification.
    Output: immutable value object with no display state and no viewer perspective.
    """

    name: str
    currency: str
    opening: float
    total_in: float
    total_out: float
    balance: float
    description: str
    viewer: str
    kind: AccountKind

    @classmethod
    def from_row(cls, values: List[Any], kind: AccountKind) -> Optional["Account"]:
        """
        Builds an Account from one raw Graph row.
        Input: the row as a list of cell values, plus the kind derived from the
        classification tables.
        Output: an Account, or None when the row has no account name.
        """
        name = text(cell(values, ACCOUNTS["name"]))
        if not name:
            return None
        return cls(
            name=name,
            currency=text(cell(values, ACCOUNTS["currency"])) or "EUR",
            opening=money(cell(values, ACCOUNTS["opening"])),
            total_in=money(cell(values, ACCOUNTS["total_in"])),
            total_out=money(cell(values, ACCOUNTS["total_out"])),
            balance=money(cell(values, ACCOUNTS["balance"])),
            description=text(cell(values, ACCOUNTS["description"])),
            viewer=text(cell(values, ACCOUNTS["viewer"])).lower(),
            kind=kind,
        )

from enum import Enum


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

from typing import Final

# The only place a workbook column index appears. Graph returns table rows as plain
# lists, so every read is positional; naming the positions once means adding a column
# in Excel cannot silently shift a balance (see #8).

ACCOUNTS: Final[dict[str, int]] = {
    "name": 0,
    "currency": 1,
    "opening": 2,
    "total_in": 3,
    "total_out": 4,
    "balance": 5,
    "description": 6,
    "viewer": 7,
}

TRANSACTIONS: Final[dict[str, int]] = {
    "date": 0,
    "description": 1,
    "kind": 2,
    "category": 3,
    "from_account": 4,
    "to_account": 5,
    "amount": 6,
    "target_amount": 7,
    "budget_left": 11,
    "sheet_eur": 17,
    "allowance": 18,
}

# Column A names a description as it appears in Transactions; column B the group that
# description belongs to, i.e. the label the category drill-down merges it under.
DESCRIPTION_ALIASES: Final[dict[str, int]] = {
    "description": 0,
    "group": 1,
}

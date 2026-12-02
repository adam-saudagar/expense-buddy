from typing import Any, Optional

# Two balances closer than this are treated as the same number. One definition, so the
# bot, the web portal and analytics cannot disagree about what "settled" means.
MONEY_EPSILON = 0.001


def parse_balance(value: Any) -> Optional[float]:
    """
    Converts a raw Accounts 'Current Balance' cell into a number.
    Input: cell value as returned by Graph — a number, a numeric string, an empty cell,
    or arbitrary text such as 'pending', '#VALUE!' or '1,234.50'.
    Output: the balance as float; 0.0 when the cell is empty; None when the cell holds
    non-empty content that is not a plain number, so callers can warn instead of
    silently reporting zero.
    """
    if isinstance(value, bool):
        # bool is an int subclass: True must not read as a balance of 1.
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if value is None:
        return 0.0
    text = str(value).strip()
    if not text:
        return 0.0
    try:
        return float(text)
    except ValueError:
        return None


def is_zero(balance: Optional[float]) -> bool:
    """
    Tests whether a parsed balance is effectively zero.
    Input: a balance from parse_balance, or None when the cell was unreadable.
    Output: True only for a real number within ±MONEY_EPSILON of zero; None (unknown)
    is not zero, so an unreadable account is never treated as settled.
    """
    return balance is not None and abs(balance) < MONEY_EPSILON

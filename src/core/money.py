from typing import Optional

# Two balances closer than this are treated as the same number. One definition, so the
# bot, the web portal and analytics cannot disagree about what "settled" means.
MONEY_EPSILON = 0.001


def is_zero(balance: Optional[float]) -> bool:
    """
    Tests whether a parsed balance is effectively zero.
    Input: a balance value, or None when it is unknown.
    Output: True only for a real number within ±MONEY_EPSILON of zero; None is not
    zero, so an unreadable account is never treated as settled.
    """
    return balance is not None and abs(balance) < MONEY_EPSILON

from typing import Dict


def incoming_amount(amount: float, target_amount: float) -> float:
    """
    Input: a transaction's source amount and its configured target amount.
    Output: the amount credited to the receiving account in its own currency — the
    target amount when positive, otherwise the source amount — rounded to cents.
    """
    credited = (
        float(target_amount)
        if target_amount and float(target_amount) > 0
        else float(amount)
    )
    return round(credited, 2)


def outgoing_amount(amount: float) -> float:
    """
    Input: a transaction's source amount.
    Output: the amount debited from the sending account, rounded to cents.
    """
    return round(float(amount), 2)


def account_effect(
    receives: bool, sends: bool, amount: float, target_amount: float
) -> float:
    """
    Input: whether the transaction credits / debits this account, the source amount
    and the target amount.
    Output: the signed change to this account's balance: +credited when only receiving,
    -source when only sending, their difference for a self-transfer, and 0.0 when
    neither side matches. This is the single accounting rule used by account balances,
    running history and analytics.
    """
    if receives and sends:
        return round(
            incoming_amount(amount, target_amount) - outgoing_amount(amount), 2
        )
    if receives:
        return incoming_amount(amount, target_amount)
    if sends:
        return -outgoing_amount(amount)
    return 0.0


def derive_balance(opening: float, total_in: float, total_out: float) -> float:
    """
    Input: an account's opening balance and its derived total incoming/outgoing amounts
    (already expressed in the account's own currency).
    Output: opening + total_in - total_out, rounded to cents.
    """
    return round(float(opening) + float(total_in) - float(total_out), 2)


def to_eur(amount: float, currency: str, rates: Dict[str, float]) -> float:
    """
    Input: an amount, its currency code and exchange rates keyed by currency code
    (EUR = 1.0).
    Output: the amount converted to EUR by dividing by the currency's rate, rounded to
    cents; rate 1.0 is used when the currency is unknown or the rate is not positive.
    """
    rate = rates.get((currency or "EUR").upper(), 1.0) or 1.0
    if rate <= 0:
        rate = 1.0
    return round(float(amount) / rate, 2)

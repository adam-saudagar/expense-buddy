from typing import Optional

CURRENCY_SYMBOLS = {
    "EUR": "€",
    "INR": "₹",
    "USD": "$",
    "CAD": "CA$",
    "GBP": "£",
}


def currency_symbol(currency: str) -> str:
    """Returns currency symbol or the original currency string if not found."""
    return CURRENCY_SYMBOLS.get((currency or "").upper(), currency or "")


def format_currency_amount(amount: Optional[float], currency: Optional[str] = "EUR") -> str:
    """
    Formats amount with appropriate currency symbol.
    Input: amount to render ('N/A' when None) and the currency code; omitting the
    argument means EUR, while an empty or None code means "no currency known yet" and
    leaves both the symbol and the code out.
    Returns '€12.50' for (12.5, 'EUR'), 'Rp 12.50' for an unmapped code, '12.50' when
    no currency is given, 'N/A' for a None amount.
    """
    if amount is None:
        return "N/A"
    curr = (currency or "").upper()
    if not curr:
        return f"{amount:,.2f}"
    sym = CURRENCY_SYMBOLS.get(curr, f"{curr} ")
    return f"{sym}{amount:,.2f}"


def format_currency(val: float, currency: str = "", is_admin: bool = False) -> str:
    """
    Formats a numeric value with currency symbol for the web dashboard.
    Only shows leading negative sign if is_admin is True.
    """
    curr = (currency or "").upper()
    sym = CURRENCY_SYMBOLS.get(curr, (curr + " ") if curr else "")
    formatted_num = f"{abs(val):,.2f}"
    if val < 0 and is_admin:
        return f"-{sym}{formatted_num}"
    return f"{sym}{formatted_num}"


def format_number(val: float, is_admin: bool = False) -> str:
    """
    Formats a numeric value to two decimals.
    Only shows leading negative sign if is_admin is True.
    """
    if is_admin and val < 0:
        return f"-{abs(val):,.2f}"
    return f"{abs(val):,.2f}"

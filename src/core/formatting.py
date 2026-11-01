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
    Returns 'N/A' if amount is None.
    Example: 12.50 -> '€12.50'
    """
    if amount is None:
        return "N/A"
    curr = (currency or "EUR").upper()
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

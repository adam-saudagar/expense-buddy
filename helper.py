from typing import Optional


def format_currency_amount(amount: Optional[float], currency: Optional[str] = "EUR") -> str:
    """Helper to format amounts with appropriate currency symbol."""
    if amount is None:
        return "N/A"
    curr = (currency or "EUR").upper()
    symbols = {
        "EUR": "€",
        "INR": "₹",
        "CAD": "CA$",
        "USD": "$",
        "GBP": "£",
    }
    sym = symbols.get(curr, f"{curr} ")
    return f"{sym}{amount:,.2f}"
from pathlib import Path
from fastapi.templating import Jinja2Templates

from src.core.formatting import currency_symbol, format_currency, format_number

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# Register Jinja2 template filters
templates.env.filters["format_currency"] = format_currency
templates.env.filters["currency_symbol"] = currency_symbol
templates.env.filters["format_number"] = format_number

import os
import sys
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request, Form, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import config
from services.excel_service import ExcelService

app = FastAPI(title="Expense Buddy Viewer Portal")

# Secret key for session cookie signing
SESSION_SECRET = os.getenv("SESSION_SECRET", "expense-buddy-viewer-portal-secret-key-365")
app.add_middleware(SessionMiddleware, secret_key=SESSION_SECRET, max_age=86400 * 7)

# Jinja2 Templates
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def format_currency(val: float, currency: str = "", is_admin: bool = False) -> str:
    symbols = {
        "INR": "₹",
        "EUR": "€",
        "USD": "$",
        "CAD": "CA$",
        "GBP": "£",
    }
    sym = symbols.get((currency or "").upper(), (currency + " ") if currency else "")
    formatted_num = f"{abs(val):,.2f}"
    # Only show negative signs for admin accounts; non-admin perspective uses color and status pills
    if val < 0 and is_admin:
        return f"-{sym}{formatted_num}"
    return f"{sym}{formatted_num}"


def currency_symbol(currency: str) -> str:
    symbols = {
        "INR": "₹",
        "EUR": "€",
        "USD": "$",
        "CAD": "CA$",
        "GBP": "£",
    }
    return symbols.get((currency or "").upper(), currency)


def format_number(val: float, is_admin: bool = False) -> str:
    if is_admin and val < 0:
        return f"-{abs(val):,.2f}"
    return f"{abs(val):,.2f}"


templates.env.filters["format_currency"] = format_currency
templates.env.filters["currency_symbol"] = currency_symbol
templates.env.filters["format_number"] = format_number


def compute_currency_totals(accounts: list, is_admin: bool = False) -> dict:
    totals = {}
    for acc in accounts:
        curr = acc.get("currency", "EUR") or "EUR"
        if curr not in totals:
            totals[curr] = {
                "balance": 0.0,
                "viewer_net": 0.0,
                "total_in": 0.0,
                "total_out": 0.0,
                "count": 0,
            }
        bal = float(acc.get("current_balance", 0.0) or 0.0)
        acc_type = acc.get("account_type", "current")

        totals[curr]["balance"] += bal
        totals[curr]["total_in"] += float(acc.get("total_in", 0.0) or 0.0)
        totals[curr]["total_out"] += float(acc.get("total_out", 0.0) or 0.0)
        totals[curr]["count"] += 1

        # Perspective adjustment for viewer net position:
        if not is_admin:
            if acc_type == "recievable":
                totals[curr]["viewer_net"] -= bal
            else:
                totals[curr]["viewer_net"] += bal
        else:
            if acc_type == "payable":
                totals[curr]["viewer_net"] -= bal
            else:
                totals[curr]["viewer_net"] += bal

    for curr, data in totals.items():
        net = data["viewer_net"]
        if abs(net) < 0.001:
            data["color"] = "neutral"
            data["label"] = "Settled"
        elif net > 0:
            data["color"] = "emerald"
            data["label"] = "Net Asset / Credit" if not is_admin else "Net Surplus"
        else:
            data["color"] = "rose"
            data["label"] = "Net Due" if not is_admin else "Net Deficit"

    return totals


# Shared Excel service
excel_service = ExcelService()


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    """
    Renders login page. Redirects to dashboard if already logged in.
    """
    if request.session.get("viewer"):
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse(request=request, name="login.html")


@app.post("/login")
async def login_action(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    """
    HTMX login handler:
    - Validates against Viewers table in Excel.
    - If valid: sets session and instructs HTMX to redirect to '/' via HX-Redirect.
    - If invalid: returns partial HTML error banner into '#error-container'.
    """
    canonical_user = excel_service.authenticate_viewer(username, password)
    if canonical_user:
        request.session["viewer"] = canonical_user
        # HTMX client-side redirect header
        return Response(content="", headers={"HX-Redirect": "/"})

    return templates.TemplateResponse(
        request=request,
        name="partials/login_error.html",
        context={
            "error_message": "Invalid username or password. Please verify your credentials.",
        },
        status_code=200,
    )


@app.get("/", response_class=HTMLResponse)
async def dashboard_page(request: Request):
    """
    Protected dashboard page for authenticated viewers.
    """
    viewer = request.session.get("viewer")
    if not viewer:
        return RedirectResponse(url="/login", status_code=303)

    is_admin = viewer.lower() == "admin"
    accounts = excel_service.get_viewer_accounts(viewer)
    currency_totals = compute_currency_totals(accounts, is_admin=is_admin)

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "viewer": viewer,
            "is_admin": is_admin,
            "accounts": accounts,
            "currency_totals": currency_totals,
        },
    )


@app.get("/partials/accounts", response_class=HTMLResponse)
async def partial_accounts(request: Request):
    """
    HTMX partial endpoint to refresh accounts and KPI balances.
    """
    viewer = request.session.get("viewer")
    if not viewer:
        return Response(content="", headers={"HX-Redirect": "/login"})

    is_admin = viewer.lower() == "admin"
    accounts = excel_service.get_viewer_accounts(viewer)
    currency_totals = compute_currency_totals(accounts, is_admin=is_admin)

    return templates.TemplateResponse(
        request=request,
        name="partials/accounts_grid.html",
        context={
            "viewer": viewer,
            "is_admin": is_admin,
            "accounts": accounts,
            "currency_totals": currency_totals,
        },
    )


@app.post("/logout")
@app.get("/logout")
async def logout_action(request: Request):
    """
    Clears session and redirects to login.
    """
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)


def main():
    import uvicorn
    uvicorn.run("web.app:app", host="0.0.0.0", port=8000, reload=True)


if __name__ == "__main__":
    main()

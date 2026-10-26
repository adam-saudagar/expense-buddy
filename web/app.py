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
app.add_middleware(SessionMiddleware, secret_key=config.SESSION_SECRET, max_age=86400 * 7)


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
    # Check if Microsoft 365 is connected
    if not excel_service.is_authenticated():
        return templates.TemplateResponse(
            request=request,
            name="partials/login_error.html",
            context={
                "error_message": "Microsoft 365 is not connected yet. Please run '!setup' in Discord to complete first-time authentication.",
            },
            status_code=200,
        )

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



def filter_and_paginate_transactions(
    all_txs: list,
    q: Optional[str] = None,
    account: Optional[str] = None,
    direction: Optional[str] = None,
    page: int = 1,
    per_page: int = 25,
) -> tuple:
    filtered = all_txs
    if account and account.strip():
        acc_lower = account.strip().lower()
        filtered = [
            tx for tx in filtered
            if tx.get("viewer_account", "").lower() == acc_lower or acc_lower in tx.get("display_account", "").lower()
        ]
    if direction and direction.strip():
        dir_lower = direction.strip().lower()
        filtered = [tx for tx in filtered if tx.get("direction", "").lower() == dir_lower]
    if q and q.strip():
        search_terms = q.strip().lower().split()
        def matches(tx):
            content = f"{tx.get('description', '')} {tx.get('category', '')} {tx.get('date', '')} {tx.get('display_account', '')}".lower()
            return all(term in content for term in search_terms)
        filtered = [tx for tx in filtered if matches(tx)]

    total_count = len(filtered)
    total_pages = max(1, (total_count + per_page - 1) // per_page)
    current_page = max(1, min(page, total_pages))
    start_idx = (current_page - 1) * per_page
    end_idx = start_idx + per_page
    paginated_txs = filtered[start_idx:end_idx]

    return paginated_txs, total_count, total_pages, current_page


@app.get("/", response_class=HTMLResponse)
async def dashboard_page(
    request: Request,
    q: Optional[str] = None,
    account: Optional[str] = None,
    direction: Optional[str] = None,
    page: int = 1,
):
    """
    Protected dashboard page for authenticated viewers.
    """
    viewer = request.session.get("viewer")
    if not viewer:
        return RedirectResponse(url="/login", status_code=303)

    is_admin = viewer.lower() == "admin"
    accounts = excel_service.get_viewer_accounts(viewer)
    currency_totals = compute_currency_totals(accounts, is_admin=is_admin)

    viewer_account_names = [a["name"] for a in accounts]
    all_txs = excel_service.get_viewer_transactions(viewer_account_names, is_admin=is_admin)
    paginated_txs, total_count, total_pages, current_page = filter_and_paginate_transactions(
        all_txs, q=q, account=account, direction=direction, page=page, per_page=25
    )

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "viewer": viewer,
            "is_admin": is_admin,
            "accounts": accounts,
            "currency_totals": currency_totals,
            "transactions": paginated_txs,
            "total_count": total_count,
            "total_pages": total_pages,
            "current_page": current_page,
            "query": q or "",
            "selected_account": account or "",
            "selected_direction": direction or "",
            "viewer_account_names": viewer_account_names,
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
    accounts = excel_service.get_viewer_accounts(viewer, force_refresh=True)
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


@app.get("/partials/transactions", response_class=HTMLResponse)
async def partial_transactions(
    request: Request,
    q: Optional[str] = None,
    account: Optional[str] = None,
    direction: Optional[str] = None,
    page: int = 1,
):
    """
    HTMX partial endpoint to filter and paginate transaction history.
    """
    viewer = request.session.get("viewer")
    if not viewer:
        return Response(content="", headers={"HX-Redirect": "/login"})

    is_admin = viewer.lower() == "admin"
    accounts = excel_service.get_viewer_accounts(viewer)
    viewer_account_names = [a["name"] for a in accounts]

    all_txs = excel_service.get_viewer_transactions(viewer_account_names, is_admin=is_admin)
    paginated_txs, total_count, total_pages, current_page = filter_and_paginate_transactions(
        all_txs, q=q, account=account, direction=direction, page=page, per_page=25
    )

    return templates.TemplateResponse(
        request=request,
        name="partials/transactions_table.html",
        context={
            "viewer": viewer,
            "is_admin": is_admin,
            "transactions": paginated_txs,
            "total_count": total_count,
            "total_pages": total_pages,
            "current_page": current_page,
            "query": q or "",
            "selected_account": account or "",
            "selected_direction": direction or "",
            "viewer_account_names": viewer_account_names,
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
    uvicorn.run("web.app:app", host=config.WEB_HOST, port=config.WEB_PORT)


if __name__ == "__main__":
    main()


from typing import List, Optional

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

from src.models.account import Account
from src.models.perspective import AccountView, Perspective
from src.web.deps import excel_service
from src.web.helpers import (
    compute_currency_totals,
    filter_active_accounts,
    filter_and_paginate_transactions,
)
from src.web.history import annotate_running_balances
from src.web.templates import templates

router = APIRouter(tags=["dashboard"])


def _filtered_account_view(
    all_accounts: List[Account],
    perspective: Perspective,
    account_name: Optional[str],
) -> Optional[AccountView]:
    """
    Input: the viewer's accounts, their perspective, and the raw account filter value.
    Output: the matching card when the filter names one of their accounts, otherwise
    None. The card carries the currency and colour the Balance column needs.
    """
    wanted = (account_name or "").strip().lower()
    if not wanted:
        return None
    match = next((a for a in all_accounts if a.name.strip().lower() == wanted), None)
    return perspective.account_view(match) if match else None


@router.get("/", response_class=HTMLResponse)
async def dashboard_page(
    request: Request,
    q: Optional[str] = None,
    account: Optional[str] = None,
    direction: Optional[str] = None,
    page: int = 1,
):
    """Protected dashboard page for authenticated viewers."""
    viewer = request.session.get("viewer")
    if not viewer:
        return RedirectResponse(url="/login", status_code=303)

    perspective = Perspective.of(viewer)
    is_admin = perspective is Perspective.ADMIN
    all_accounts = excel_service.get_viewer_accounts(viewer)
    accounts = filter_active_accounts([perspective.account_view(a) for a in all_accounts])
    currency_totals = compute_currency_totals(accounts, perspective)

    viewer_account_names = [a.name for a in all_accounts]
    all_txs = excel_service.get_viewer_transactions(viewer_account_names, is_admin=is_admin)
    balance_account = _filtered_account_view(all_accounts, perspective, account)
    rows = annotate_running_balances(all_txs, balance_account.account if balance_account else None)
    paginated_rows, total_count, total_pages, current_page = filter_and_paginate_transactions(
        rows, q=q, account=account, direction=direction, page=page, per_page=25
    )

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "viewer": viewer,
            "is_admin": is_admin,
            "accounts": accounts,
            "currency_totals": currency_totals,
            "transactions": paginated_rows,
            "balance_account": balance_account,
            "total_count": total_count,
            "total_pages": total_pages,
            "current_page": current_page,
            "query": q or "",
            "selected_account": account or "",
            "selected_direction": direction or "",
            "viewer_account_names": viewer_account_names,
        },
    )


@router.get("/partials/accounts", response_class=HTMLResponse)
async def partial_accounts(request: Request):
    """HTMX partial endpoint to refresh accounts and KPI balances."""
    viewer = request.session.get("viewer")
    if not viewer:
        return Response(content="", headers={"HX-Redirect": "/login"})

    perspective = Perspective.of(viewer)
    is_admin = perspective is Perspective.ADMIN
    all_accounts = excel_service.get_viewer_accounts(viewer, force_refresh=True)
    accounts = filter_active_accounts([perspective.account_view(a) for a in all_accounts])
    currency_totals = compute_currency_totals(accounts, perspective)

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


@router.get("/partials/transactions", response_class=HTMLResponse)
async def partial_transactions(
    request: Request,
    q: Optional[str] = None,
    account: Optional[str] = None,
    direction: Optional[str] = None,
    page: int = 1,
):
    """HTMX partial endpoint to filter and paginate transaction history."""
    viewer = request.session.get("viewer")
    if not viewer:
        return Response(content="", headers={"HX-Redirect": "/login"})

    perspective = Perspective.of(viewer)
    is_admin = perspective is Perspective.ADMIN
    accounts = excel_service.get_viewer_accounts(viewer)
    viewer_account_names = [a.name for a in accounts]

    all_txs = excel_service.get_viewer_transactions(viewer_account_names, is_admin=is_admin)
    balance_account = _filtered_account_view(accounts, perspective, account)
    rows = annotate_running_balances(all_txs, balance_account.account if balance_account else None)
    paginated_rows, total_count, total_pages, current_page = filter_and_paginate_transactions(
        rows, q=q, account=account, direction=direction, page=page, per_page=25
    )

    return templates.TemplateResponse(
        request=request,
        name="partials/transactions_table.html",
        context={
            "viewer": viewer,
            "is_admin": is_admin,
            "transactions": paginated_rows,
            "balance_account": balance_account,
            "total_count": total_count,
            "total_pages": total_pages,
            "current_page": current_page,
            "query": q or "",
            "selected_account": account or "",
            "selected_direction": direction or "",
            "viewer_account_names": viewer_account_names,
        },
    )

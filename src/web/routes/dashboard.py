from typing import Optional

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

from src.models.perspective import Perspective
from src.web.deps import excel_service
from src.web.helpers import (
    compute_currency_totals,
    filter_active_accounts,
    filter_and_paginate_transactions,
)
from src.web.templates import templates

router = APIRouter(tags=["dashboard"])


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

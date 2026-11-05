from typing import Optional

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from src.web.deps import excel_service
from src.web.templates import templates
from src.web.analytics_service import (
    compute_50_30_20_split,
    compute_budget_overview,
    compute_category_breakdown,
    compute_mom_anomalies,
    compute_monthly_cashflow_series,
    compute_net_worth_series,
    resolve_date_range,
)

router = APIRouter(tags=["analytics"])


@router.get("/analytics", response_class=HTMLResponse)
async def analytics_page(
    request: Request,
    range: Optional[str] = "this_month",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
):
    """Admin financial analytics overview with interactive charts and KPI metrics."""
    viewer = request.session.get("viewer")
    if not viewer:
        return RedirectResponse(url="/login", status_code=303)
    if viewer.lower() != "admin":
        return RedirectResponse(url="/", status_code=303)

    accounts = excel_service.get_viewer_accounts("admin")
    account_names = [a["name"] for a in accounts]
    transactions = excel_service.get_viewer_transactions(account_names, is_admin=True)
    rates = excel_service.get_exchange_rates()

    # Extract unique months for quick selector pills
    unique_months = set()
    for tx in transactions:
        d = tx.get("date", "")
        if len(d) >= 7 and d[:4].isdigit():
            unique_months.add(d[:7])
    sorted_months = sorted(unique_months, reverse=True)
    recent_months = sorted_months[:6]

    eff_start, eff_end = resolve_date_range(range_key=range, custom_start=start_date, custom_end=end_date)

    budget_overview = compute_budget_overview(transactions)
    category_breakdown = compute_category_breakdown(transactions, start_date=eff_start, end_date=eff_end)
    net_worth_data = compute_net_worth_series(accounts, transactions, rates)
    cashflow_data = compute_monthly_cashflow_series(transactions, months_limit=12)
    mom_anomalies = compute_mom_anomalies(transactions)
    split_50_30_20 = compute_50_30_20_split(transactions, start_date=eff_start, end_date=eff_end)

    return templates.TemplateResponse(
        request=request,
        name="analytics.html",
        context={
            "viewer": viewer,
            "is_admin": True,
            "selected_range": range or "this_month",
            "start_date": eff_start or "",
            "end_date": eff_end or "",
            "recent_months": recent_months,
            "budget_overview": budget_overview,
            "category_breakdown": category_breakdown,
            "net_worth_data": net_worth_data,
            "cashflow_data": cashflow_data,
            "mom_anomalies": mom_anomalies,
            "split_50_30_20": split_50_30_20,
        },
    )


@router.get("/analytics/partials/category-transactions", response_class=HTMLResponse)
async def partial_category_transactions(
    request: Request,
    category: str,
    range: Optional[str] = "this_month",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
):
    """HTMX drill-down endpoint: returns list of transactions contributing to a clicked category."""
    viewer = request.session.get("viewer")
    if not viewer or viewer.lower() != "admin":
        return Response(content="", headers={"HX-Redirect": "/login"})

    accounts = excel_service.get_viewer_accounts("admin")
    account_names = [a["name"] for a in accounts]
    transactions = excel_service.get_viewer_transactions(account_names, is_admin=True)

    eff_start, eff_end = resolve_date_range(range_key=range, custom_start=start_date, custom_end=end_date)
    cat_clean = category.strip().lower()

    filtered = []
    for tx in transactions:
        if tx.get("type", "").lower() != "expense":
            continue
        if tx.get("category", "").strip().lower() != cat_clean:
            continue
        d = tx.get("date", "")
        if eff_start and d < eff_start:
            continue
        if eff_end and d > eff_end:
            continue
        filtered.append(tx)

    total_cat_eur = sum(float(tx.get("amount_eur", 0.0) or 0.0) for tx in filtered)
    date_label = f" ({eff_start} to {eff_end})" if eff_start else " (All Time)"

    return templates.TemplateResponse(
        request=request,
        name="partials/analytics_drilldown.html",
        context={
            "title": f"Category: {category}",
            "subtitle": f"{len(filtered)} transaction(s) totaling €{total_cat_eur:,.2f}{date_label}",
            "transactions": filtered,
            "drilldown_type": "category",
        },
    )


@router.get("/analytics/partials/date-transactions", response_class=HTMLResponse)
async def partial_date_transactions(
    request: Request,
    date: str,
):
    """HTMX drill-down endpoint: returns list of transactions on a selected timeline date."""
    viewer = request.session.get("viewer")
    if not viewer or viewer.lower() != "admin":
        return Response(content="", headers={"HX-Redirect": "/login"})

    accounts = excel_service.get_viewer_accounts("admin")
    account_names = [a["name"] for a in accounts]
    transactions = excel_service.get_viewer_transactions(account_names, is_admin=True)

    target_date = date.strip()
    filtered = [tx for tx in transactions if tx.get("date", "").strip() == target_date]

    total_day_expense = sum(
        float(tx.get("amount_eur", 0.0) or 0.0)
        for tx in filtered
        if tx.get("type", "").lower() == "expense"
    )
    total_day_income = sum(
        float(tx.get("amount_eur", 0.0) or 0.0)
        for tx in filtered
        if tx.get("type", "").lower() == "income"
    )

    return templates.TemplateResponse(
        request=request,
        name="partials/analytics_drilldown.html",
        context={
            "title": f"Transactions on {target_date}",
            "subtitle": f"{len(filtered)} recorded transaction(s) • Total Expense: €{total_day_expense:,.2f} • Total Income: €{total_day_income:,.2f}",
            "transactions": filtered,
            "drilldown_type": "date",
        },
    )


@router.get("/analytics/api/category-chart", response_class=JSONResponse)
async def api_category_chart(
    request: Request,
    range: Optional[str] = "this_month",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
):
    """JSON API endpoint to dynamically update charts when changing range filters."""
    viewer = request.session.get("viewer")
    if not viewer or viewer.lower() != "admin":
        return JSONResponse(status_code=403, content={"error": "Unauthorized"})

    accounts = excel_service.get_viewer_accounts("admin")
    account_names = [a["name"] for a in accounts]
    transactions = excel_service.get_viewer_transactions(account_names, is_admin=True)

    eff_start, eff_end = resolve_date_range(range_key=range, custom_start=start_date, custom_end=end_date)
    breakdown = compute_category_breakdown(transactions, start_date=eff_start, end_date=eff_end)
    split = compute_50_30_20_split(transactions, start_date=eff_start, end_date=eff_end)

    return JSONResponse(content={
        "breakdown": breakdown,
        "split": split,
        "start_date": eff_start,
        "end_date": eff_end,
    })

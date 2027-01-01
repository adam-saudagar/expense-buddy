from dataclasses import asdict
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from src.core.utils import get_current_date
from src.models.transaction import TransactionKind
from src.web.deps import repository
from src.web.templates import templates
from src.web.analytics_service import (
    compute_budget_overview,
    compute_category_breakdown,
    compute_category_monthly_series,
    compute_monthly_cashflow_series,
    compute_net_worth_series,
    group_by_description,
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

    accounts = repository.get_viewer_accounts("admin")
    account_names = [a.name for a in accounts]
    transactions = repository.get_viewer_transactions(account_names, is_admin=True)
    rates = repository.get_exchange_rates()

    # Extract unique months for quick selector pills
    unique_months = set()
    for tx in transactions:
        d = tx.date
        if len(d) >= 7 and d[:4].isdigit():
            unique_months.add(d[:7])
    sorted_months = sorted(unique_months, reverse=True)
    recent_months = sorted_months[:6]

    eff_start, eff_end = resolve_date_range(range_key=range, custom_start=start_date, custom_end=end_date)

    today = get_current_date()
    current_month = today[:7]
    budget_overview = compute_budget_overview(
        repository.get_month_expense_eur(current_month),
        repository.get_budget(current_month),
        today,
    )
    category_breakdown = compute_category_breakdown(transactions, start_date=eff_start, end_date=eff_end)
    net_worth_data = compute_net_worth_series(accounts, transactions, rates)
    cashflow_data = compute_monthly_cashflow_series(transactions, months_limit=12)

    return templates.TemplateResponse(
        request=request,
        name="analytics.html",
        context={
            "viewer": viewer,
            "is_admin": True,
            # Explicit dates win over the preset, so the picker is what lights up on a
            # reload of a custom window rather than whichever pill happens to be named.
            "selected_range": "custom" if (start_date and end_date) else (range or "this_month"),
            "start_date": eff_start or "",
            "end_date": eff_end or "",
            "recent_months": recent_months,
            "budget_overview": budget_overview,
            "category_breakdown": category_breakdown,
            "net_worth_data": net_worth_data,
            "cashflow_data": cashflow_data,
        },
    )


def _drilldown_query(
    category: str,
    range_key: Optional[str],
    start_date: Optional[str],
    end_date: Optional[str],
) -> str:
    """
    Input: the category a drill-down was opened for, the range preset or explicit dates.
    Output: the query string every link inside the partial appends to, so a group row and
    its back link keep the same category and date filter the reader arrived with.
    """
    query = f"?category={quote(category)}&range={quote(range_key or 'this_month')}"
    if start_date and end_date:
        query += f"&start_date={quote(start_date)}&end_date={quote(end_date)}"
    return query


@router.get("/analytics/partials/category-transactions", response_class=HTMLResponse)
async def partial_category_transactions(
    request: Request,
    category: str,
    range: Optional[str] = "this_month",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    group_key: Optional[str] = None,
):
    """
    HTMX drill-down endpoint for one category. Two states from one partial:
    in: the category name, the range filter (preset key or explicit dates), and an
    optional `group_key` naming one merged group.
    out: HTML rows — merged spend groups (largest first), or that one group's own
    transactions by amount_eur descending.
    """
    viewer = request.session.get("viewer")
    if not viewer or viewer.lower() != "admin":
        return Response(content="", headers={"HX-Redirect": "/login"})

    accounts = repository.get_viewer_accounts("admin")
    account_names = [a.name for a in accounts]
    all_transactions = repository.get_viewer_transactions(account_names, is_admin=True)

    eff_start, eff_end = resolve_date_range(range_key=range, custom_start=start_date, custom_end=end_date)
    cat_clean = category.strip().lower()

    filtered = []
    for tx in all_transactions:
        if tx.kind is not TransactionKind.EXPENSE:
            continue
        if tx.category.strip().lower() != cat_clean:
            continue
        d = tx.date
        if eff_start and d < eff_start:
            continue
        if eff_end and d > eff_end:
            continue
        filtered.append(tx)

    total_cat_eur = sum(float(tx.amount_eur or 0.0) for tx in filtered)
    date_label = f" ({eff_start} to {eff_end})" if eff_start else " (All Time)"

    # A group_key selects one merged group by its normalised key, recomputed here from
    # the same filtered set so the grouping the reader clicked is the grouping it gets.
    # The alias table is read per request but cached, so naming a merge costs nothing.
    groups = group_by_description(filtered, repository.get_description_aliases())
    selected = None
    if group_key:
        wanted = group_key.strip().lower()
        selected = next((g for g in groups if g.key == wanted), None)

    if selected is not None:
        drilldown_type = "category-group"
        title = f"{selected.label} · {category}"
        subtitle = f"{selected.count} transaction(s) totaling €{selected.total_eur:,.2f}"
        transactions = selected.transactions
    else:
        drilldown_type = "category"
        title = f"Category: {category}"
        subtitle = (
            f"{len(filtered)} transaction(s) in {len(groups)} group(s) "
            f"totaling €{total_cat_eur:,.2f}{date_label}"
        )
        transactions = []

    # Monthly expense trend for this category: last 12 months, independent of the
    # page's date range filter, so the trend stays consistent as the user drills around.
    monthly_series = compute_category_monthly_series(category, all_transactions)

    return templates.TemplateResponse(
        request=request,
        name="partials/analytics_drilldown.html",
        context={
            "title": title,
            "subtitle": subtitle,
            "category_name": category,
            "category_monthly_series": monthly_series,
            "transactions": transactions,
            "groups": groups if selected is None else [],
            "selected_group": selected,
            "drilldown_type": drilldown_type,
            # Every link inside the partial rebuilds from this, so a group or the toggle
            # keeps the category, the preset range and any explicit dates it arrived with.
            "drilldown_query": _drilldown_query(category, range, start_date, end_date),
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

    accounts = repository.get_viewer_accounts("admin")
    account_names = [a.name for a in accounts]
    transactions = repository.get_viewer_transactions(account_names, is_admin=True)

    target_date = date.strip()
    filtered = [tx for tx in transactions if tx.date.strip() == target_date]

    total_day_expense = sum(
        float(tx.amount_eur or 0.0)
        for tx in filtered
        if tx.kind is TransactionKind.EXPENSE
    )
    total_day_income = sum(
        float(tx.amount_eur or 0.0)
        for tx in filtered
        if tx.kind is TransactionKind.INCOME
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

    accounts = repository.get_viewer_accounts("admin")
    account_names = [a.name for a in accounts]
    transactions = repository.get_viewer_transactions(account_names, is_admin=True)

    eff_start, eff_end = resolve_date_range(range_key=range, custom_start=start_date, custom_end=end_date)
    breakdown = compute_category_breakdown(transactions, start_date=eff_start, end_date=eff_end)

    return JSONResponse(content={
        "breakdown": asdict(breakdown),
        "start_date": eff_start,
        "end_date": eff_end,
    })

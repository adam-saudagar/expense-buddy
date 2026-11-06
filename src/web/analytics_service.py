import calendar
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from src.core.utils import get_current_date


NEEDS_KEYWORDS = {
    "rent", "grocer", "grocery", "groceries", "utility", "utilities", "electricity",
    "water", "gas", "bill", "bills", "insurance", "health", "healthcare", "medical",
    "doctor", "pharmacy", "medicine", "commute", "transport", "transit", "fuel",
    "petrol", "tax", "taxes", "education", "tuition"
}

WANTS_KEYWORDS = {
    "dining", "restaurant", "cafe", "coffee", "food", "takeout", "shopping",
    "clothes", "clothing", "entertainment", "movie", "movies", "game", "games",
    "subscription", "subscriptions", "netflix", "spotify", "travel", "flight",
    "hotel", "vacation", "trip", "hobby", "hobbies", "personal", "gift", "gifts",
    "party", "leisure", "snack", "snacks"
}


def normalize_to_eur(amount: float, currency: str, rates: Dict[str, float]) -> float:
    """Converts an amount from the specified currency to EUR using rates where EUR = 1.0."""
    if not amount:
        return 0.0
    rate = rates.get(currency.strip().upper(), 1.0)
    if rate <= 0:
        rate = 1.0
    return round(amount / rate, 2)


def classify_category(category_name: str) -> str:
    """Classifies an expense category as 'needs' or 'wants'."""
    cat_lower = (category_name or "").strip().lower()
    for kw in NEEDS_KEYWORDS:
        if kw in cat_lower:
            return "needs"
    for kw in WANTS_KEYWORDS:
        if kw in cat_lower:
            return "wants"
    return "wants"


def resolve_date_range(
    range_key: Optional[str] = None,
    custom_start: Optional[str] = None,
    custom_end: Optional[str] = None,
    today_str: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Resolves range presets ('this_month', 'last_month', '3m', '6m', 'ytd', 'all', or 'YYYY-MM')
    into (start_date_str, end_date_str).
    """
    if custom_start and custom_end:
        return custom_start.strip(), custom_end.strip()

    today = datetime.strptime(today_str or get_current_date(), "%Y-%m-%d").date()

    if not range_key or range_key == "this_month":
        start_date = date(today.year, today.month, 1)
        _, last_day = calendar.monthrange(today.year, today.month)
        end_date = date(today.year, today.month, last_day)
        return start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d")

    if range_key == "last_month":
        if today.month == 1:
            prev_year = today.year - 1
            prev_month = 12
        else:
            prev_year = today.year
            prev_month = today.month - 1
        _, last_day = calendar.monthrange(prev_year, prev_month)
        start_date = date(prev_year, prev_month, 1)
        end_date = date(prev_year, prev_month, last_day)
        return start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d")

    if range_key == "7d":
        start_date = today - timedelta(days=7)
        return start_date.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")

    if range_key == "30d":
        start_date = today - timedelta(days=30)
        return start_date.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")

    if range_key == "3m":
        start_date = today - timedelta(days=90)
        return start_date.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")

    if range_key == "6m":
        start_date = today - timedelta(days=180)
        return start_date.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")

    if range_key == "ytd":
        start_date = date(today.year, 1, 1)
        return start_date.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")

    if range_key == "all":
        return None, None

    # Check for direct 'YYYY-MM' format
    parts = range_key.split("-")
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        yr, mo = int(parts[0]), int(parts[1])
        _, last_day = calendar.monthrange(yr, mo)
        return f"{yr:04d}-{mo:02d}-01", f"{yr:04d}-{mo:02d}-{last_day:02d}"

    # Fallback: this month
    start_date = date(today.year, today.month, 1)
    _, last_day = calendar.monthrange(today.year, today.month)
    return start_date.strftime("%Y-%m-%d"), date(today.year, today.month, last_day).strftime("%Y-%m-%d")


def compute_budget_overview(
    transactions: List[dict],
    current_date_str: Optional[str] = None,
) -> dict:
    """
    Computes current remaining budget, month spend to date, burn rate pace,
    and projected month-end forecast in EUR.
    """
    today = datetime.strptime(current_date_str or get_current_date(), "%Y-%m-%d").date()
    cur_month_str = today.strftime("%Y-%m")
    _, days_in_month = calendar.monthrange(today.year, today.month)
    day_of_month = today.day
    days_left = max(0, days_in_month - day_of_month)

    # Filter transactions for current month
    cur_month_txs = [
        tx for tx in transactions
        if tx.get("date", "").startswith(cur_month_str)
    ]

    total_spent_eur = sum(
        float(tx.get("amount_eur", 0.0) or 0.0)
        for tx in cur_month_txs
        if tx.get("type", "").lower() == "expense"
    )

    # Look for the latest recorded budget_left or budget_allowance
    budget_allowance = 0.0
    budget_left: Optional[float] = None

    # Check for non-zero budget_allowance in current month
    for tx in cur_month_txs:
        allowance = tx.get("budget_allowance")
        if allowance and isinstance(allowance, (int, float)) and allowance > 0:
            budget_allowance += float(allowance)

    # Find the latest budget_left value from the chronological end (newest first)
    sorted_txs_desc = sorted(
        transactions,
        key=lambda tx: (tx.get("serial_date") or 0, tx.get("date", "")),
        reverse=True,
    )
    for tx in sorted_txs_desc:
        b_val = tx.get("budget_left")
        if b_val is not None and isinstance(b_val, (int, float)):
            budget_left = float(b_val)
            break

    # If no budget allowance was explicitly recorded for this month,
    # estimate allowance as (budget_left + total_spent_eur) if budget_left is positive
    if budget_allowance <= 0:
        if budget_left is not None and budget_left > 0:
            budget_allowance = budget_left + total_spent_eur
        else:
            budget_allowance = total_spent_eur  # fallback

    if budget_left is None:
        budget_left = max(0.0, budget_allowance - total_spent_eur)

    # Burn pace calculations
    days_passed = max(1, day_of_month)
    daily_burn_pace = round(total_spent_eur / days_passed, 2)
    daily_allowable_pace = round(budget_left / max(1, days_left), 2) if days_left > 0 and budget_left > 0 else 0.0

    projected_month_end_spend = round(total_spent_eur + (daily_burn_pace * days_left), 2)
    projected_surplus_deficit = round(budget_allowance - projected_month_end_spend, 2)

    runway_days = round(budget_left / daily_burn_pace, 1) if daily_burn_pace > 0 and budget_left > 0 else 0.0

    # Status indicator
    if budget_left < 0:
        status = "danger"
        status_label = "Budget Exceeded"
        status_color = "rose"
    elif daily_burn_pace > daily_allowable_pace and days_left > 0:
        status = "warning"
        status_label = "Pacing Fast"
        status_color = "amber"
    else:
        status = "safe"
        status_label = "On Track"
        status_color = "emerald"

    return {
        "budget_allowance": round(budget_allowance, 2),
        "total_spent_eur": round(total_spent_eur, 2),
        "budget_left": round(budget_left, 2),
        "day_of_month": day_of_month,
        "days_left": days_left,
        "days_in_month": days_in_month,
        "daily_burn_pace": daily_burn_pace,
        "daily_allowable_pace": daily_allowable_pace,
        "projected_month_end_spend": projected_month_end_spend,
        "projected_surplus_deficit": projected_surplus_deficit,
        "runway_days": runway_days,
        "status": status,
        "status_label": status_label,
        "status_color": status_color,
    }


def compute_category_breakdown(
    transactions: List[dict],
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> dict:
    """
    Computes total expense per category in EUR within [start_date, end_date].
    Returns sorted categories with amounts and percentages for Chart.js.
    """
    category_totals: Dict[str, float] = {}

    for tx in transactions:
        if tx.get("type", "").lower() != "expense":
            continue
        d = tx.get("date", "")
        if start_date and d < start_date:
            continue
        if end_date and d > end_date:
            continue

        cat = (tx.get("category", "") or "General").strip()
        amt = float(tx.get("amount_eur", 0.0) or 0.0)
        category_totals[cat] = category_totals.get(cat, 0.0) + amt

    total_expense = sum(category_totals.values())
    sorted_items = sorted(category_totals.items(), key=lambda x: x[1], reverse=True)

    labels = []
    data = []
    percentages = []
    categories = []

    for name, amt in sorted_items:
        rounded_amt = round(amt, 2)
        pct = round((amt / total_expense * 100), 1) if total_expense > 0 else 0.0
        labels.append(name)
        data.append(rounded_amt)
        percentages.append(pct)
        categories.append({
            "name": name,
            "amount": rounded_amt,
            "pct": pct,
        })

    return {
        "labels": labels,
        "data": data,
        "percentages": percentages,
        "total_eur": round(total_expense, 2),
        "categories": categories,
    }


def compute_net_worth_series(
    accounts: List[dict],
    transactions: List[dict],
    rates: Dict[str, float],
) -> dict:
    """
    Calculates historical Net Worth timeline in EUR chronologically.
    Accounts: [Account Name, Currency, Initial, Total In, Total Out, Current Balance, Account Type]
    Net Worth = Assets (Current + Saving + Receivable) - Liabilities (Payable).
    """
    if not accounts:
        return {"dates": [], "net_worth": [], "assets": [], "liabilities": [], "current": 0.0}

    # Build account maps
    acc_currencies = {}
    acc_types = {}
    current_balances = {}

    for a in accounts:
        name = a["name"].strip().lower()
        curr = a.get("currency", "EUR") or "EUR"
        acc_type = a.get("account_type", "current") or "current"
        bal = float(a.get("current_balance", 0.0) or 0.0)
        acc_currencies[name] = curr
        acc_types[name] = acc_type
        current_balances[name] = bal

    def calculate_total_net(balances: Dict[str, float]) -> Tuple[float, float, float]:
        assets_eur = 0.0
        liabilities_eur = 0.0
        for acc_name, bal in balances.items():
            curr = acc_currencies.get(acc_name, "EUR")
            rate = rates.get(curr.upper(), 1.0) or 1.0
            bal_eur = bal / rate
            t = acc_types.get(acc_name, "current")
            if t == "payable":
                # Payable balance is liability (debt)
                liabilities_eur += bal_eur
            else:
                # Current, Saving, Receivable are assets
                assets_eur += bal_eur
        net_eur = assets_eur - liabilities_eur
        return round(net_eur, 2), round(assets_eur, 2), round(liabilities_eur, 2)

    # Sort transactions chronologically (oldest to newest)
    sorted_txs = sorted(
        transactions,
        key=lambda tx: (tx.get("serial_date") or 0, tx.get("date", ""))
    )

    # Work backwards from current balances to find historical balances per transaction date
    # Or work forwards from initial balances.
    # We use initial balances to work forward:
    running_balances = {
        a["name"].strip().lower(): float(a.get("initial", 0.0) or 0.0)
        for a in accounts
    }

    daily_points: Dict[str, Tuple[float, float, float]] = {}

    for tx in sorted_txs:
        d = tx.get("date", "")
        if not d:
            continue

        from_acc = tx.get("from_account", "").strip().lower()
        to_acc = tx.get("to_account", "").strip().lower()
        tx_type = tx.get("type", "").lower()
        amount = float(tx.get("amount", 0.0) or 0.0)

        if tx_type == "expense":
            if from_acc in running_balances:
                running_balances[from_acc] -= amount
        elif tx_type == "income":
            if to_acc in running_balances:
                running_balances[to_acc] += amount
        elif tx_type == "transfer":
            if from_acc in running_balances:
                running_balances[from_acc] -= amount
            if to_acc in running_balances:
                running_balances[to_acc] += amount

        net_val, assets_val, liab_val = calculate_total_net(running_balances)
        daily_points[d] = (net_val, assets_val, liab_val)

    # Ensure current balances are accurately represented at the end
    latest_net, latest_assets, latest_liab = calculate_total_net(current_balances)
    today_str = get_current_date()
    daily_points[today_str] = (latest_net, latest_assets, latest_liab)

    # Sort timeline by date
    sorted_dates = sorted(daily_points.keys())
    net_worth_list = [daily_points[d][0] for d in sorted_dates]
    assets_list = [daily_points[d][1] for d in sorted_dates]
    liab_list = [daily_points[d][2] for d in sorted_dates]

    change_abs = round(net_worth_list[-1] - net_worth_list[0], 2) if len(net_worth_list) > 1 else 0.0
    start_val = net_worth_list[0] if net_worth_list else 1.0
    change_pct = round((change_abs / abs(start_val) * 100), 1) if abs(start_val) > 0.001 else 0.0

    return {
        "dates": sorted_dates,
        "net_worth": net_worth_list,
        "assets": assets_list,
        "liabilities": liab_list,
        "current_net_worth": latest_net,
        "current_assets": latest_assets,
        "current_liabilities": latest_liab,
        "change_abs": change_abs,
        "change_pct": change_pct,
    }


def compute_monthly_cashflow_series(
    transactions: List[dict],
    months_limit: int = 12,
) -> dict:
    """
    Computes monthly Income, Expense, Net Cashflow, and Savings Rate % in EUR
    over the most recent N months.
    """
    monthly_data: Dict[str, Dict[str, float]] = {}

    for tx in transactions:
        d = tx.get("date", "")
        if len(d) < 7:
            continue
        ym = d[:7]  # 'YYYY-MM'
        tx_type = tx.get("type", "").lower()
        amt_eur = float(tx.get("amount_eur", 0.0) or 0.0)

        if ym not in monthly_data:
            monthly_data[ym] = {"income": 0.0, "expense": 0.0}

        if tx_type == "income":
            monthly_data[ym]["income"] += amt_eur
        elif tx_type == "expense":
            monthly_data[ym]["expense"] += amt_eur

    # Sort chronological months
    sorted_months = sorted(monthly_data.keys())
    if months_limit and len(sorted_months) > months_limit:
        sorted_months = sorted_months[-months_limit:]

    labels = []
    income_series = []
    expense_series = []
    net_series = []
    savings_rates = []

    for ym in sorted_months:
        inc = round(monthly_data[ym]["income"], 2)
        exp = round(monthly_data[ym]["expense"], 2)
        net = round(inc - exp, 2)
        rate = round(((inc - exp) / inc * 100), 1) if inc > 0 else (0.0 if exp == 0 else -100.0)

        # Label: 'Nov 2026'
        try:
            dt = datetime.strptime(ym, "%Y-%m")
            label = dt.strftime("%b %Y")
        except ValueError:
            label = ym

        labels.append(label)
        income_series.append(inc)
        expense_series.append(exp)
        net_series.append(net)
        savings_rates.append(rate)

    return {
        "months": sorted_months,
        "labels": labels,
        "income": income_series,
        "expense": expense_series,
        "net": net_series,
        "savings_rate": savings_rates,
    }


def compute_mom_anomalies(
    transactions: List[dict],
    selected_month: Optional[str] = None,
) -> dict:
    """
    Detects category spending spikes and month-over-month variances.
    Compares selected_month against previous month and rolling 3-month baseline.
    """
    today = datetime.strptime(get_current_date(), "%Y-%m-%d").date()
    target_ym = selected_month or today.strftime("%Y-%m")

    # Group expenses by month and category
    month_cat_spend: Dict[str, Dict[str, float]] = {}

    for tx in transactions:
        if tx.get("type", "").lower() != "expense":
            continue
        d = tx.get("date", "")
        if len(d) < 7:
            continue
        ym = d[:7]
        cat = (tx.get("category", "") or "General").strip()
        amt = float(tx.get("amount_eur", 0.0) or 0.0)

        if ym not in month_cat_spend:
            month_cat_spend[ym] = {}
        month_cat_spend[ym][cat] = month_cat_spend[ym].get(cat, 0.0) + amt

    # Determine previous month
    target_dt = datetime.strptime(target_ym, "%Y-%m").date()
    if target_dt.month == 1:
        prev_dt = date(target_dt.year - 1, 12, 1)
    else:
        prev_dt = date(target_dt.year, target_dt.month - 1, 1)
    prev_ym = prev_dt.strftime("%Y-%m")

    # Determine rolling 3 prior months
    prior_3_months = []
    cur_d = prev_dt
    for _ in range(3):
        prior_3_months.append(cur_d.strftime("%Y-%m"))
        if cur_d.month == 1:
            cur_d = date(cur_d.year - 1, 12, 1)
        else:
            cur_d = date(cur_d.year, cur_d.month - 1, 1)

    current_spends = month_cat_spend.get(target_ym, {})
    prev_spends = month_cat_spend.get(prev_ym, {})

    rising = []
    declining = []
    anomalies = []

    for cat, cur_amt in current_spends.items():
        prev_amt = prev_spends.get(cat, 0.0)
        diff_abs = round(cur_amt - prev_amt, 2)
        diff_pct = round((diff_abs / prev_amt * 100), 1) if prev_amt > 0 else (100.0 if cur_amt > 0 else 0.0)

        # Baseline average
        prior_amts = [month_cat_spend.get(m, {}).get(cat, 0.0) for m in prior_3_months if m in month_cat_spend]
        avg_3m = sum(prior_amts) / len(prior_amts) if prior_amts else prev_amt

        item = {
            "category": cat,
            "current_amt": round(cur_amt, 2),
            "prev_amt": round(prev_amt, 2),
            "avg_3m": round(avg_3m, 2),
            "diff_abs": diff_abs,
            "diff_pct": diff_pct,
        }

        # Anomaly detection: spend > €50 and > 1.5x of 3-month average
        if cur_amt > 50.0 and avg_3m > 0 and (cur_amt >= 1.5 * avg_3m):
            item["anomaly_reason"] = f"+{diff_pct}% vs baseline"
            anomalies.append(item)

        if diff_abs > 0:
            rising.append(item)
        elif diff_abs < 0:
            declining.append(item)

    rising.sort(key=lambda x: x["diff_abs"], reverse=True)
    declining.sort(key=lambda x: x["diff_abs"])
    anomalies.sort(key=lambda x: x["diff_abs"], reverse=True)

    return {
        "target_month": target_ym,
        "prev_month": prev_ym,
        "rising": rising[:5],
        "declining": declining[:5],
        "anomalies": anomalies,
    }


def compute_50_30_20_split(
    transactions: List[dict],
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> dict:
    """
    Computes Needs vs Wants vs Savings breakdown against the 50/30/20 benchmark.
    """
    needs_eur = 0.0
    wants_eur = 0.0
    total_income_eur = 0.0

    for tx in transactions:
        d = tx.get("date", "")
        if start_date and d < start_date:
            continue
        if end_date and d > end_date:
            continue

        tx_type = tx.get("type", "").lower()
        amt_eur = float(tx.get("amount_eur", 0.0) or 0.0)

        if tx_type == "expense":
            cat = tx.get("category", "")
            classification = classify_category(cat)
            if classification == "needs":
                needs_eur += amt_eur
            else:
                wants_eur += amt_eur
        elif tx_type == "income":
            total_income_eur += amt_eur

    total_expense = needs_eur + wants_eur
    # Savings is net income minus expenses (if positive), or 0
    savings_eur = max(0.0, total_income_eur - total_expense) if total_income_eur > 0 else 0.0
    grand_total = total_income_eur if total_income_eur > total_expense else total_expense

    needs_pct = round((needs_eur / grand_total * 100), 1) if grand_total > 0 else 0.0
    wants_pct = round((wants_eur / grand_total * 100), 1) if grand_total > 0 else 0.0
    savings_pct = round((savings_eur / grand_total * 100), 1) if grand_total > 0 else 0.0

    return {
        "needs_eur": round(needs_eur, 2),
        "needs_pct": needs_pct,
        "needs_benchmark": 50,
        "wants_eur": round(wants_eur, 2),
        "wants_pct": wants_pct,
        "wants_benchmark": 30,
        "savings_eur": round(savings_eur, 2),
        "savings_pct": savings_pct,
        "savings_benchmark": 20,
        "total_expense_eur": round(total_expense, 2),
        "total_income_eur": round(total_income_eur, 2),
    }

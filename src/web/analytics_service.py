import calendar
import re
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Tuple

from src.core.money import is_zero
from src.core.utils import get_current_date
from src.models.analytics import (
    BudgetOverview,
    CashflowSeries,
    CategoryBreakdown,
    CategoryMonthlySeries,
    CategorySlice,
    DescriptionGroup,
    NetWorthSeries,
)
from src.models.perspective import TransactionView
from src.models.transaction import TransactionKind


def normalize_to_eur(amount: float, currency: str, rates: Dict[str, float]) -> float:
    """Converts an amount from the specified currency to EUR using rates where EUR = 1.0."""
    if not amount:
        return 0.0
    rate = rates.get(currency.strip().upper(), 1.0)
    if rate <= 0:
        rate = 1.0
    return round(amount / rate, 2)


def resolve_date_range(
    range_key: Optional[str] = None,
    custom_start: Optional[str] = None,
    custom_end: Optional[str] = None,
    today_str: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Resolves range presets ('this_month', 'last_month', '6m', 'ytd', or 'YYYY-MM')
    into (start_date_str, end_date_str), an explicit start_date/end_date pair
    verbatim when both are given, and this month for anything unrecognised.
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

    if range_key == "6m":
        start_date = today - timedelta(days=180)
        return start_date.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")

    if range_key == "ytd":
        start_date = date(today.year, 1, 1)
        return start_date.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")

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
) -> BudgetOverview:
    """
    Computes current remaining budget, month spend to date, burn rate pace,
    and projected month-end forecast in EUR.

    Input: transactions for the viewer and an optional 'YYYY-MM-DD' reference date
    (defaults to the configured timezone's today).
    Output: dict of budget KPIs. 'has_budget' is False when no transaction carries a
    budget_left value yet, in which case every figure is 0.0 and status is 'none'.
    """
    today = datetime.strptime(current_date_str or get_current_date(), "%Y-%m-%d").date()
    cur_month_str = today.strftime("%Y-%m")
    _, days_in_month = calendar.monthrange(today.year, today.month)
    day_of_month = today.day
    days_left = max(0, days_in_month - day_of_month)

    # Filter transactions for current month
    cur_month_txs = [
        tx for tx in transactions
        if tx.date.startswith(cur_month_str)
    ]

    # Look for the latest recorded budget_left or budget_allowance
    budget_allowance = 0.0
    budget_left: Optional[float] = None

    # Check for non-zero budget_allowance in current month
    for tx in cur_month_txs:
        allowance = tx.budget.allowance
        if allowance > 0:
            budget_allowance += allowance

    # Find the latest budget_left value from the chronological end (newest first)
    sorted_txs_desc = sorted(
        transactions,
        key=lambda tx: (tx.serial_date, tx.date),
        reverse=True,
    )
    for tx in sorted_txs_desc:
        if tx.budget.left is not None:
            budget_left = tx.budget.left
            break

    # No budget_left anywhere means the sheet has no budget for this month yet.
    # Default it so the arithmetic below cannot raise TypeError on a fresh month.
    has_budget = budget_left is not None
    budget_left = budget_left if has_budget else 0.0

    total_spent_eur = budget_allowance - budget_left

    # Burn pace calculations
    days_passed = max(1, day_of_month)
    daily_burn_pace = round(total_spent_eur / days_passed, 2)
    daily_allowable_pace = round(budget_left / max(1, days_left), 2) if days_left > 0 and budget_left > 0 else 0.0

    projected_month_end_spend = round(total_spent_eur + (daily_burn_pace * days_left), 2)
    projected_surplus_deficit = round(budget_allowance - projected_month_end_spend, 2)

    runway_days = round(budget_left / daily_burn_pace, 1) if daily_burn_pace > 0 and budget_left > 0 else 0.0

    # Status indicator
    if not has_budget:
        status = "none"
        status_label = "No Budget Set"
        status_color = "neutral"
    elif budget_left < 0:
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

    return BudgetOverview(
        has_budget=has_budget,
        budget_allowance=round(budget_allowance, 2),
        total_spent_eur=round(total_spent_eur, 2),
        budget_left=round(budget_left, 2),
        day_of_month=day_of_month,
        days_left=days_left,
        days_in_month=days_in_month,
        daily_burn_pace=daily_burn_pace,
        daily_allowable_pace=daily_allowable_pace,
        projected_month_end_spend=projected_month_end_spend,
        projected_surplus_deficit=projected_surplus_deficit,
        runway_days=runway_days,
        status=status,
        status_label=status_label,
        status_color=status_color,
    )


def compute_category_breakdown(
    transactions: List[dict],
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> CategoryBreakdown:
    """
    Computes total expense per category in EUR within [start_date, end_date].
    Returns sorted categories with amounts and percentages for Chart.js.
    """
    category_totals: Dict[str, float] = {}

    for tx in transactions:
        if tx.kind is not TransactionKind.EXPENSE:
            continue
        d = tx.date
        if start_date and d < start_date:
            continue
        if end_date and d > end_date:
            continue

        cat = (tx.category or "General").strip()
        amt = float(tx.amount_eur or 0.0)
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
        categories.append(CategorySlice(name=name, amount=rounded_amt, pct=pct))

    return CategoryBreakdown(
        labels=labels,
        data=data,
        percentages=percentages,
        total_eur=round(total_expense, 2),
        categories=categories,
    )


def compute_category_monthly_series(
    category: str,
    transactions: List[dict],
    months_limit: int = 12,
) -> CategoryMonthlySeries:
    """
    Computes monthly expense totals in EUR for a single category over the most
    recent N months. Independent of the page's date range filter — always shows
    the rolling window so the user sees the long-term trend.

    Input: category name (case-insensitive), all transactions, months_limit.
    Output: CategoryMonthlySeries with month labels and expense per month.
    """
    cat_clean = category.strip().lower()
    monthly_data: Dict[str, float] = {}

    for tx in transactions:
        if tx.kind is not TransactionKind.EXPENSE:
            continue
        if (tx.category or "").strip().lower() != cat_clean:
            continue

        d = tx.date
        if len(d) < 7:
            continue
        ym = d[:7]
        amt_eur = float(tx.amount_eur or 0.0)
        monthly_data[ym] = monthly_data.get(ym, 0.0) + amt_eur

    # Build a full calendar window of N months, padding gaps with 0.0 so the
    # chart never silently skips a month with no spend.
    today = get_current_date()
    latest_ym = max(monthly_data.keys()) if monthly_data else today[:7]
    try:
        end_dt = datetime.strptime(latest_ym, "%Y-%m")
    except ValueError:
        end_dt = datetime.strptime(today[:7], "%Y-%m")

    months_in_window: List[str] = []
    for i in range(months_limit):
        # Walk backwards from end_dt: i=0 is the latest month, i=months_limit-1 is the oldest
        yr = end_dt.year
        mo = end_dt.month - i
        while mo < 1:
            mo += 12
            yr -= 1
        months_in_window.append(f"{yr:04d}-{mo:02d}")
    months_in_window.reverse()  # oldest first

    labels = []
    expense_series = []
    total = 0.0

    for ym in months_in_window:
        exp = round(monthly_data.get(ym, 0.0), 2)
        total += exp
        try:
            dt = datetime.strptime(ym, "%Y-%m")
            label = dt.strftime("%b %Y")
        except ValueError:
            label = ym
        labels.append(label)
        expense_series.append(exp)

    return CategoryMonthlySeries(
        months=months_in_window,
        labels=labels,
        expense=expense_series,
        total_eur=round(total, 2),
    )


def compute_net_worth_series(
    accounts: List[dict],
    transactions: List[dict],
    rates: Dict[str, float],
) -> NetWorthSeries:
    """
    Calculates historical Net Worth timeline in EUR chronologically.
    Accounts: [Account Name, Currency, Initial, Total In, Total Out, Current Balance, Account Type]
    Assets are Current, Receivable, and Saving accounts; Payable is a liability.
    Net Worth = Assets - Liabilities, which equals the signed sum of all balances.
    """
    if not accounts:
        return NetWorthSeries(
            dates=[],
            net_worth=[],
            assets=[],
            liabilities=[],
            current_net_worth=0.0,
            current_assets=0.0,
            current_liabilities=0.0,
            change_abs=0.0,
            change_pct=0.0,
        )

    # Build account maps
    acc_currencies = {}
    acc_types = {}
    current_balances = {}

    for a in accounts:
        name = a.name.strip().lower()
        curr = a.currency or "EUR"
        acc_type = a.kind.value
        bal = a.balance
        acc_currencies[name] = curr
        acc_types[name] = acc_type
        current_balances[name] = bal

    def calculate_total_net(balances: Dict[str, float]) -> Tuple[float, float, float]:
        """
        Takes a map of account name to signed balance and returns
        (net worth, assets, liabilities) in EUR.
        Payable balances are negated into liabilities; all other account
        types are assets, so net worth remains the sum of all balances.
        """
        assets_eur = 0.0
        liabilities_eur = 0.0
        for acc_name, bal in balances.items():
            curr = acc_currencies.get(acc_name, "EUR")
            rate = rates.get(curr.upper(), 1.0) or 1.0
            bal_eur = bal / rate
            t = acc_types.get(acc_name, "current")
            if t == "payable":
                # Payable is a liability: negative balance means debt,
                # so negate it to keep liabilities positive for debt.
                liabilities_eur += -bal_eur
            else:
                # Current, Receivable, and Saving accounts are assets
                assets_eur += bal_eur
        net_eur = assets_eur - liabilities_eur
        return round(net_eur, 2), round(assets_eur, 2), round(liabilities_eur, 2)

    # Sort transactions chronologically (oldest to newest)
    sorted_txs = sorted(
        transactions,
        key=lambda tx: (tx.serial_date, tx.date)
    )

    # Replay chronologically from initial balances
    running_balances = {a.name.strip().lower(): a.opening for a in accounts}

    daily_points: Dict[str, Tuple[float, float, float]] = {}

    for tx in sorted_txs:
        d = tx.date
        if not d:
            continue

        from_acc = tx.from_account.strip().lower()
        to_acc = tx.to_account.strip().lower()
        amount = float(tx.amount or 0.0)
        target_amount = float(tx.target_amount or amount)

        if tx.kind is TransactionKind.EXPENSE:
            if from_acc in running_balances:
                running_balances[from_acc] -= amount
        elif tx.kind is TransactionKind.INCOME:
            if to_acc in running_balances:
                running_balances[to_acc] += amount
        elif tx.kind is TransactionKind.TRANSFER:
            if from_acc in running_balances:
                running_balances[from_acc] -= amount
            if to_acc in running_balances:
                running_balances[to_acc] += target_amount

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
    change_pct = round((change_abs / abs(start_val) * 100), 1) if not is_zero(start_val) else 0.0

    return NetWorthSeries(
        dates=sorted_dates,
        net_worth=net_worth_list,
        assets=assets_list,
        liabilities=liab_list,
        current_net_worth=latest_net,
        current_assets=latest_assets,
        current_liabilities=latest_liab,
        change_abs=change_abs,
        change_pct=change_pct,
    )


def compute_monthly_cashflow_series(
    transactions: List[dict],
    months_limit: int = 12,
) -> CashflowSeries:
    """
    Computes monthly Income, Expense, and Net Cashflow in EUR
    over the most recent N months.
    """
    monthly_data: Dict[str, Dict[str, float]] = {}

    for tx in transactions:
        d = tx.date
        if len(d) < 7:
            continue
        ym = d[:7]  # 'YYYY-MM'
        amt_eur = float(tx.amount_eur or 0.0)

        if ym not in monthly_data:
            monthly_data[ym] = {"income": 0.0, "expense": 0.0}

        if tx.kind is TransactionKind.INCOME:
            monthly_data[ym]["income"] += amt_eur
        elif tx.kind is TransactionKind.EXPENSE:
            monthly_data[ym]["expense"] += amt_eur

    # Sort chronological months
    sorted_months = sorted(monthly_data.keys())
    if months_limit and len(sorted_months) > months_limit:
        sorted_months = sorted_months[-months_limit:]

    labels = []
    income_series = []
    expense_series = []
    net_series = []

    for ym in sorted_months:
        inc = round(monthly_data[ym]["income"], 2)
        exp = round(monthly_data[ym]["expense"], 2)
        net = round(inc - exp, 2)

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

    return CashflowSeries(
        months=sorted_months,
        labels=labels,
        income=income_series,
        expense=expense_series,
        net=net_series,
    )


# How alike two words must be to count as the same word, and the length beneath which
# only an exact match counts (short merchant initials would otherwise blur together).
# Compared per word rather than across the whole description: 'lidl groceries' and
# 'aldi groceries' score 0.86 as whole strings, which would merge two different shops
# that only share the category word, while their words score 0.50.
_FUZZY_RATIO = 0.75
_MIN_FUZZY_CHARS = 4
# How much of the two descriptions' words must match for them to read as one spend.
_WORD_OVERLAP = 0.75
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def _normalise_description(description: str) -> str:
    """
    Input: a transaction description exactly as the workbook holds it.
    Output: the lowercase, punctuation-free form used to decide whether two
    descriptions are the same spend, with trailing numeric tokens dropped so card
    digits and order ids ('AMAZON 1234-567') do not split a group. Falls back to the
    stripped description when it was nothing but digits.
    """
    tokens = _NON_ALNUM.sub(" ", description.lower()).split()
    while tokens and tokens[-1].isdigit():
        tokens.pop()
    return " ".join(tokens) or description.strip().lower()


def _singular(token: str) -> str:
    """
    Input: one lowercase word from a normalised description.
    Output: the word with an English plural ending dropped ('groceries' -> 'grocery',
    'drinks' -> 'drink'), so a shopping list that switches between singular and plural
    still reads as one spend. Both sides pass through this, so even a wrong guess
    ('gas' -> 'ga') only ever has to be consistent to be useful.
    """
    if token.endswith("ies") and len(token) > 4:
        return token[:-3] + "y"
    if token.endswith("es") and len(token) > 4:
        return token[:-2]
    if token.endswith("s") and len(token) > 3:
        return token[:-1]
    return token


def _same_word(word_a: str, word_b: str) -> bool:
    """
    Input: two words already singularised.
    Output: True when they are the same word, by exact match or by a SequenceMatcher
    ratio at or above _FUZZY_RATIO. Words under four characters must match exactly,
    so two-letter merchant initials never blur together.
    """
    if word_a == word_b:
        return True
    if min(len(word_a), len(word_b)) < _MIN_FUZZY_CHARS:
        return False
    return SequenceMatcher(None, word_a, word_b).ratio() >= _FUZZY_RATIO


def _same_spend(normalised_a: str, normalised_b: str) -> bool:
    """
    Input: two descriptions already passed through _normalise_description.
    Output: True when they may share a group, which is when most of their words match:
    'lidl groceries' over 'lidl grocery' (plural typo) scores 1.0, while 'lidl
    groceries' over 'aldi groceries' scores 0.67 because 'aldi' matches nothing. Word
    order stops mattering, and one generic word shared by two different shops cannot
    pull them together on its own.
    """
    words_a = [_singular(word) for word in normalised_a.split()]
    words_b = [_singular(word) for word in normalised_b.split()]
    unmatched = list(words_b)
    matched = 0
    for word in words_a:
        for index, other in enumerate(unmatched):
            if _same_word(word, other):
                matched += 1
                unmatched.pop(index)
                break
    # Dice: matched words over the mean length, so a short description cannot be
    # absorbed by a longer one that merely contains it.
    return (2 * matched) / (len(words_a) + len(words_b)) >= _WORD_OVERLAP


def _build_group(key: str, rows: List[TransactionView], label: Optional[str] = None) -> DescriptionGroup:
    """
    Input: the bucket key, the transactions belonging to it, and the label to draw when
    the reader named one (an alias table's Group).
    Output: one DescriptionGroup, its transactions largest first and its figures summed.
    Without a given label the row draws the spelling the ledger mostly uses; ties go to
    the spelling carrying more money, then alphabetically, so the label is stable run to
    run.
    """
    rows = list(rows)
    # Largest first; equal amounts fall back to the newer transaction (the second sort
    # is stable, so the date order survives the amount pass).
    rows.sort(key=lambda tx: tx.date, reverse=True)
    rows.sort(key=lambda tx: -float(tx.amount_eur or 0.0))

    if not label:
        counts: Dict[str, int] = {}
        totals: Dict[str, float] = {}
        for tx in rows:
            spelling = tx.description.strip()
            counts[spelling] = counts.get(spelling, 0) + 1
            totals[spelling] = totals.get(spelling, 0.0) + float(tx.amount_eur or 0.0)
        label = sorted(counts, key=lambda s: (-counts[s], -round(totals[s], 2), s))[0]

    return DescriptionGroup(
        label=label,
        key=key,
        count=len(rows),
        total_eur=round(sum(float(tx.amount_eur or 0.0) for tx in rows), 2),
        last_date=max(tx.date for tx in rows),
        transactions=rows,
    )


def _aliased_groups(
    transactions: List[TransactionView],
    aliases: List[Tuple[str, str]],
) -> Tuple[List[DescriptionGroup], List[TransactionView]]:
    """
    Input: the transactions for one category and the reader's (Description, Group) pairs.
    Output: the groups the alias table names, plus the transactions no alias covers. A
    transaction joins a group when its own description is listed, or when it is already
    spelled like a group's name — so 'Amazon' joins the 'Amazon' group instead of
    drawing a second row with the same label. Aliased rows never fuzzy-merge afterwards:
    what the reader wrote in the table is what the drill-down shows.
    """
    alias_map: Dict[str, str] = {}
    for description, group in aliases:
        cleaned = group.strip()
        if cleaned:
            alias_map.setdefault(_normalise_description(description), cleaned)

    # A group's own name, so a matching description lands in it rather than beside it.
    group_names: Dict[str, str] = {}
    for label in alias_map.values():
        group_names.setdefault(_normalise_description(label), label)

    buckets: Dict[str, List[TransactionView]] = {}
    rest: List[TransactionView] = []
    for tx in transactions:
        normalised = _normalise_description(tx.description)
        group = alias_map.get(normalised) or group_names.get(normalised)
        if group is None:
            rest.append(tx)
            continue
        buckets.setdefault(_normalise_description(group), []).append(tx)

    groups = [
        _build_group(f"alias:{key}", buckets[key], group_names[key])
        for key in sorted(buckets)
    ]
    return groups, rest


def group_by_description(
    transactions: List[TransactionView],
    aliases: Optional[List[Tuple[str, str]]] = None,
) -> List[DescriptionGroup]:
    """
    Input: expense transaction views for one category and one date range, already
    scoped to the viewer, and the reader's (Description, Group) pairs from the workbook's
    DescriptionAliases table.
    Output: DescriptionGroup rows sorted by total_eur descending (ties alphabetical),
    each holding its own transactions by amount_eur descending. Descriptions the table
    names merge under the group name; the rest merge by description similarity. A
    description matching nothing is a group of one. Grouping only moves rows between
    buckets, so the group totals always add up to the input's summed amount_eur.
    """
    aliased: List[DescriptionGroup] = []
    remaining = transactions
    if aliases:
        aliased, remaining = _aliased_groups(transactions, aliases)

    buckets: Dict[str, List[TransactionView]] = {}
    for tx in remaining:
        buckets.setdefault(_normalise_description(tx.description), []).append(tx)

    # Walk the keys in sorted order so the merge does not depend on workbook order.
    merged: List[Tuple[str, List[str]]] = []
    for key in sorted(buckets):
        for representative, keys in merged:
            if _same_spend(representative, key):
                keys.append(key)
                break
        else:
            merged.append((key, [key]))

    groups = aliased + [
        _build_group(representative, [tx for key in keys for tx in buckets[key]])
        for representative, keys in merged
    ]

    groups.sort(key=lambda group: (-group.total_eur, group.label))
    return groups

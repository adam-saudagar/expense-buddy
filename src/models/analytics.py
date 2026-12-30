from dataclasses import dataclass
from typing import List

from src.models.perspective import TransactionView


@dataclass(frozen=True)
class BudgetOverview:
    """
    The budget card's figures for one month.
    Input: built by compute_budget_overview.
    Output: immutable value object; templates read the attributes directly.
    """

    has_budget: bool
    budget_allowance: float
    budget_left: float
    total_spent_eur: float
    day_of_month: int
    days_left: int
    days_in_month: int
    daily_burn_pace: float
    daily_allowable_pace: float
    projected_month_end_spend: float
    projected_surplus_deficit: float
    runway_days: float
    status: str
    status_label: str
    status_color: str


@dataclass(frozen=True)
class CategorySlice:
    """
    One category's share of spend.
    Input: built by compute_category_breakdown.
    Output: name, EUR amount and percentage of the total.
    """

    name: str
    amount: float
    pct: float


@dataclass(frozen=True)
class CategoryBreakdown:
    """
    Spend per category for a date range, shaped for Chart.js.
    Input: built by compute_category_breakdown.
    Output: parallel label/data/percentage lists plus the slice objects they came from.
    """

    labels: List[str]
    data: List[float]
    percentages: List[float]
    total_eur: float
    categories: List[CategorySlice]


@dataclass(frozen=True)
class NetWorthSeries:
    """
    Net worth over time in EUR.
    Input: built by compute_net_worth_series.
    Output: parallel date/series lists plus the current point and the change across it.
    """

    dates: List[str]
    net_worth: List[float]
    assets: List[float]
    liabilities: List[float]
    current_net_worth: float
    current_assets: float
    current_liabilities: float
    change_abs: float
    change_pct: float


@dataclass(frozen=True)
class CashflowSeries:
    """
    Income, expense and net per month in EUR.
    Input: built by compute_monthly_cashflow_series.
    Output: parallel month/label/series lists for the most recent N months.
    """

    months: List[str]
    labels: List[str]
    income: List[float]
    expense: List[float]
    net: List[float]


@dataclass(frozen=True)
class CurrencyTotal:
    """
    One currency's row in the KPI strip.
    Input: built by compute_currency_totals.
    Output: the sums for that currency plus the colour and label it displays with.
    """

    currency: str
    balance: float
    viewer_net: float
    total_in: float
    total_out: float
    count: int
    color: str
    label: str


@dataclass(frozen=True)
class CurrencyTotals:
    """
    Per-currency totals in order of first appearance.
    Input: built by compute_currency_totals.
    Output: the rows the accounts grid iterates; order is insertion order, not sorted.
    """

    items: List[CurrencyTotal]


@dataclass(frozen=True)
class CategoryMonthlySeries:
    """
    Monthly expense totals for one category over a rolling window.
    Input: built by compute_category_monthly_series.
    Output: parallel month/label/expense lists plus the summed total.
    """

    months: List[str]
    labels: List[str]
    expense: List[float]
    total_eur: float


@dataclass(frozen=True)
class DescriptionGroup:
    """
    One row of the grouped category drill-down: several transactions read as one spend.
    Input: built by group_by_description from an already viewer-scoped list of expense
    views.
    Output: the label to draw, how many transactions it covers, their summed EUR, the
    most recent date among them, and those transactions newest-and-largest first for the
    second-level drill-down. A description that matched nothing is a group of one.
    """

    label: str
    key: str
    count: int
    total_eur: float
    last_date: str
    transactions: List[TransactionView]

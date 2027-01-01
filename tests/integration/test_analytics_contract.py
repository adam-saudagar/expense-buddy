from src.models.analytics import BudgetOverview
from src.web.analytics_service import compute_budget_overview

# Expected figures are computed by hand from tests/fixtures/analytics/, not recorded
# from output. The fixture holds five rows, one of them in October, and two Budget
# allowances (October 5000, November 500) seeded into the budgets table. The clean
# model resets budgets monthly, so November's spend is just November's expenses:
#
#   2026-10-20  Expense   999.0  (previous month, outside November budget)
#   2026-11-02  Expense   100.0  allowance 500.0  the month's budget
#   2026-11-05  Expense    50.0
#   2026-11-10  Income    200.0  does not count toward budget spend
#   2026-11-14  Expense    25.5  newest row
#
# With current_date_str="2026-11-15", November has 30 days:
#
#   budget_allowance          = 500.0
#   total_spent_eur           = 100.0 + 50.0 + 25.5 = 175.5
#   budget_left               = 500.0 - 175.5 = 324.5
#   day_of_month              = 15
#   days_left                 = 30 - 15 = 15
#   days_in_month             = 30
#   daily_burn_pace           = 175.5 / 15 = 11.7
#   daily_allowable_pace      = 324.5 / 15 = 21.63
#   projected_month_end_spend = 175.5 + 11.7 * 15 = 351.0
#   projected_surplus_deficit = 500.0 - 351.0 = 149.0
#   runway_days               = 324.5 / 11.7 = 27.7
#   status                    = safe / "On Track" / emerald   (11.7 < 21.63, budget_left >= 0)


def test_budget_mid_month_with_a_budget(analytics_repo):
    """Reads the fixture through the repository and checks every budget KPI."""
    account_names = [a.name for a in analytics_repo.get_viewer_accounts("alice")]
    transactions = analytics_repo.get_viewer_transactions(account_names, is_admin=True)
    # The five fixture rows plus one opening transfer row for the account's 1000.0.
    assert len(transactions) == 6
    allowance = analytics_repo.get_budget("2026-11")
    assert allowance == 500.0
    month_spend = analytics_repo.get_month_expense_eur("2026-11")
    assert month_spend == 175.5

    assert compute_budget_overview(
        month_spend,
        budget_allowance=allowance,
        current_date_str="2026-11-15",
    ) == BudgetOverview(
        has_budget=True,
        budget_allowance=500.0,
        budget_left=324.5,
        total_spent_eur=175.5,
        day_of_month=15,
        days_left=15,
        days_in_month=30,
        daily_burn_pace=11.7,
        daily_allowable_pace=21.63,
        projected_month_end_spend=351.0,
        projected_surplus_deficit=149.0,
        runway_days=27.7,
        status="safe",
        status_label="On Track",
        status_color="emerald",
    )

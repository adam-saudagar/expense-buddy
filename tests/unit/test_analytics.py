import unittest
from src.web.analytics_service import (
    classify_category,
    compute_50_30_20_split,
    compute_budget_overview,
    compute_category_breakdown,
    compute_mom_anomalies,
    compute_monthly_cashflow_series,
    compute_net_worth_series,
    normalize_to_eur,
    resolve_date_range,
)


class TestAnalyticsService(unittest.TestCase):
    def test_normalize_to_eur(self):
        rates = {"EUR": 1.0, "INR": 100.0, "CAD": 1.5}
        self.assertEqual(normalize_to_eur(100.0, "EUR", rates), 100.0)
        self.assertEqual(normalize_to_eur(5000.0, "INR", rates), 50.0)
        self.assertEqual(normalize_to_eur(150.0, "CAD", rates), 100.0)
        # Fallback for unknown currency
        self.assertEqual(normalize_to_eur(50.0, "XYZ", rates), 50.0)

    def test_classify_category(self):
        self.assertEqual(classify_category("Rent"), "needs")
        self.assertEqual(classify_category("Groceries"), "needs")
        self.assertEqual(classify_category("Electricity Bill"), "needs")
        self.assertEqual(classify_category("Dining Out"), "wants")
        self.assertEqual(classify_category("Netflix Subscription"), "wants")
        self.assertEqual(classify_category("Unspecified"), "wants")

    def test_resolve_date_range(self):
        # Specific month
        start, end = resolve_date_range(range_key="2026-10")
        self.assertEqual(start, "2026-10-01")
        self.assertEqual(end, "2026-10-31")

        # Custom dates
        start, end = resolve_date_range(custom_start="2026-05-01", custom_end="2026-05-15")
        self.assertEqual(start, "2026-05-01")
        self.assertEqual(end, "2026-05-15")

        # This month with fixed date
        start, end = resolve_date_range(range_key="this_month", today_str="2026-11-15")
        self.assertEqual(start, "2026-11-01")
        self.assertEqual(end, "2026-11-30")

    def test_compute_category_breakdown(self):
        txs = [
            {"type": "Expense", "category": "Rent", "amount_eur": 800.0, "date": "2026-11-01"},
            {"type": "Expense", "category": "Groceries", "amount_eur": 200.0, "date": "2026-11-02"},
            {"type": "Income", "category": "Salary", "amount_eur": 2500.0, "date": "2026-11-01"},
            {"type": "Expense", "category": "Groceries", "amount_eur": 100.0, "date": "2026-11-03"},
        ]
        breakdown = compute_category_breakdown(txs, start_date="2026-11-01", end_date="2026-11-30")
        self.assertEqual(breakdown["total_eur"], 1100.0)
        self.assertEqual(breakdown["labels"], ["Rent", "Groceries"])
        self.assertEqual(breakdown["data"], [800.0, 300.0])
        self.assertAlmostEqual(breakdown["percentages"][0], 72.7, places=1)
        self.assertAlmostEqual(breakdown["percentages"][1], 27.3, places=1)

    def test_compute_budget_overview(self):
        txs = [
            {"type": "Expense", "amount_eur": 100.0, "date": "2026-11-02", "budget_left": 900.0, "budget_allowance": 1000.0},
            {"type": "Expense", "amount_eur": 200.0, "date": "2026-11-05", "budget_left": 700.0, "budget_allowance": 0.0},
        ]
        overview = compute_budget_overview(txs, current_date_str="2026-11-10")
        self.assertEqual(overview["total_spent_eur"], 300.0)
        self.assertEqual(overview["budget_left"], 700.0)
        self.assertEqual(overview["budget_allowance"], 1000.0)
        self.assertEqual(overview["day_of_month"], 10)
        self.assertEqual(overview["days_left"], 20)
        self.assertEqual(overview["daily_burn_pace"], 30.0)  # 300 / 10
        self.assertEqual(overview["daily_allowable_pace"], 35.0)  # 700 / 20
        self.assertEqual(overview["status"], "safe")

        # Also test descending order (newest first, as returned by get_viewer_transactions)
        txs_desc = list(reversed(txs))
        overview_desc = compute_budget_overview(txs_desc, current_date_str="2026-11-10")
        self.assertEqual(overview_desc["budget_left"], 700.0)

    def test_compute_net_worth_series(self):
        accounts = [
            {"name": "Bank Alpha", "currency": "EUR", "initial": 1000.0, "current_balance": 1500.0, "account_type": "current"},
            {"name": "Savings Account", "currency": "EUR", "initial": 2000.0, "current_balance": 2200.0, "account_type": "saving"},
            {"name": "Credit Card", "currency": "EUR", "initial": 500.0, "current_balance": 300.0, "account_type": "payable"},
        ]
        rates = {"EUR": 1.0}
        txs = [
            {"date": "2026-11-01", "type": "Income", "from_account": "-", "to_account": "Bank Alpha", "amount": 600.0, "target_amount": 600.0},
            {"date": "2026-11-02", "type": "Expense", "from_account": "Bank Alpha", "to_account": "-", "amount": 100.0, "target_amount": 100.0},
            # Transfer 100 EUR from Bank Alpha to Savings Account
            {"date": "2026-11-03", "type": "Transfer", "from_account": "Bank Alpha", "to_account": "Savings Account", "amount": 100.0, "target_amount": 100.0},
        ]
        res = compute_net_worth_series(accounts, txs, rates)
        # With payable balances added into gross assets:
        # After 2026-11-03 transfer: Bank Alpha = 1400, Savings = 2100, Credit Card = 500
        # Gross Assets = 1400 + 2100 + 500 = 4000, Liabilities = 500 -> Net = 4000 - 500 = 3500.0
        self.assertIn("2026-11-01", res["dates"])
        self.assertIn("2026-11-02", res["dates"])
        self.assertIn("2026-11-03", res["dates"])
        self.assertEqual(res["net_worth"][res["dates"].index("2026-11-03")], 3500.0)
        # Current balances: Bank Alpha = 1500, Savings = 2200, Credit Card = 300
        # Gross Assets = 1500 + 2200 + 300 = 4000, Liabilities = 300 -> Net = 4000 - 300 = 3700.0
        self.assertEqual(res["current_net_worth"], 3700.0)

    def test_compute_monthly_cashflow_series(self):
        txs = [
            {"date": "2026-10-05", "type": "Income", "amount_eur": 3000.0},
            {"date": "2026-10-10", "type": "Expense", "amount_eur": 1500.0},
            {"date": "2026-11-01", "type": "Income", "amount_eur": 3000.0},
            {"date": "2026-11-05", "type": "Expense", "amount_eur": 1000.0},
        ]
        cf = compute_monthly_cashflow_series(txs)
        self.assertEqual(cf["months"], ["2026-10", "2026-11"])
        self.assertEqual(cf["income"], [3000.0, 3000.0])
        self.assertEqual(cf["expense"], [1500.0, 1000.0])
        self.assertEqual(cf["net"], [1500.0, 2000.0])
        self.assertEqual(cf["savings_rate"], [50.0, 66.7])

    def test_compute_50_30_20_split(self):
        txs = [
            {"date": "2026-11-01", "type": "Income", "amount_eur": 2000.0},
            {"date": "2026-11-02", "type": "Expense", "category": "Rent", "amount_eur": 800.0},
            {"date": "2026-11-03", "type": "Expense", "category": "Dining Out", "amount_eur": 200.0},
        ]
        split = compute_50_30_20_split(txs)
        self.assertEqual(split["needs_eur"], 800.0)
        self.assertEqual(split["wants_eur"], 200.0)
        self.assertEqual(split["savings_eur"], 1000.0)
        self.assertEqual(split["needs_pct"], 40.0)
        self.assertEqual(split["wants_pct"], 10.0)
        self.assertEqual(split["savings_pct"], 50.0)


if __name__ == "__main__":
    unittest.main()

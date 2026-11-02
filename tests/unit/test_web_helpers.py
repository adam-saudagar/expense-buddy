import unittest
from src.web.helpers import compute_currency_totals, filter_and_paginate_transactions


class TestWebHelpers(unittest.TestCase):
    def test_compute_currency_totals_empty(self):
        totals = compute_currency_totals([])
        self.assertEqual(totals, {})

    def test_compute_currency_totals_admin_vs_viewer(self):
        accounts = [
            {"currency": "EUR", "current_balance": 100.0, "account_type": "current", "total_in": 200.0, "total_out": 100.0},
            {"currency": "EUR", "current_balance": 50.0, "account_type": "recievable", "total_in": 50.0, "total_out": 0.0},
        ]
        # Viewer perspective: receivable balance is debt owed, so net is 100 - 50 = 50
        viewer_totals = compute_currency_totals(accounts, is_admin=False)
        self.assertEqual(viewer_totals["EUR"]["viewer_net"], 50.0)
        self.assertEqual(viewer_totals["EUR"]["label"], "Net Asset / Credit")

        # Admin perspective: receivable is asset, so net is 100 + 50 = 150
        admin_totals = compute_currency_totals(accounts, is_admin=True)
        self.assertEqual(admin_totals["EUR"]["viewer_net"], 150.0)
        self.assertEqual(admin_totals["EUR"]["label"], "Net Surplus")

    def test_filter_and_paginate_transactions(self):
        txs = [
            {"description": "Coffee", "category": "Food", "date": "2026-11-01", "viewer_account": "Checking Account", "display_account": "Checking Account", "direction": "outgoing"},
            {"description": "Salary", "category": "Income", "date": "2026-11-01", "viewer_account": "Savings Account", "display_account": "Savings Account", "direction": "incoming"},
            {"description": "Lunch", "category": "Food", "date": "2026-11-02", "viewer_account": "Checking Account", "display_account": "Checking Account", "direction": "outgoing"},
        ]

        # Filter by query
        paginated, total, pages, curr = filter_and_paginate_transactions(txs, q="Coffee")
        self.assertEqual(total, 1)
        self.assertEqual(paginated[0]["description"], "Coffee")

        # Filter by account
        paginated, total, pages, curr = filter_and_paginate_transactions(txs, account="Checking Account")
        self.assertEqual(total, 2)

        # Filter by direction
        paginated, total, pages, curr = filter_and_paginate_transactions(txs, direction="incoming")
        self.assertEqual(total, 1)
        self.assertEqual(paginated[0]["description"], "Salary")

        # Pagination
        paginated, total, pages, curr = filter_and_paginate_transactions(txs, per_page=2, page=2)
        self.assertEqual(total, 3)
        self.assertEqual(pages, 2)
        self.assertEqual(curr, 2)
        self.assertEqual(len(paginated), 1)


if __name__ == "__main__":
    unittest.main()

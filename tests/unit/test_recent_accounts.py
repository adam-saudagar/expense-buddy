import unittest
from unittest.mock import MagicMock
import discord

from src.services.excel_service import ExcelService
from src.bot.ui.expense_view import ExpenseView
from src.bot.ui.income_view import IncomeView
from src.bot.ui.transfer_view import TransferView


class TestRecentAccounts(unittest.TestCase):
    def setUp(self):
        self.service = ExcelService(client_id="mock", tenant_id="mock", file_path="mock.xlsx")
        # Mock get_accounts with generic test accounts
        self.mock_accounts = ["Bank Alpha", "Bank Beta", "Cash Wallet", "Credit Card", "Savings Account", "Personal Loan"]
        self.service.get_accounts = MagicMock(return_value=self.mock_accounts)

    def test_get_recent_accounts_expense(self):
        # Sample transaction rows: [Date, Desc, Type, Cat, From, To, Amount, TargetAmount]
        self.service.get_table_rows = MagicMock(return_value=[
            [46300, "Old", "Expense", "Food", "Bank Beta", "-", 50, 50],
            [46310, "Transfer", "Transfer", "Transfer", "Bank Alpha", "Cash Wallet", 100, 100],
            [46320, "Income", "Income", "Salary", "-", "Credit Card", 3000, 3000],
            [46325, "Lunch", "Expense", "Food", "Savings Account", "-", 25, 25],
            [46326, "Dinner", "Expense", "Food", "bank alpha", "-", 40, 40],
        ])

        recents = self.service.get_recent_accounts(limit=10, transaction_type="Expense")
        # Should scan reversed and match Expense type only:
        # 1. bank alpha -> "Bank Alpha"
        # 2. Savings Account -> "Savings Account"
        # 3. Bank Beta -> "Bank Beta"
        self.assertEqual(recents, ["Bank Alpha", "Savings Account", "Bank Beta"])

    def test_get_recent_accounts_income(self):
        self.service.get_table_rows = MagicMock(return_value=[
            [46300, "Old income", "Income", "Bonus", "-", "Cash Wallet", 100, 100],
            [46320, "Salary", "Income", "Salary", "-", "Credit Card", 3000, 3000],
            [46325, "Expense", "Expense", "Food", "Savings Account", "-", 25, 25],
        ])

        recents = self.service.get_recent_accounts(limit=10, transaction_type="Income")
        # Reverse order: Credit Card, Cash Wallet
        self.assertEqual(recents, ["Credit Card", "Cash Wallet"])

    def test_get_recent_accounts_transfer(self):
        self.service.get_table_rows = MagicMock(return_value=[
            [46310, "Transfer 1", "Transfer", "Transfer", "Bank Beta", "Cash Wallet", 100, 100],
            [46320, "Transfer 2", "Transfer", "Transfer", "Bank Alpha", "Credit Card", 50, 50],
        ])

        recents = self.service.get_recent_accounts(limit=10, transaction_type="Transfer")
        # Reverse order: Bank Alpha, Credit Card, Bank Beta, Cash Wallet
        self.assertEqual(recents, ["Bank Alpha", "Credit Card", "Bank Beta", "Cash Wallet"])

    def test_get_recent_accounts_limit(self):
        self.service.get_table_rows = MagicMock(return_value=[
            [46300, "1", "Expense", "Cat", "Bank Beta", "-", 1, 1],
            [46301, "2", "Expense", "Cat", "Cash Wallet", "-", 1, 1],
            [46302, "3", "Expense", "Cat", "Credit Card", "-", 1, 1],
            [46303, "4", "Expense", "Cat", "Savings Account", "-", 1, 1],
            [46304, "5", "Expense", "Cat", "Bank Alpha", "-", 1, 1],
        ])

        recents = self.service.get_recent_accounts(limit=2, transaction_type="Expense")
        self.assertEqual(recents, ["Bank Alpha", "Savings Account"])

    def test_get_recent_accounts_ignores_deleted_accounts(self):
        self.service.get_table_rows = MagicMock(return_value=[
            [46300, "Deleted Acc", "Expense", "Cat", "Closed Bank", "-", 1, 1],
            [46301, "Valid", "Expense", "Cat", "Bank Alpha", "-", 1, 1],
        ])
        recents = self.service.get_recent_accounts(limit=10, transaction_type="Expense")
        self.assertEqual(recents, ["Bank Alpha"])

    def test_expense_view_dropdowns(self):
        mock_user = MagicMock(spec=discord.User)
        mock_user.id = 12345

        accounts = ["Bank Alpha", "Bank Beta", "Cash Wallet", "Credit Card", "Savings Account"]
        recents = ["Bank Alpha", "Credit Card"]

        view = ExpenseView(
            author=mock_user,
            description="Coffee",
            amount=5.0,
            categories=["Food"],
            accounts=accounts,
            recent_accounts=recents,
        )

        # Verify timeout is None (views stay active indefinitely)
        self.assertIsNone(view.timeout)

        # There should be acc_select_1 (recents) and acc_select_2 (other accounts)
        self.assertIsNone(view.account_select)
        self.assertIsNotNone(view.acc_select_1)
        self.assertIsNotNone(view.acc_select_2)

        # Options in first dropdown
        acc1_options = [opt.value for opt in view.acc_select_1.options]
        self.assertEqual(acc1_options, ["Bank Alpha", "Credit Card"])

        # Options in second dropdown
        acc2_options = [opt.value for opt in view.acc_select_2.options]
        self.assertEqual(acc2_options, ["Bank Beta", "Cash Wallet", "Savings Account"])

    def test_income_view_dropdowns(self):
        mock_user = MagicMock(spec=discord.User)
        mock_user.id = 12345

        accounts = ["Bank Alpha", "Bank Beta", "Cash Wallet"]
        recents = ["Cash Wallet"]

        view = IncomeView(
            author=mock_user,
            description="Freelance",
            amount=500.0,
            categories=["Salary"],
            accounts=accounts,
            recent_accounts=recents,
        )

        self.assertIsNone(view.timeout)
        self.assertIsNone(view.account_select)
        self.assertIsNotNone(view.acc_select_1)
        self.assertIsNotNone(view.acc_select_2)

        acc1_options = [opt.value for opt in view.acc_select_1.options]
        self.assertEqual(acc1_options, ["Cash Wallet"])

        acc2_options = [opt.value for opt in view.acc_select_2.options]
        self.assertEqual(acc2_options, ["Bank Alpha", "Bank Beta"])

    def test_transfer_view_dropdowns(self):
        mock_user = MagicMock(spec=discord.User)
        mock_user.id = 12345

        accounts = ["Bank Alpha", "Bank Beta", "Cash Wallet", "Credit Card"]
        recents = ["Bank Alpha", "Cash Wallet"]

        view = TransferView(
            author=mock_user,
            description="Transfer",
            amount=100.0,
            categories=["Transfer"],
            accounts=accounts,
            recent_accounts=recents,
        )

        self.assertIsNone(view.timeout)

        # Initial rebuild_items has category and two From-account dropdowns
        select_items = [item for item in view.children if isinstance(item, discord.ui.Select)]
        self.assertEqual(len(select_items), 3)

        from_recent_select = select_items[1]
        from_other_select = select_items[2]
        self.assertEqual([opt.value for opt in from_recent_select.options], ["Bank Alpha", "Cash Wallet"])
        self.assertEqual([opt.value for opt in from_other_select.options], ["Bank Beta", "Credit Card"])


if __name__ == "__main__":
    unittest.main()

import logging
from typing import Optional
import discord
from discord import app_commands
from discord.ext import commands

from src.core.utils import eval_amount_expression, parse_date_input
from src.services.repository import ExpenseRepository
from src.bot.ui.expense_view import ExpenseView
from src.bot.ui.income_view import IncomeView
from src.bot.ui.transfer_view import TransferView
from src.models.transaction import TransactionKind

logger = logging.getLogger("expense-buddy.transactions")


class TransactionsCog(commands.Cog, name="Transactions"):
    def __init__(self, bot: commands.Bot, repository: ExpenseRepository):
        self.bot = bot
        self.repository = repository

    async def handle_save_expense(
        self,
        date: str,
        description: str,
        category: str,
        account: str,
        amount: float,
    ):
        """
        Input: confirmed expense fields from ExpenseView.
        Output: none; inserts the expense row into SQLite.
        """
        logger.info(
            "Saving expense: Date=%s, Desc=%s, Cat=%s, Acc=%s, Amount=%s",
            date, description, category, account, amount,
        )
        self.repository.add_transaction(
            kind=TransactionKind.EXPENSE,
            date_str=date,
            description=description,
            category=category,
            from_account=account,
            to_account=None,
            amount=amount,
        )
        logger.info("Successfully recorded expense row for %s", date)

    async def handle_save_income(
        self,
        date: str,
        description: str,
        category: str,
        account: str,
        amount: float,
    ):
        """
        Input: confirmed income fields from IncomeView.
        Output: none; inserts the income row into SQLite.
        """
        logger.info(
            "Saving income: Date=%s, Desc=%s, Cat=%s, Acc=%s, Amount=%s",
            date, description, category, account, amount,
        )
        self.repository.add_transaction(
            kind=TransactionKind.INCOME,
            date_str=date,
            description=description,
            category=category,
            from_account=None,
            to_account=account,
            amount=amount,
        )
        logger.info("Successfully recorded income row for %s", date)

    async def handle_save_transfer(
        self,
        date: str,
        description: str,
        category: str,
        from_account: str,
        to_account: str,
        amount: float,
        target_amount: Optional[float] = None,
    ):
        """
        Input: confirmed transfer fields from TransferView (target amount defaults to
        the transferred amount).
        Output: none; inserts the transfer row into SQLite.
        """
        effective_target = target_amount if target_amount is not None else amount
        logger.info(
            "Saving transfer: Date=%s, Desc=%s, Cat=%s, From=%s, To=%s, Amount=%s, TargetAmount=%s",
            date, description, category, from_account, to_account, amount, effective_target,
        )
        self.repository.add_transaction(
            kind=TransactionKind.TRANSFER,
            date_str=date,
            description=description,
            category=category,
            from_account=from_account,
            to_account=to_account,
            amount=amount,
            target_amount=effective_target,
        )
        logger.info("Successfully recorded transfer row for %s", date)

    @app_commands.command(name="expense", description="Log an expense (supports custom date)")
    @app_commands.describe(
        amount="Amount spent — a number or expression like 10+20 (e.g. 12.50)",
        description="What did you spend on? (e.g. Coffee, Lunch)",
        date="Optional date: YYYY-MM-DD, 'yesterday', or a day like 29 (last 29th). Defaults to today.",
    )
    async def slash_expense(
        self,
        interaction: discord.Interaction,
        amount: str,
        description: str,
        date: Optional[str] = None,
    ):
        """Input: slash command amount/description/date. Output: opens the confirmation view."""
        try:
            amount_val = eval_amount_expression(amount)
        except ValueError as exc:
            await interaction.response.send_message(
                f"⚠️ Invalid amount: `{amount}`. Enter a number or an expression like `10+20`. {exc}",
                ephemeral=True,
            )
            return

        if amount_val <= 0:
            await interaction.response.send_message("⚠️ Amount must be greater than 0.", ephemeral=True)
            return

        date_str = None
        if date:
            date_str = parse_date_input(date)
            if not date_str:
                await interaction.response.send_message(
                    f"⚠️ Invalid date format: `{date}`. Please use `YYYY-MM-DD`, `yesterday`, or a day like `29` (last 29th).",
                    ephemeral=True,
                )
                return

        await interaction.response.defer(ephemeral=False)

        try:
            accounts = self.repository.get_accounts()
            categories = self.repository.get_categories(TransactionKind.EXPENSE)
            account_currencies = self.repository.get_account_currencies()
            recent_accounts = self.repository.get_recent_accounts(
                limit=10,
                transaction_type="Expense",
            )
            suggested_category = self.repository.get_suggested_category(
                description,
                TransactionKind.EXPENSE,
            )
        except Exception as e:
            logger.error("Failed to load data for expense command: %s", e)
            await interaction.edit_original_response(
                content=f"⚠️ Failed to load categories or accounts: {e}. Please check bot logs."
            )
            return

        if not categories or not accounts:
            await interaction.edit_original_response(
                content="⚠️ Could not load categories or accounts. Please check bot logs.",
            )
            return

        view = ExpenseView(
            author=interaction.user,
            description=description,
            amount=amount_val,
            categories=categories,
            accounts=accounts,
            account_currencies=account_currencies,
            date_str=date_str,
            on_confirm_callback=self.handle_save_expense,
            recent_accounts=recent_accounts,
            suggested_category=suggested_category if suggested_category in categories else None,
        )

        embed = view.build_embed(status="pending")
        view.message = await interaction.edit_original_response(embed=embed, view=view)

    @app_commands.command(name="income", description="Log an income (supports custom date)")
    @app_commands.describe(
        amount="Amount earned/received — a number or expression like 10+20 (e.g. 3500.00)",
        description="What was the income from? (e.g. Salary, Freelance)",
        date="Optional date: YYYY-MM-DD, 'yesterday', or a day like 29 (last 29th). Defaults to today.",
    )
    async def slash_income(
        self,
        interaction: discord.Interaction,
        amount: str,
        description: str,
        date: Optional[str] = None,
    ):
        """Input: slash command amount/description/date. Output: opens the confirmation view."""
        try:
            amount_val = eval_amount_expression(amount)
        except ValueError as exc:
            await interaction.response.send_message(
                f"⚠️ Invalid amount: `{amount}`. Enter a number or an expression like `10+20`. {exc}",
                ephemeral=True,
            )
            return

        if amount_val <= 0:
            await interaction.response.send_message("⚠️ Amount must be greater than 0.", ephemeral=True)
            return

        date_str = None
        if date:
            date_str = parse_date_input(date)
            if not date_str:
                await interaction.response.send_message(
                    f"⚠️ Invalid date format: `{date}`. Please use `YYYY-MM-DD`, `yesterday`, or a day like `29` (last 29th).",
                    ephemeral=True,
                )
                return

        await interaction.response.defer(ephemeral=False)

        try:
            categories = self.repository.get_categories(TransactionKind.INCOME)
            accounts = self.repository.get_accounts()
            account_currencies = self.repository.get_account_currencies()
            recent_accounts = self.repository.get_recent_accounts(
                limit=10,
                transaction_type="Income",
            )
            suggested_category = self.repository.get_suggested_category(
                description,
                TransactionKind.INCOME,
            )
        except Exception as e:
            logger.error("Failed to load data for income command: %s", e)
            await interaction.edit_original_response(
                content=f"⚠️ Failed to load categories or accounts: {e}. Please check bot logs."
            )
            return

        if not categories or not accounts:
            await interaction.edit_original_response(
                content="⚠️ Could not load categories or accounts. Please check bot logs.",
            )
            return

        view = IncomeView(
            author=interaction.user,
            description=description,
            amount=amount_val,
            categories=categories,
            accounts=accounts,
            account_currencies=account_currencies,
            date_str=date_str,
            on_confirm_callback=self.handle_save_income,
            recent_accounts=recent_accounts,
            suggested_category=suggested_category if suggested_category in categories else None,
        )

        embed = view.build_embed(status="pending")
        view.message = await interaction.edit_original_response(embed=embed, view=view)

    @app_commands.command(
        name="transfer",
        description="Log a transfer between accounts (supports custom date & target amount)",
    )
    @app_commands.describe(
        amount="Amount to transfer — a number or expression like 10+20",
        description="What is the transfer for? (e.g. Savings, Rent, Loan payback)",
        date="Optional date: YYYY-MM-DD, 'yesterday', or a day like 29 (last 29th). Defaults to today.",
        target_amount="Optional amount received — a number or expression (if currencies differ)",
    )
    async def slash_transfer(
        self,
        interaction: discord.Interaction,
        amount: str,
        description: str,
        date: Optional[str] = None,
        target_amount: Optional[str] = None,
    ):
        """Input: slash command amount/description/date/target amount. Output: opens the confirmation view."""
        try:
            amount_val = eval_amount_expression(amount)
        except ValueError as exc:
            await interaction.response.send_message(
                f"⚠️ Invalid amount: `{amount}`. Enter a number or an expression like `10+20`. {exc}",
                ephemeral=True,
            )
            return

        if amount_val <= 0:
            await interaction.response.send_message("⚠️ Amount must be greater than 0.", ephemeral=True)
            return

        target_amount_val = None
        if target_amount is not None:
            try:
                target_amount_val = eval_amount_expression(target_amount)
            except ValueError as exc:
                await interaction.response.send_message(
                    f"⚠️ Invalid target amount: `{target_amount}`. Enter a number or an expression like `10+20`. {exc}",
                    ephemeral=True,
                )
                return

            if target_amount_val <= 0:
                await interaction.response.send_message("⚠️ Target amount must be greater than 0.", ephemeral=True)
                return

        date_str = None
        if date:
            date_str = parse_date_input(date)
            if not date_str:
                await interaction.response.send_message(
                    f"⚠️ Invalid date format: `{date}`. Please use `YYYY-MM-DD`, `yesterday`, or a day like `29` (last 29th).",
                    ephemeral=True,
                )
                return

        await interaction.response.defer(ephemeral=False)

        try:
            categories = self.repository.get_categories(TransactionKind.TRANSFER)
            accounts = self.repository.get_accounts()
            account_currencies = self.repository.get_account_currencies()
            recent_accounts = self.repository.get_recent_accounts(
                limit=10,
                transaction_type="Transfer",
            )
            suggested_category = self.repository.get_suggested_category(
                description,
                TransactionKind.TRANSFER,
            )
        except Exception as e:
            logger.error("Failed to load data for transfer command: %s", e)
            await interaction.edit_original_response(
                content=f"⚠️ Failed to load categories or accounts: {e}. Please check bot logs."
            )
            return

        if not categories or not accounts:
            await interaction.edit_original_response(
                content="⚠️ Could not load categories or accounts. Please check bot logs.",
            )
            return

        view = TransferView(
            author=interaction.user,
            description=description,
            amount=amount_val,
            categories=categories,
            accounts=accounts,
            account_currencies=account_currencies,
            date_str=date_str,
            target_amount=target_amount_val,
            on_confirm_callback=self.handle_save_transfer,
            recent_accounts=recent_accounts,
            suggested_category=suggested_category if suggested_category in categories else None,
        )

        embed = view.build_embed(status="pending")
        view.message = await interaction.edit_original_response(embed=embed, view=view)


async def setup(bot: commands.Bot):
    """Input: the bot being loaded. Output: registers TransactionsCog with the bot's repository."""
    repository = getattr(bot, "repository", None) or ExpenseRepository()
    await bot.add_cog(TransactionsCog(bot, repository))

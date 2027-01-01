from datetime import datetime
import logging
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from src.core.formatting import format_currency_amount
from src.core.utils import eval_amount_expression, get_current_date
from src.models.analytics import BudgetStatus
from src.services.errors import RepositoryError
from src.services.repository import ExpenseRepository

logger = logging.getLogger("expense-buddy.budget")


class BudgetCog(commands.Cog, name="Budget"):
    """Slash command for setting and viewing monthly budget allowances."""

    def __init__(self, bot: commands.Bot, repository: ExpenseRepository):
        self.bot = bot
        self.repository = repository

    def _resolve_month(self, month: Optional[str]) -> Optional[str]:
        """
        Input: an optional 'YYYY-MM' month from the command; None means this month.
        Output: the validated 'YYYY-MM' string, or None when the format is invalid.
        """
        if not month:
            return get_current_date()[:7]
        cleaned = month.strip()
        try:
            parsed = datetime.strptime(cleaned, "%Y-%m")
        except ValueError:
            return None
        if parsed.strftime("%Y-%m") != cleaned:
            return None
        return cleaned

    def _build_embed(self, status: BudgetStatus) -> discord.Embed:
        """
        Input: a BudgetStatus for one month.
        Output: the embed showing either 'No budget set' or allowance/spent/left/percent.
        """
        if status.allowance is None:
            embed = discord.Embed(
                title=f"💰 Budget — {status.month}",
                description=(
                    f"No budget set for **{status.month}** yet.\n"
                    f"Spent so far: **{format_currency_amount(status.spent_eur, 'EUR')}**\n\n"
                    "Set one with `/budget amount:500`."
                ),
                color=discord.Color.blurple(),
            )
            return embed

        left = status.left_eur if status.left_eur is not None else 0.0
        spent = status.spent_eur
        allowance = status.allowance
        percent = round((spent / allowance * 100), 1) if allowance > 0 else 0.0
        embed = discord.Embed(
            title=f"💰 Budget — {status.month}",
            color=discord.Color.green() if left >= 0 else discord.Color.red(),
        )
        embed.add_field(name="Allowance", value=format_currency_amount(allowance, "EUR"), inline=True)
        embed.add_field(name="Spent", value=format_currency_amount(spent, "EUR"), inline=True)
        embed.add_field(name="Left", value=format_currency_amount(left, "EUR"), inline=True)
        embed.add_field(name="Used", value=f"{percent}%", inline=True)
        embed.set_footer(text="Budgets reset monthly — unused allowance does not carry over.")
        return embed

    @app_commands.command(name="budget", description="Set or view the monthly budget allowance")
    @app_commands.describe(
        amount="Optional allowance (number or expression like 500+100). Omit to view status.",
        month="Optional month as YYYY-MM (defaults to the current month).",
    )
    async def slash_budget(
        self,
        interaction: discord.Interaction,
        amount: Optional[str] = None,
        month: Optional[str] = None,
    ):
        """
        Input: optional amount expression and optional 'YYYY-MM' month from Discord.
        Output: sends an ephemeral embed with the month's budget status after optionally
        saving the new allowance.
        """
        target_month = self._resolve_month(month)
        if target_month is None:
            await interaction.response.send_message(
                f"⚠️ Invalid month `{month}`. Use `YYYY-MM` (e.g. `2026-11`).",
                ephemeral=True,
            )
            return

        if amount is not None:
            try:
                value = eval_amount_expression(amount)
            except ValueError as exc:
                await interaction.response.send_message(
                    f"⚠️ Invalid amount: `{amount}`. {exc}", ephemeral=True
                )
                return
            if value <= 0:
                await interaction.response.send_message(
                    "⚠️ Budget amount must be greater than 0.", ephemeral=True
                )
                return
            try:
                self.repository.set_budget(target_month, value)
            except RepositoryError as exc:
                await interaction.response.send_message(f"⚠️ {exc}", ephemeral=True)
                return
            logger.info("Budget for %s set to %s", target_month, value)

        try:
            status = self.repository.get_budget_status(target_month)
        except RepositoryError as exc:
            await interaction.response.send_message(f"⚠️ {exc}", ephemeral=True)
            return

        await interaction.response.send_message(
            embed=self._build_embed(status), ephemeral=True
        )


async def setup(bot: commands.Bot):
    """Input: the bot being loaded. Output: registers BudgetCog with the bot's repository."""
    repository = getattr(bot, "repository", None) or ExpenseRepository()
    await bot.add_cog(BudgetCog(bot, repository))

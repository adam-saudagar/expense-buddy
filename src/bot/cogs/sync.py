import asyncio
import logging
import discord
from discord import app_commands
from discord.ext import commands

from src.core import config
from src.services.excel_service import ExcelService
from src.models.transaction import TransactionKind

logger = logging.getLogger("expense-buddy.sync")


class SyncCog(commands.Cog, name="Sync"):
    def __init__(self, bot: commands.Bot, excel_service: ExcelService):
        self.bot = bot
        self.excel_service = excel_service

    @app_commands.command(name="sync", description="Reload categories and accounts from the live Excel sheet")
    async def slash_sync(self, interaction: discord.Interaction):
        if not self.excel_service.is_authenticated():
            await interaction.response.send_message(
                "⚠️ Microsoft 365 is not connected yet! Please run `/setup` first.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=False)
        try:
            await asyncio.to_thread(self.excel_service.refresh_cache)
            cats = self.excel_service.get_categories(TransactionKind.EXPENSE)
            inc_cats = self.excel_service.get_categories(TransactionKind.INCOME)
            tr_cats = self.excel_service.get_categories(TransactionKind.TRANSFER)
            accs = self.excel_service.get_accounts()
            await interaction.followup.send(
                f"✅ Sync complete! Loaded **{len(cats)}** expense categories, **{len(inc_cats)}** income categories, "
                f"**{len(tr_cats)}** transfer categories, and **{len(accs)}** accounts from `{config.EXCEL_FILE_PATH}`."
            )
        except Exception as e:
            logger.error("Sync failed: %s", e)
            await interaction.followup.send(f"❌ Sync failed: {e}")


async def setup(bot: commands.Bot):
    excel_service = getattr(bot, "excel_service", None) or ExcelService()
    await bot.add_cog(SyncCog(bot, excel_service))

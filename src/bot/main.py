import sys
import asyncio
import logging
import discord
from discord.ext import commands

from src.core import config
from src.services.excel_service import ExcelService
from src.models.transaction import TransactionKind

# Configure logging
LOG_FILE = config.DATA_DIR / "bot.log"
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
    ],
)
logger = logging.getLogger("expense-buddy")


class ExpenseBuddyBot(commands.Bot):
    def __init__(self, excel_service: ExcelService):
        intents = discord.Intents.default()
        super().__init__(command_prefix=[], intents=intents, help_command=None)
        self.excel_service = excel_service

    async def setup_hook(self):
        # Register cogs
        cogs = [
            "src.bot.cogs.setup",
            "src.bot.cogs.transactions",
            "src.bot.cogs.sync",
            "src.bot.cogs.settings",
        ]
        for cog in cogs:
            try:
                await self.load_extension(cog)
                logger.info("Loaded cog: %s", cog)
            except Exception as e:
                logger.error("Failed to load cog %s: %s", cog, e)

    async def on_ready(self):
        logger.info("=" * 55)
        logger.info("Expense Buddy Bot is online!")
        logger.info("Logged in as: %s (ID: %s)", self.user.name, self.user.id)

        # Sync slash commands
        try:
            synced = await self.tree.sync()
            logger.info("Synced %d application (slash) commands.", len(synced))
        except Exception as e:
            logger.warning("Failed to sync slash commands: %s", e)

        # Pre-fetch and cache categories and accounts from Excel if authenticated
        if self.excel_service.is_authenticated():
            try:
                categories = await asyncio.to_thread(self.excel_service.get_categories, TransactionKind.EXPENSE)
                income_categories = await asyncio.to_thread(self.excel_service.get_categories, TransactionKind.INCOME)
                transfer_categories = await asyncio.to_thread(self.excel_service.get_categories, TransactionKind.TRANSFER)
                accounts = await asyncio.to_thread(self.excel_service.get_accounts)
                account_currencies = await asyncio.to_thread(self.excel_service.get_account_currencies)
                logger.info(
                    "Loaded from Excel: %d expense cats, %d income cats, %d transfer cats, %d accounts (%d with currencies)",
                    len(categories), len(income_categories), len(transfer_categories), len(accounts), len(account_currencies),
                )
            except Exception as e:
                logger.error("Failed to load Excel data on startup: %s", e)
        else:
            logger.warning(
                "⚠️ Microsoft 365 is not yet connected! Use '/setup' in Discord to connect your Excel workbook."
            )

        logger.info("=" * 55)


# Instantiate shared Excel service and bot
excel_service = ExcelService()
bot = ExpenseBuddyBot(excel_service)


def main():
    if not config.DISCORD_BOT_TOKEN or config.DISCORD_BOT_TOKEN == "your_discord_bot_token_here":
        logger.error("DISCORD_BOT_TOKEN is not set in .env! Please update your .env file.")
        sys.exit(1)

    logger.info("Starting Expense Buddy Discord Bot with Office 365 Excel Sync...")
    bot.run(config.DISCORD_BOT_TOKEN)


if __name__ == "__main__":
    main()

import sys
import logging
import discord
from discord.ext import commands

from src.core import config
from src.services.repository import ExpenseRepository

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
    def __init__(self, repository: ExpenseRepository):
        intents = discord.Intents.default()
        super().__init__(command_prefix=[], intents=intents, help_command=None)
        self.repository = repository

    async def setup_hook(self):
        """Input: none. Output: none; loads the bot's cogs."""
        cogs = [
            "src.bot.cogs.transactions",
            "src.bot.cogs.budget",
            "src.bot.cogs.settings",
        ]
        for cog in cogs:
            try:
                await self.load_extension(cog)
                logger.info("Loaded cog: %s", cog)
            except Exception as e:
                logger.error("Failed to load cog %s: %s", cog, e)

    async def on_ready(self):
        """Input: none. Output: none; logs in and syncs application commands."""
        logger.info("=" * 55)
        logger.info("Expense Buddy Bot is online!")
        logger.info("Logged in as: %s (ID: %s)", self.user.name, self.user.id)
        try:
            synced = await self.tree.sync()
            logger.info("Synced %d application (slash) commands.", len(synced))
        except Exception as e:
            logger.warning("Failed to sync slash commands: %s", e)
        logger.info("=" * 55)


def create_bot(repository: ExpenseRepository) -> ExpenseBuddyBot:
    """
    Input: the shared ExpenseRepository the bot commands should write to.
    Output: a configured bot instance (commands load in setup_hook when it starts).
    """
    return ExpenseBuddyBot(repository)


def main():
    """Input: none. Output: none; starts the Discord bot standalone."""
    if not config.DISCORD_BOT_TOKEN or config.DISCORD_BOT_TOKEN == "your_discord_bot_token_here":
        logger.error("DISCORD_BOT_TOKEN is not set in .env! Please update your .env file.")
        sys.exit(1)
    logger.info("Starting Expense Buddy Discord Bot...")
    create_bot(ExpenseRepository()).run(config.DISCORD_BOT_TOKEN)


if __name__ == "__main__":
    main()

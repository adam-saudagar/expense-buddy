import re
import sys
import asyncio
import logging
from datetime import datetime
from typing import Optional, Tuple
import discord
from discord import app_commands
from discord.ext import commands

import config
from services.excel_service import ExcelService, parse_date_input
from ui.expense_view import ExpenseView

# Configure logging
LOG_FILE = config.BASE_DIR / "bot.log"
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
    ],
)
logger = logging.getLogger("expense-buddy")

# Set up bot intents
intents = discord.Intents.default()
intents.message_content = True  # Required for prefix commands like !exp

bot = commands.Bot(command_prefix=config.DISCORD_COMMAND_PREFIX, intents=intents)

# Excel Service Instance
excel_service = ExcelService()


def parse_expense_args(raw_text: str) -> Tuple[Optional[float], Optional[str], Optional[str], Optional[str]]:
    """
    Parses amount, description, and optional date from user input.
    Supports:
      !exp Coffee 4.50
      !exp 4.50 Coffee
      !exp Coffee 4.50 2026-10-18
      !exp yesterday Lunch at Subway 12.00
      !exp 15.00 Team dinner 2d
    Returns: (amount, description, date_str, error_message)
    """
    tokens = raw_text.strip().split()
    if not tokens:
        return (
            None,
            None,
            None,
            "Please provide a description and amount. Example: `!exp Coffee 4.50` or `!exp Coffee 4.50 yesterday`",
        )

    # Detect if any token is a recognized date
    extracted_date = None
    remaining_tokens = []
    for t in tokens:
        d = parse_date_input(t)
        if d and not extracted_date:
            extracted_date = d
        else:
            remaining_tokens.append(t)

    date_str = extracted_date or datetime.now().strftime("%Y-%m-%d")

    if not remaining_tokens:
        return (
            None,
            None,
            None,
            "Please provide both a description and an amount. Example: `!exp Coffee 4.50`",
        )

    def clean_amount(val_str: str) -> Optional[float]:
        cleaned = re.sub(r"^[^\d.-]+", "", val_str)
        try:
            val = float(cleaned)
            return val if val > 0 else None
        except ValueError:
            return None

    # Case 1: Last token is the amount (!exp Coffee 4.50)
    last_val = clean_amount(remaining_tokens[-1])
    if last_val is not None and len(remaining_tokens) > 1:
        description = " ".join(remaining_tokens[:-1])
        return last_val, description, date_str, None

    # Case 2: First token is the amount (!exp 4.50 Coffee)
    first_val = clean_amount(remaining_tokens[0])
    if first_val is not None and len(remaining_tokens) > 1:
        description = " ".join(remaining_tokens[1:])
        return first_val, description, date_str, None

    return (
        None,
        None,
        None,
        (
            "Could not detect a valid amount and description.\n"
            "**Usage Examples:**\n"
            f"• `{config.DISCORD_COMMAND_PREFIX}exp Coffee 4.50`\n"
            f"• `{config.DISCORD_COMMAND_PREFIX}exp Coffee 4.50 2026-10-18`\n"
            f"• `{config.DISCORD_COMMAND_PREFIX}exp yesterday Lunch 15.00`"
        ),
    )


async def handle_save_to_excel(date: str, description: str, category: str, account: str, amount: float):
    """
    Worker function executed when the user confirms an expense.
    Calls ExcelService in a separate thread, properly inserting the row chronologically.
    """
    logger.info("Saving expense to Excel: Date=%s, Desc=%s, Cat=%s, Acc=%s, Amount=%s",
                date, description, category, account, amount)

    await asyncio.to_thread(
        excel_service.add_expense_transaction,
        date_str=date,
        description=description,
        category=category,
        account=account,
        amount=amount,
    )
    logger.info("Successfully recorded expense row in Excel Transactions table for %s!", date)


@bot.event
async def on_ready():
    logger.info("=" * 55)
    logger.info("Expense Buddy Bot is online!")
    logger.info("Logged in as: %s (ID: %s)", bot.user.name, bot.user.id)
    logger.info("Command prefix: %s", config.DISCORD_COMMAND_PREFIX)

    # Sync slash commands
    try:
        synced = await bot.tree.sync()
        logger.info("Synced %d application (slash) commands.", len(synced))
    except Exception as e:
        logger.warning("Failed to sync slash commands: %s", e)

    # Pre-fetch and cache categories and accounts from Excel
    try:
        categories = await asyncio.to_thread(excel_service.get_categories)
        accounts = await asyncio.to_thread(excel_service.get_accounts)
        logger.info("Loaded from Excel: %d categories, %d accounts", len(categories), len(accounts))
    except Exception as e:
        logger.error("Failed to load Excel data on startup: %s", e)

    logger.info("=" * 55)


@bot.command(name="exp")
async def expense_command(ctx: commands.Context, *, args: str = ""):
    """
    Log an expense:
      !exp <description> <amount> [optional date]
      Examples:
        !exp Coffee 4.50
        !exp Coffee 4.50 2026-10-18
        !exp yesterday Lunch 12.00
    """
    amount, description, date_str, error = parse_expense_args(args)
    if error:
        embed = discord.Embed(
            title="⚠️ Invalid Command Format",
            description=error,
            color=discord.Color.gold(),
        )
        await ctx.reply(embed=embed)
        return

    # Fetch live categories and accounts from Excel cache
    categories = await asyncio.to_thread(excel_service.get_categories)
    accounts = await asyncio.to_thread(excel_service.get_accounts)

    if not categories or not accounts:
        await ctx.reply("⚠️ Could not load categories or accounts from Excel. Try `!sync` first.")
        return

    # Create the interactive view
    view = ExpenseView(
        author=ctx.author,
        description=description,
        amount=amount,
        categories=categories,
        accounts=accounts,
        date_str=date_str,
        on_confirm_callback=handle_save_to_excel,
    )

    embed = view.build_embed(status="pending")
    message = await ctx.reply(embed=embed, view=view)
    view.message = message


@bot.tree.command(name="exp", description="Log an expense into Excel (supports custom date)")
@app_commands.describe(
    amount="Amount spent (e.g. 12.50)",
    description="What did you spend on? (e.g. Coffee, Lunch)",
    date="Optional date: YYYY-MM-DD or 'yesterday'. Defaults to today.",
)
async def slash_exp(interaction: discord.Interaction, amount: float, description: str, date: Optional[str] = None):
    """
    Slash command version: /exp amount:12.50 description:Lunch date:2026-10-18
    """
    if amount <= 0:
        await interaction.response.send_message("⚠️ Amount must be greater than 0.", ephemeral=True)
        return

    date_str = None
    if date:
        date_str = parse_date_input(date)
        if not date_str:
            await interaction.response.send_message(
                f"⚠️ Invalid date format: `{date}`. Please use `YYYY-MM-DD` or `yesterday`.",
                ephemeral=True,
            )
            return

    categories = await asyncio.to_thread(excel_service.get_categories)
    accounts = await asyncio.to_thread(excel_service.get_accounts)

    if not categories or not accounts:
        await interaction.response.send_message(
            "⚠️ Could not load categories or accounts from Excel. Please check bot logs.",
            ephemeral=True,
        )
        return

    view = ExpenseView(
        author=interaction.user,
        description=description,
        amount=amount,
        categories=categories,
        accounts=accounts,
        date_str=date_str,
        on_confirm_callback=handle_save_to_excel,
    )

    embed = view.build_embed(status="pending")
    await interaction.response.send_message(embed=embed, view=view)


@bot.command(name="sync")
async def sync_command(ctx: commands.Context):
    """
    Reloads categories and accounts from the live Excel sheet.
    """
    msg = await ctx.reply("🔄 Syncing categories and accounts from Office 365 Excel...")
    try:
        await asyncio.to_thread(excel_service.refresh_cache)
        cats = excel_service.get_categories()
        accs = excel_service.get_accounts()
        await msg.edit(
            content=f"✅ Sync complete! Loaded **{len(cats)}** categories and **{len(accs)}** accounts from `{config.EXCEL_FILE_PATH}`."
        )
    except Exception as e:
        logger.error("Sync failed: %s", e)
        await msg.edit(content=f"❌ Sync failed: {e}")


def main():
    if not config.DISCORD_BOT_TOKEN or config.DISCORD_BOT_TOKEN == "your_discord_bot_token_here":
        logger.error("DISCORD_BOT_TOKEN is not set in .env! Please update your .env file.")
        sys.exit(1)

    logger.info("Starting Expense Buddy Discord Bot with Office 365 Excel Sync...")
    bot.run(config.DISCORD_BOT_TOKEN)


if __name__ == "__main__":
    main()

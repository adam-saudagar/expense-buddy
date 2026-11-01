import sys
import asyncio
import logging
from typing import Optional
import discord
from discord import app_commands
from discord.ext import commands

import config
from services.excel_service import ExcelService, parse_date_input
from ui.expense_view import ExpenseView
from ui.income_view import IncomeView
from ui.transfer_view import TransferView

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

# Set up bot intents
intents = discord.Intents.default()

bot = commands.Bot(command_prefix=[], intents=intents, help_command=None)

# Excel Service Instance
excel_service = ExcelService()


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


async def handle_save_income_to_excel(date: str, description: str, category: str, account: str, amount: float):
    """
    Worker function executed when the user confirms an income.
    Calls ExcelService in a separate thread, properly inserting the row chronologically.
    """
    logger.info("Saving income to Excel: Date=%s, Desc=%s, Cat=%s, Acc=%s, Amount=%s",
                date, description, category, account, amount)

    await asyncio.to_thread(
        excel_service.add_income_transaction,
        date_str=date,
        description=description,
        category=category,
        to_account=account,
        amount=amount,
    )
    logger.info("Successfully recorded income row in Excel Transactions table for %s!", date)


async def handle_save_transfer_to_excel(
    date: str,
    description: str,
    category: str,
    from_account: str,
    to_account: str,
    amount: float,
    target_amount: Optional[float] = None,
):
    """
    Worker function executed when the user confirms a transfer.
    Calls ExcelService in a separate thread, properly inserting the row chronologically.
    """
    effective_target = target_amount if target_amount is not None else amount
    logger.info("Saving transfer to Excel: Date=%s, Desc=%s, Cat=%s, From=%s, To=%s, Amount=%s, TargetAmount=%s",
                date, description, category, from_account, to_account, amount, effective_target)

    await asyncio.to_thread(
        excel_service.add_transfer_transaction,
        date_str=date,
        description=description,
        category=category,
        from_account=from_account,
        to_account=to_account,
        amount=amount,
        target_amount=effective_target,
    )
    logger.info("Successfully recorded transfer row in Excel Transactions table for %s!", date)


@bot.event
async def on_ready():
    logger.info("=" * 55)
    logger.info("Expense Buddy Bot is online!")
    logger.info("Logged in as: %s (ID: %s)", bot.user.name, bot.user.id)

    # Sync slash commands
    try:
        synced = await bot.tree.sync()
        logger.info("Synced %d application (slash) commands.", len(synced))
    except Exception as e:
        logger.warning("Failed to sync slash commands: %s", e)

    # Pre-fetch and cache categories and accounts from Excel if authenticated
    if excel_service.is_authenticated():
        try:
            categories = await asyncio.to_thread(excel_service.get_categories)
            income_categories = await asyncio.to_thread(excel_service.get_income_categories)
            transfer_categories = await asyncio.to_thread(excel_service.get_transfer_categories)
            accounts = await asyncio.to_thread(excel_service.get_accounts)
            account_currencies = await asyncio.to_thread(excel_service.get_account_currencies)
            logger.info(
                "Loaded from Excel: %d expense cats, %d income cats, %d transfer cats, %d accounts (%d with currencies)",
                len(categories), len(income_categories), len(transfer_categories), len(accounts), len(account_currencies)
            )
        except Exception as e:
            logger.error("Failed to load Excel data on startup: %s", e)
    else:
        logger.warning(
            "⚠️ Microsoft 365 is not yet connected! Use '/setup' in Discord to connect your Excel workbook."
        )

    logger.info("=" * 55)


class SetupLinkView(discord.ui.View):
    def __init__(self, login_url: str):
        super().__init__(timeout=900)
        self.add_item(discord.ui.Button(label="Open Microsoft Login", url=login_url, style=discord.ButtonStyle.link))


@bot.tree.command(name="setup", description="Connect or re-authenticate Expense Buddy with Microsoft 365 Excel")
@app_commands.describe(force="Force re-authentication even if already connected")
async def slash_setup(interaction: discord.Interaction, force: bool = False):
    """
    Slash command version of setup.
    """
    if excel_service.is_authenticated() and not force:
        cats = excel_service.get_categories()
        accs = excel_service.get_accounts()
        embed = discord.Embed(
            title="🟢 Microsoft 365 Already Connected",
            description=(
                "Expense Buddy is already connected to your Excel workbook!\n\n"
                f"• **Target Workbook**: `{config.EXCEL_FILE_PATH}`\n"
                f"• **Accounts Loaded**: `{len(accs)}`\n"
                f"• **Categories Loaded**: `{len(cats)}`\n\n"
                "To re-authenticate, run `/setup force:True`."
            ),
            color=discord.Color.green(),
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    await interaction.response.defer(ephemeral=False)

    try:
        flow = await asyncio.to_thread(excel_service.initiate_device_login)
    except Exception as e:
        await interaction.followup.send(f"❌ Failed to initiate Microsoft sign-in: {e}")
        return

    uri = flow.get("verification_uri", "https://microsoft.com/devicelogin")
    user_code = flow.get("user_code", "")

    embed = discord.Embed(
        title="🔐 Link Office 365 Excel to Expense Buddy",
        description=(
            "Please complete this **one-time** sign-in to connect your Excel workbook:\n\n"
            f"**1.** Click the button below or open [**{uri}**]({uri})\n\n"
            f"**2.** Enter this code:\n"
            f"```\n{user_code}\n```\n"
            "**3.** Log in with your Microsoft account and click **Accept**.\n\n"
            "⏳ *Waiting for you to authorize in your browser...*"
        ),
        color=discord.Color.blue(),
    )
    embed.set_footer(text="This code expires in 15 minutes. Token will be saved to storage.")
    view = SetupLinkView(uri)
    await interaction.followup.send(embed=embed, view=view)

    try:
        await asyncio.to_thread(excel_service.complete_device_login, flow)
        cats = excel_service.get_categories()
        accs = excel_service.get_accounts()
        success_embed = discord.Embed(
            title="🎉 Microsoft 365 Connected Successfully!",
            description=(
                "✅ **Setup is complete!**\n\n"
                "• **Token Saved**: Saved to storage volume (`.msal_token_cache.bin`).\n"
                f"• **Target Workbook**: `{config.EXCEL_FILE_PATH}`\n"
                f"• **Accounts Loaded**: `{len(accs)}`\n"
                f"• **Categories Loaded**: `{len(cats)}`\n\n"
                "🚀 Both the **Discord Bot** (`/expense`) and the **Web Viewer Portal** are now operational!"
            ),
            color=discord.Color.brand_green(),
        )
        await interaction.edit_original_response(embed=success_embed, view=None)
    except Exception as e:
        logger.error("Slash setup failed: %s", e)
        err_embed = discord.Embed(
            title="❌ Setup Failed or Timed Out",
            description=f"{e}\n\nPlease run `/setup` again to retry.",
            color=discord.Color.red(),
        )
        await interaction.edit_original_response(embed=err_embed, view=None)


@bot.tree.command(name="expense", description="Log an expense into Excel (supports custom date)")
@app_commands.describe(
    amount="Amount spent (e.g. 12.50)",
    description="What did you spend on? (e.g. Coffee, Lunch)",
    date="Optional date: YYYY-MM-DD or 'yesterday'. Defaults to today.",
)
async def slash_expense(interaction: discord.Interaction, amount: float, description: str, date: Optional[str] = None):
    """
    Slash command version: /expense amount:12.50 description:Lunch date:2026-10-18
    """
    if not excel_service.is_authenticated():
        await interaction.response.send_message(
            "⚠️ Microsoft 365 is not connected yet! Please run `/setup` first.",
            ephemeral=True,
        )
        return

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
            "⚠️ Could not load categories or accounts from Excel. Please check bot logs or run `/sync`.",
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


@bot.tree.command(name="income", description="Log an income into Excel (supports custom date)")
@app_commands.describe(
    amount="Amount earned/received (e.g. 3500.00)",
    description="What was the income from? (e.g. Salary, Freelance)",
    date="Optional date: YYYY-MM-DD or 'yesterday'. Defaults to today.",
)
async def slash_income(interaction: discord.Interaction, amount: float, description: str, date: Optional[str] = None):
    """
    Slash command version: /income amount:3500 description:Salary date:2026-10-18
    """
    if not excel_service.is_authenticated():
        await interaction.response.send_message(
            "⚠️ Microsoft 365 is not connected yet! Please run `/setup` first.",
            ephemeral=True,
        )
        return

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

    categories = await asyncio.to_thread(excel_service.get_income_categories)
    accounts = await asyncio.to_thread(excel_service.get_accounts)

    if not categories or not accounts:
        await interaction.response.send_message(
            "⚠️ Could not load categories or accounts from Excel. Please check bot logs or run `/sync`.",
            ephemeral=True,
        )
        return

    view = IncomeView(
        author=interaction.user,
        description=description,
        amount=amount,
        categories=categories,
        accounts=accounts,
        date_str=date_str,
        on_confirm_callback=handle_save_income_to_excel,
    )

    embed = view.build_embed(status="pending")
    await interaction.response.send_message(embed=embed, view=view)


@bot.tree.command(name="transfer", description="Log a transfer between accounts in Excel (supports custom date & target amount)")
@app_commands.describe(
    amount="Amount to transfer from source account",
    description="What is the transfer for? (e.g. Savings, Rent, Loan payback)",
    date="Optional date: YYYY-MM-DD or 'yesterday'. Defaults to today.",
    target_amount="Optional amount received in destination account if currencies differ",
)
async def slash_transfer(
    interaction: discord.Interaction,
    amount: float,
    description: str,
    date: Optional[str] = None,
    target_amount: Optional[float] = None,
):
    """
    Slash command version: /transfer amount:100 description:Savings date:2026-10-18 target_amount:9100
    """
    if not excel_service.is_authenticated():
        await interaction.response.send_message(
            "⚠️ Microsoft 365 is not connected yet! Please run `/setup` first.",
            ephemeral=True,
        )
        return

    if amount <= 0:
        await interaction.response.send_message("⚠️ Amount must be greater than 0.", ephemeral=True)
        return

    if target_amount is not None and target_amount <= 0:
        await interaction.response.send_message("⚠️ Target amount must be greater than 0.", ephemeral=True)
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

    categories = await asyncio.to_thread(excel_service.get_transfer_categories)
    accounts = await asyncio.to_thread(excel_service.get_accounts)
    account_currencies = await asyncio.to_thread(excel_service.get_account_currencies)

    if not categories or not accounts:
        await interaction.response.send_message(
            "⚠️ Could not load categories or accounts from Excel. Please check bot logs or run `/sync`.",
            ephemeral=True,
        )
        return

    view = TransferView(
        author=interaction.user,
        description=description,
        amount=amount,
        categories=categories,
        accounts=accounts,
        account_currencies=account_currencies,
        date_str=date_str,
        target_amount=target_amount,
        on_confirm_callback=handle_save_transfer_to_excel,
    )

    embed = view.build_embed(status="pending")
    await interaction.response.send_message(embed=embed, view=view)


@bot.tree.command(name="sync", description="Reload categories and accounts from the live Excel sheet")
async def slash_sync(interaction: discord.Interaction):
    """
    Slash command to reload categories and accounts from the live Excel sheet.
    """
    if not excel_service.is_authenticated():
        await interaction.response.send_message(
            "⚠️ Microsoft 365 is not connected yet! Please run `/setup` first.",
            ephemeral=True,
        )
        return

    await interaction.response.defer(ephemeral=False)
    try:
        await asyncio.to_thread(excel_service.refresh_cache)
        cats = excel_service.get_categories()
        inc_cats = excel_service.get_income_categories()
        tr_cats = excel_service.get_transfer_categories()
        accs = excel_service.get_accounts()
        await interaction.followup.send(
            f"✅ Sync complete! Loaded **{len(cats)}** expense categories, **{len(inc_cats)}** income categories, "
            f"**{len(tr_cats)}** transfer categories, and **{len(accs)}** accounts from `{config.EXCEL_FILE_PATH}`."
        )
    except Exception as e:
        logger.error("Sync failed: %s", e)
        await interaction.followup.send(f"❌ Sync failed: {e}")


def main():
    if not config.DISCORD_BOT_TOKEN or config.DISCORD_BOT_TOKEN == "your_discord_bot_token_here":
        logger.error("DISCORD_BOT_TOKEN is not set in .env! Please update your .env file.")
        sys.exit(1)

    logger.info("Starting Expense Buddy Discord Bot with Office 365 Excel Sync...")
    bot.run(config.DISCORD_BOT_TOKEN)


if __name__ == "__main__":
    main()

import asyncio
import logging
import discord
from discord import app_commands
from discord.ext import commands

from src.core import config
from src.services.excel_service import ExcelService
from src.models.transaction import TransactionKind

logger = logging.getLogger("expense-buddy.setup")


class SetupLinkView(discord.ui.View):
    def __init__(self, login_url: str):
        super().__init__(timeout=None)
        self.add_item(discord.ui.Button(label="Open Microsoft Login", url=login_url, style=discord.ButtonStyle.link))


class SetupCog(commands.Cog, name="Setup"):
    def __init__(self, bot: commands.Bot, excel_service: ExcelService):
        self.bot = bot
        self.excel_service = excel_service

    @app_commands.command(name="setup", description="Connect or re-authenticate Expense Buddy with Microsoft 365 Excel")
    @app_commands.describe(force="Force re-authentication even if already connected")
    async def slash_setup(self, interaction: discord.Interaction, force: bool = False):
        if self.excel_service.is_authenticated() and not force:
            cats = self.excel_service.get_categories(TransactionKind.EXPENSE)
            accs = self.excel_service.get_accounts()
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
            flow = await asyncio.to_thread(self.excel_service.initiate_device_login)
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
            await asyncio.to_thread(self.excel_service.complete_device_login, flow)
            cats = self.excel_service.get_categories(TransactionKind.EXPENSE)
            accs = self.excel_service.get_accounts()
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


async def setup(bot: commands.Bot):
    excel_service = getattr(bot, "excel_service", None) or ExcelService()
    await bot.add_cog(SetupCog(bot, excel_service))

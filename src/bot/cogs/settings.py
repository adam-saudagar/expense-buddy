import logging
from typing import List, Optional
import zoneinfo
import discord
from discord import app_commands
from discord.ext import commands

from src.core import config
from src.core.utils import get_current_datetime, resolve_timezone

logger = logging.getLogger("expense-buddy.settings")

# Pre-curated list of common timezones for quick autocomplete suggestions
POPULAR_TIMEZONES = [
    "Europe/Berlin",
    "Europe/London",
    "Europe/Paris",
    "Europe/Amsterdam",
    "Europe/Rome",
    "Europe/Madrid",
    "Europe/Zurich",
    "Europe/Warsaw",
    "Asia/Kolkata",
    "Asia/Dubai",
    "Asia/Singapore",
    "Asia/Tokyo",
    "Asia/Shanghai",
    "Asia/Hong_Kong",
    "America/New_York",
    "America/Chicago",
    "America/Denver",
    "America/Los_Angeles",
    "America/Toronto",
    "America/Vancouver",
    "America/Sao_Paulo",
    "Australia/Sydney",
    "Australia/Melbourne",
    "Pacific/Auckland",
    "UTC",
]


async def timezone_autocomplete(
    interaction: discord.Interaction,
    current: str,
) -> List[app_commands.Choice[str]]:
    query = current.strip().lower()
    choices: List[app_commands.Choice[str]] = []

    if not query:
        # Suggest popular timezones initially
        for tz in POPULAR_TIMEZONES[:25]:
            choices.append(app_commands.Choice(name=tz, value=tz))
        return choices

    # First check popular timezones
    seen = set()
    for tz in POPULAR_TIMEZONES:
        if query in tz.lower():
            seen.add(tz)
            choices.append(app_commands.Choice(name=tz, value=tz))
            if len(choices) >= 25:
                return choices

    # Then search all available IANA timezones
    try:
        for tz in sorted(zoneinfo.available_timezones()):
            if tz not in seen and query in tz.lower():
                choices.append(app_commands.Choice(name=tz, value=tz))
                if len(choices) >= 25:
                    break
    except Exception:
        pass

    return choices


class SettingsCog(commands.Cog, name="Settings"):
    """Cog for managing bot configuration, including timezone."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    setting_group = app_commands.Group(name="setting", description="Manage Expense Buddy configuration")

    async def _handle_timezone(
        self,
        interaction: discord.Interaction,
        timezone: Optional[str] = None,
    ):
        if not timezone:
            current_tz = config.get_timezone_name()
            now_dt = get_current_datetime()
            embed = discord.Embed(
                title="🌐 Current Timezone",
                description=(
                    f"The bot is currently operating in **`{current_tz}`**.\n\n"
                    f"📅 **Current Date**: `{now_dt.strftime('%Y-%m-%d')}`\n"
                    f"⏰ **Current Time**: `{now_dt.strftime('%H:%M:%S')}`\n\n"
                    "To change the timezone, use `/setting timezone <name>`.\n"
                    "*(e.g. `Europe/Berlin`, `Asia/Kolkata`, `America/New_York`, `UTC`)*"
                ),
                color=discord.Color.blurple(),
                timestamp=now_dt,
            )
            embed.set_footer(text="Dates for /expense, /income, and /transfer are evaluated in this timezone.")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        cleaned_input = timezone.strip()
        matched_tz = resolve_timezone(cleaned_input)

        if not matched_tz:
            err_embed = discord.Embed(
                title="⚠️ Invalid Timezone",
                description=(
                    f"Could not recognize **`{cleaned_input}`** as a valid timezone.\n\n"
                    "Please provide a standard IANA timezone name or abbreviation, such as:\n"
                    "• `Europe/Berlin`\n"
                    "• `Asia/Kolkata` (or `IST`)\n"
                    "• `Europe/London` (or `GMT`)\n"
                    "• `America/New_York` (or `EST`)\n"
                    "• `America/Los_Angeles` (or `PST`)\n"
                    "• `UTC`"
                ),
                color=discord.Color.red(),
            )
            await interaction.response.send_message(embed=err_embed, ephemeral=True)
            return

        config.set_timezone_name(matched_tz)
        logger.info("Timezone updated to %s by user %s", matched_tz, interaction.user)
        now_dt = get_current_datetime()

        success_embed = discord.Embed(
            title="✅ Timezone Updated Successfully",
            description=(
                f"Bot timezone has been changed to **`{matched_tz}`**.\n\n"
                f"📅 **Current Date**: `{now_dt.strftime('%Y-%m-%d')}`\n"
                f"⏰ **Current Time**: `{now_dt.strftime('%H:%M:%S')}`\n\n"
                "🚀 All new transactions (`/expense`, `/income`, `/transfer`) will now default to this local date!"
            ),
            color=discord.Color.brand_green(),
            timestamp=now_dt,
        )
        await interaction.response.send_message(embed=success_embed, ephemeral=True)

    @setting_group.command(name="timezone", description="View or change the bot's operating timezone")
    @app_commands.describe(timezone="IANA timezone name or abbreviation (e.g. Europe/Berlin, Asia/Kolkata, UTC)")
    @app_commands.autocomplete(timezone=timezone_autocomplete)
    async def setting_timezone(
        self,
        interaction: discord.Interaction,
        timezone: Optional[str] = None,
    ):
        await self._handle_timezone(interaction, timezone)


async def setup(bot: commands.Bot):
    await bot.add_cog(SettingsCog(bot))

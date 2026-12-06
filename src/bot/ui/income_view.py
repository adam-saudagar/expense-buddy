from typing import Callable, Dict, List, Optional
import discord

from src.core.formatting import format_currency_amount
from src.core.utils import get_current_date, get_current_datetime, parse_date_input


class IncomeDateModal(discord.ui.Modal, title="Change Income Date"):
    date_input = discord.ui.TextInput(
        label="Income Date",
        placeholder="YYYY-MM-DD, 'yesterday', or 29 for the last 29th",
        required=True,
        max_length=25,
    )

    def __init__(self, current_date_str: str, on_date_change: Callable):
        super().__init__()
        self.on_date_change = on_date_change
        self.date_input.default = current_date_str

    async def on_submit(self, interaction: discord.Interaction):
        parsed = parse_date_input(self.date_input.value)
        if not parsed:
            await interaction.response.send_message(
                f"⚠️ Invalid date format: `{self.date_input.value}`.\n"
                "Please use `YYYY-MM-DD` (e.g. `2026-10-18`), `DD/MM/YYYY`, keywords like `yesterday`/`2d`, or a day like `29` (the last 29th).",
                ephemeral=True,
            )
            return
        await self.on_date_change(interaction, parsed)


class IncomeCategorySelect(discord.ui.Select):
    def __init__(self, categories: List[str]):
        options = [
            discord.SelectOption(label=cat, value=cat)
            for cat in categories[:25]
        ]
        super().__init__(
            placeholder="Select Income Category...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        view: IncomeView = self.view  # type: ignore
        view.selected_category = self.values[0]
        view.category_is_suggested = False
        view.rebuild_items()
        await interaction.response.edit_message(embed=view.build_embed(), view=view)


class IncomeAccountSelect(discord.ui.Select):
    def __init__(
        self,
        accounts: List[str],
        placeholder: str = "Select Destination Account (Deposit To)...",
        account_currencies: Optional[Dict[str, str]] = None,
    ):
        options = [
            discord.SelectOption(
                label=acc[:100],
                value=acc,
                description=f"Currency: {account_currencies.get(acc, 'EUR')}" if account_currencies else None,
            )
            for acc in accounts[:25]
        ]
        super().__init__(
            placeholder=placeholder,
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        view: IncomeView = self.view  # type: ignore
        view.selected_account = self.values[0]
        view.rebuild_items()
        await interaction.response.edit_message(embed=view.build_embed(), view=view)


class IncomeView(discord.ui.View):
    def __init__(
        self,
        author: discord.User | discord.Member,
        description: str,
        amount: float,
        categories: List[str],
        accounts: List[str],
        account_currencies: Optional[Dict[str, str]] = None,
        date_str: Optional[str] = None,
        on_confirm_callback: Optional[Callable] = None,
        timeout: Optional[float] = None,
        recent_accounts: Optional[List[str]] = None,
        suggested_category: Optional[str] = None,
    ):
        super().__init__(timeout=timeout)
        self.author = author
        self.description = description
        self.amount = amount
        self.categories = categories
        self.accounts = accounts
        self.account_currencies = account_currencies or {}
        self.recent_accounts: List[str] = recent_accounts or []
        self.on_confirm_callback = on_confirm_callback

        self.selected_date: str = date_str or get_current_date()
        # A category matched from past descriptions is pre-selected but stays editable,
        # so it is only trusted once it is still a live category.
        self.category_is_suggested = bool(suggested_category and suggested_category in categories)
        self.selected_category: Optional[str] = suggested_category if self.category_is_suggested else None
        self.selected_account: Optional[str] = None
        self.error_message: Optional[str] = None

        # Category dropdown
        self.category_select = IncomeCategorySelect(categories)

        # Destination Account dropdown(s) based on recently used accounts
        recent_set = {a.lower() for a in self.recent_accounts}
        account_lookup = {acc.lower(): acc for acc in accounts}
        valid_recents = [account_lookup[a.lower()] for a in self.recent_accounts if a.lower() in account_lookup]
        rest_accounts = [acc for acc in accounts if acc.lower() not in recent_set]

        # if there are both recent and rest accounts, create two dropdowns
        if valid_recents and rest_accounts:
            self.account_select = None
            self.acc_select_1 = IncomeAccountSelect(
                valid_recents,
                placeholder="⚡ Recent Accounts (Deposit To)...",
                account_currencies=self.account_currencies,
            )
            self.acc_select_2 = IncomeAccountSelect(
                rest_accounts,
                placeholder="📂 Other Accounts...",
                account_currencies=self.account_currencies,
            )
        # if there are only recent accounts
        elif valid_recents and not rest_accounts:
            self.account_select = IncomeAccountSelect(
                valid_recents,
                placeholder="Select Destination Account (Deposit To)...",
                account_currencies=self.account_currencies,
            )
            self.acc_select_1 = None
            self.acc_select_2 = None
        else:
            # if there are no recent accounts, just create a single dropdown
            if len(accounts) <= 25:
                self.account_select = IncomeAccountSelect(
                    accounts,
                    placeholder="Select Destination Account (Deposit To)...",
                    account_currencies=self.account_currencies,
                )
                self.acc_select_1 = None
                self.acc_select_2 = None
            # if there are too many accounts (>25), split them into two dropdowns
            else:
                split_idx = (len(accounts) + 1) // 2
                part1 = accounts[:split_idx]
                part2 = accounts[split_idx:]
                self.account_select = None
                self.acc_select_1 = IncomeAccountSelect(
                    part1,
                    f"Select Account (1 - {len(part1)})...",
                    account_currencies=self.account_currencies,
                )
                self.acc_select_2 = IncomeAccountSelect(
                    part2,
                    f"Select Account ({len(part1)+1} - {len(accounts)})...",
                    account_currencies=self.account_currencies,
                )

        # Buttons
        self.confirm_btn = discord.ui.Button(
            label="Confirm Income",
            style=discord.ButtonStyle.success,
            disabled=True,
        )
        self.confirm_btn.callback = self._confirm_callback

        self.date_btn = discord.ui.Button(
            label=self._format_date_label(),
            style=discord.ButtonStyle.secondary,
        )
        self.date_btn.callback = self._open_date_modal

        self.reset_btn = discord.ui.Button(
            label="Change Dropdowns",
            style=discord.ButtonStyle.secondary,
        )
        self.reset_btn.callback = self._reset_callback

        self.cancel_btn = discord.ui.Button(
            label="Cancel",
            style=discord.ButtonStyle.danger,
        )
        self.cancel_btn.callback = self._cancel_callback

        # Initial layout build
        self.rebuild_items()

    def _format_date_label(self) -> str:
        today_str = get_current_date()
        if self.selected_date == today_str:
            return "📅 Date: Today"
        return f"📅 Date: {self.selected_date}"

    def get_account_currency(self, account_name: Optional[str]) -> str:
        """
        Input: the account name chosen in the embed, which is None until the user
        picks one from the dropdown.
        Returns its currency code, or "" while no account is chosen so the amount is
        rendered without a symbol instead of a guessed euro sign.
        """
        if not account_name:
            return ""
        return self.account_currencies.get(account_name, "EUR")

    def rebuild_items(self):
        """
        Dynamically rebuilds the view components.
        When a dropdown is selected, it is removed from the view to keep it compact.
        """
        self.clear_items()
        current_row = 0

        # The category select stays on screen while its value is only a suggestion, so
        # it can be changed; the suggested option is marked as the current choice.
        if not self.selected_category or self.category_is_suggested:
            for option in self.category_select.options:
                option.default = option.value == self.selected_category
            self.category_select.row = current_row
            self.add_item(self.category_select)
            current_row += 1

        # Only display account select(s) if not yet chosen
        if not self.selected_account:
            if self.account_select:
                self.account_select.row = current_row
                self.add_item(self.account_select)
                current_row += 1
            else:
                if self.acc_select_1:
                    self.acc_select_1.row = current_row
                    self.add_item(self.acc_select_1)
                    current_row += 1
                if self.acc_select_2:
                    self.acc_select_2.row = current_row
                    self.add_item(self.acc_select_2)
                    current_row += 1

        # Action Buttons row
        is_ready = bool(self.selected_category and self.selected_account)
        self.confirm_btn.row = current_row
        self.confirm_btn.disabled = not is_ready
        self.add_item(self.confirm_btn)

        self.date_btn.row = current_row
        self.date_btn.label = self._format_date_label()
        self.add_item(self.date_btn)

        if self.selected_category or self.selected_account:
            self.reset_btn.row = current_row
            self.add_item(self.reset_btn)

        self.cancel_btn.row = current_row
        self.add_item(self.cancel_btn)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message(
                "⚠️ Only the person who initiated this command can select options.",
                ephemeral=True,
            )
            return False
        return True

    def build_embed(self, status: str = "pending") -> discord.Embed:
        today_str = get_current_date()
        date_display = (
            f"**{self.selected_date}** *(Today)*"
            if self.selected_date == today_str
            else f"**{self.selected_date}** *(Custom/Past)*"
        )

        if status == "confirmed":
            color = discord.Color.green()
            title = "✅ Income Logged to Excel"
        elif status == "saving":
            color = discord.Color.gold()
            title = "⏳ Saving Income to Excel..."
        elif status == "error":
            color = discord.Color.red()
            title = "❌ Error Saving to Excel"
        elif status == "cancelled":
            color = discord.Color.dark_grey()
            title = "❌ Income Cancelled"
        else:
            color = discord.Color.brand_green()
            title = "💰 Log New Income"

        embed = discord.Embed(
            title=title,
            color=color,
            timestamp=get_current_datetime(),
        )

        embed.add_field(name="Amount", value=format_currency_amount(self.amount, self.get_account_currency(self.selected_account)), inline=True)
        embed.add_field(name="Description", value=self.description, inline=True)
        embed.add_field(name="Type", value="Income", inline=True)

        if self.selected_category:
            cat_display = f"**{self.selected_category}**"
            if self.category_is_suggested:
                cat_display += " *(suggested)*"
        else:
            cat_display = "*Please select below*"
        acc_display = f"**{self.selected_account}**" if self.selected_account else "*Please select below*"

        embed.add_field(name="Category", value=cat_display, inline=True)
        embed.add_field(name="Deposit To (Account)", value=acc_display, inline=True)
        embed.add_field(name="Date", value=date_display, inline=True)

        if status == "pending":
            if not self.selected_category:
                embed.set_footer(text="Select Category & Account, or click 'Date' to change date.")
            elif not self.selected_account:
                embed.set_footer(text="Select Account, or click 'Date' to change date.")
            else:
                embed.set_footer(text="Ready! Click 'Confirm Income' to insert into Excel.")
            if self.category_is_suggested:
                embed.set_footer(text=f"{embed.footer.text} Category suggested from your history.")
        elif status == "saving":
            embed.set_footer(text="Inserting into Excel at correct chronological position...")
        elif status == "confirmed":
            embed.set_footer(text=f"Logged into Excel Transactions table on {self.selected_date}")
        elif status == "error":
            embed.set_footer(text=self.error_message or "Failed to record transaction.")

        return embed

    async def _open_date_modal(self, interaction: discord.Interaction):
        modal = IncomeDateModal(
            current_date_str=self.selected_date,
            on_date_change=self._handle_date_change,
        )
        await interaction.response.send_modal(modal)

    async def _handle_date_change(self, interaction: discord.Interaction, new_date: str):
        self.selected_date = new_date
        self.rebuild_items()
        await interaction.response.edit_message(embed=self.build_embed(status="pending"), view=self)

    async def _reset_callback(self, interaction: discord.Interaction):
        self.selected_category = None
        self.category_is_suggested = False
        self.selected_account = None
        self.rebuild_items()
        await interaction.response.edit_message(embed=self.build_embed(status="pending"), view=self)

    async def _confirm_callback(self, interaction: discord.Interaction):
        # Removing the components makes a second click impossible and keeps the
        # channel history free of dead buttons once the row is no longer actionable.
        await interaction.response.edit_message(embed=self.build_embed(status="saving"), view=None)

        if self.on_confirm_callback:
            try:
                await self.on_confirm_callback(
                    date=self.selected_date,
                    description=self.description,
                    category=self.selected_category,
                    account=self.selected_account,
                    amount=self.amount,
                )
                await interaction.edit_original_response(embed=self.build_embed(status="confirmed"), view=None)
            except Exception as e:
                self.error_message = str(e)
                await interaction.edit_original_response(embed=self.build_embed(status="error"), view=None)
        else:
            await interaction.edit_original_response(embed=self.build_embed(status="confirmed"), view=None)

        self.stop()

    async def _cancel_callback(self, interaction: discord.Interaction):
        embed = self.build_embed(status="cancelled")
        await interaction.response.edit_message(embed=embed, view=None)
        self.stop()

    async def on_timeout(self) -> None:
        # An abandoned form expires with Discord's view timeout, so drop the row too.
        if hasattr(self, "message") and self.message:
            try:
                await self.message.edit(view=None)
            except Exception:
                pass

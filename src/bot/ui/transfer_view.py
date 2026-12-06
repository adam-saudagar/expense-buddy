import re
from typing import Callable, Dict, List, Optional
import discord

from src.core.formatting import format_currency_amount
from src.core.utils import get_current_date, get_current_datetime, parse_date_input


class TargetAmountModal(discord.ui.Modal):
    def __init__(
        self,
        to_currency: str,
        to_account: str,
        current_val: Optional[float],
        on_amount_set: Callable,
    ):
        super().__init__(title=f"Set Target Amount ({to_currency})")
        self.on_amount_set = on_amount_set

        self.amount_input = discord.ui.TextInput(
            label=f"Amount Received in {to_account[:30]}",
            placeholder=f"Enter amount in {to_currency} (e.g. 9100.00)",
            default=f"{current_val:,.2f}".replace(",", "") if current_val is not None else "",
            required=True,
            max_length=20,
        )
        self.add_item(self.amount_input)

    async def on_submit(self, interaction: discord.Interaction):
        raw = self.amount_input.value.strip().replace(",", "")
        cleaned = re.sub(r"^[^\d.-]+", "", raw)
        try:
            val = float(cleaned)
            if val <= 0:
                raise ValueError("Amount must be greater than 0")
        except ValueError:
            await interaction.response.send_message(
                f"⚠️ Invalid target amount: `{self.amount_input.value}`. Please enter a valid positive number.",
                ephemeral=True,
            )
            return

        await self.on_amount_set(interaction, val)


class TransferDateModal(discord.ui.Modal, title="Change Transfer Date"):
    date_input = discord.ui.TextInput(
        label="Transfer Date",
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


class TransferCategorySelect(discord.ui.Select):
    def __init__(self, categories: List[str]):
        options = [
            discord.SelectOption(label=cat, value=cat)
            for cat in categories[:25]
        ]
        super().__init__(
            placeholder="Select Transfer Category...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        view: TransferView = self.view  # type: ignore
        view.selected_category = self.values[0]
        view.category_is_suggested = False
        view.rebuild_items()
        await interaction.response.edit_message(embed=view.build_embed(), view=view)


class TransferAccountSelect(discord.ui.Select):
    def __init__(
        self,
        accounts: List[str],
        placeholder: str,
        account_currencies: Dict[str, str],
        is_from: bool = True,
    ):
        options = [
            discord.SelectOption(
                label=acc[:100],
                value=acc,
                description=f"Currency: {account_currencies.get(acc, 'EUR')}",
            )
            for acc in accounts[:25]
        ]
        super().__init__(
            placeholder=placeholder,
            min_values=1,
            max_values=1,
            options=options,
        )
        self.is_from = is_from

    async def callback(self, interaction: discord.Interaction):
        view: TransferView = self.view  # type: ignore
        if self.is_from:
            view.selected_from_account = self.values[0]
        else:
            view.selected_to_account = self.values[0]
            # Check currencies
            from_curr = view.get_account_currency(view.selected_from_account)
            to_curr = view.get_account_currency(view.selected_to_account)
            if from_curr == to_curr and view.target_amount is None:
                view.target_amount = view.amount
            elif from_curr != to_curr and view.target_amount == view.amount:
                # Currencies differ, so reset target_amount to require explicit input
                view.target_amount = None

        view.rebuild_items()
        await interaction.response.edit_message(embed=view.build_embed(), view=view)


class TransferView(discord.ui.View):
    def __init__(
        self,
        author: discord.User | discord.Member,
        description: str,
        amount: float,
        categories: List[str],
        accounts: List[str],
        account_currencies: Optional[Dict[str, str]] = None,
        date_str: Optional[str] = None,
        target_amount: Optional[float] = None,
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
        self.account_currencies: Dict[str, str] = account_currencies or {}
        self.recent_accounts: List[str] = recent_accounts or []
        self.target_amount: Optional[float] = target_amount
        self.on_confirm_callback = on_confirm_callback

        self.selected_date: str = date_str or get_current_date()
        # A category matched from past descriptions is pre-selected but stays editable,
        # so it is only trusted once it is still a live category.
        self.category_is_suggested = bool(suggested_category and suggested_category in categories)
        self.selected_category: Optional[str] = suggested_category if self.category_is_suggested else None
        self.selected_from_account: Optional[str] = None
        self.selected_to_account: Optional[str] = None
        self.error_message: Optional[str] = None

        # Category dropdown
        self.category_select = TransferCategorySelect(categories)

        # Buttons
        self.confirm_btn = discord.ui.Button(
            label="Confirm Transfer",
            style=discord.ButtonStyle.success,
            disabled=True,
        )
        self.confirm_btn.callback = self._confirm_callback

        self.target_amount_btn = discord.ui.Button(
            label="💱 Set Target Amount",
            style=discord.ButtonStyle.primary,
        )
        self.target_amount_btn.callback = self._open_target_amount_modal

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

    def get_account_currency(self, account_name: Optional[str]) -> str:
        """
        Input: the account name chosen in the embed, which is None until the user
        picks one from a dropdown.
        Returns its currency code, or "" while no account is chosen so the source
        amount is rendered without a symbol instead of a guessed euro sign.
        """
        if not account_name:
            return ""
        return self.account_currencies.get(account_name, "EUR")

    def are_currencies_different(self) -> bool:
        if not self.selected_from_account or not self.selected_to_account:
            return False
        return self.get_account_currency(self.selected_from_account) != self.get_account_currency(self.selected_to_account)

    def _format_date_label(self) -> str:
        today_str = get_current_date()
        if self.selected_date == today_str:
            return "📅 Date: Today"
        return f"📅 Date: {self.selected_date}"

    def rebuild_items(self):
        """
        Dynamically rebuilds the view components.
        Flow:
          1. Category dropdown (if not yet chosen)
          2. From Account dropdown(s) (if not yet chosen)
          3. To Account dropdown(s) (if From Account is chosen, but To Account is not yet chosen)
          4. Action Buttons (Confirm, Set Target Amount [if cross-currency], Date, Change Dropdowns, Cancel)
        Guarantees total action rows never exceed Discord's 5-row limit.
        """
        self.clear_items()
        current_row = 0

        # Auto-match target amount if same currency and not set yet
        if self.selected_from_account and self.selected_to_account:
            from_curr = self.get_account_currency(self.selected_from_account)
            to_curr = self.get_account_currency(self.selected_to_account)
            if from_curr == to_curr and self.target_amount is None:
                self.target_amount = self.amount

        # 1. Category Select, kept on screen while its value is only a suggestion so it
        # can be changed; the suggested option is marked as the current choice.
        if not self.selected_category or self.category_is_suggested:
            for option in self.category_select.options:
                option.default = option.value == self.selected_category
            self.category_select.row = current_row
            self.add_item(self.category_select)
            current_row += 1

        # 2. From Account Select
        if not self.selected_from_account:
            recent_set = {a.lower() for a in self.recent_accounts}
            account_lookup = {acc.lower(): acc for acc in self.accounts}
            valid_recents = [account_lookup[a.lower()] for a in self.recent_accounts if a.lower() in account_lookup]
            rest_accounts = [acc for acc in self.accounts if acc.lower() not in recent_set]

            # if there are both recents and rest accounts
            if valid_recents and rest_accounts:
                sel1 = TransferAccountSelect(
                    valid_recents,
                    placeholder="⚡ Recent Accounts (Transfer From)...",
                    account_currencies=self.account_currencies,
                    is_from=True,
                )
                sel1.row = current_row
                self.add_item(sel1)
                current_row += 1

                sel2 = TransferAccountSelect(
                    rest_accounts,
                    placeholder="📂 Other Accounts (Transfer From)...",
                    account_currencies=self.account_currencies,
                    is_from=True,
                )
                sel2.row = current_row
                self.add_item(sel2)
                current_row += 1
            # if there are only recent accounts
            elif valid_recents and not rest_accounts:
                sel = TransferAccountSelect(
                    valid_recents,
                    placeholder="Select Source Account (Transfer From)...",
                    account_currencies=self.account_currencies,
                    is_from=True,
                )
                sel.row = current_row
                self.add_item(sel)
                current_row += 1
            # if there are no recent accounts, just create a single dropdown
            else:
                # if there are too many accounts to fit in one dropdown, split them into two
                if len(self.accounts) <= 25:
                    sel = TransferAccountSelect(
                        self.accounts,
                        placeholder="Select Source Account (Transfer From)...",
                        account_currencies=self.account_currencies,
                        is_from=True,
                    )
                    sel.row = current_row
                    self.add_item(sel)
                    current_row += 1
                # if there are too many accounts (>25), split them into two dropdowns
                else:
                    split_idx = (len(self.accounts) + 1) // 2
                    p1 = self.accounts[:split_idx]
                    p2 = self.accounts[split_idx:]
                    sel1 = TransferAccountSelect(
                        p1,
                        f"Transfer From (1 - {len(p1)})...",
                        self.account_currencies,
                        is_from=True,
                    )
                    sel1.row = current_row
                    self.add_item(sel1)
                    current_row += 1

                    sel2 = TransferAccountSelect(
                        p2,
                        f"Transfer From ({len(p1)+1} - {len(self.accounts)})...",
                        self.account_currencies,
                        is_from=True,
                    )
                    sel2.row = current_row
                    self.add_item(sel2)
                    current_row += 1

        # 3. To Account Select (only after From Account is chosen)
        elif not self.selected_to_account:
            to_candidates = [a for a in self.accounts if a != self.selected_from_account]
            recent_set = {a.lower() for a in self.recent_accounts}
            account_lookup = {acc.lower(): acc for acc in to_candidates}
            valid_recents = [account_lookup[a.lower()] for a in self.recent_accounts if a.lower() in account_lookup]
            rest_accounts = [acc for acc in to_candidates if acc.lower() not in recent_set]

            # if there are both recents and rest accounts
            if valid_recents and rest_accounts:
                sel1 = TransferAccountSelect(
                    valid_recents,
                    placeholder="⚡ Recent Accounts (Transfer To)...",
                    account_currencies=self.account_currencies,
                    is_from=False,
                )
                sel1.row = current_row
                self.add_item(sel1)
                current_row += 1

                sel2 = TransferAccountSelect(
                    rest_accounts,
                    placeholder="📂 Other Accounts (Transfer To)...",
                    account_currencies=self.account_currencies,
                    is_from=False,
                )
                sel2.row = current_row
                self.add_item(sel2)
                current_row += 1
            # if there are only recent accounts
            elif valid_recents and not rest_accounts:
                sel = TransferAccountSelect(
                    valid_recents,
                    placeholder="Select Destination Account (Transfer To)...",
                    account_currencies=self.account_currencies,
                    is_from=False,
                )
                sel.row = current_row
                self.add_item(sel)
                current_row += 1
            # if there are no recent accounts, just create a single dropdown
            else:
                # if there are too many accounts to fit in one dropdown, split them into two
                if len(to_candidates) <= 25:
                    sel = TransferAccountSelect(
                        to_candidates,
                        placeholder="Select Destination Account (Transfer To)...",
                        account_currencies=self.account_currencies,
                        is_from=False,
                    )
                    sel.row = current_row
                    self.add_item(sel)
                    current_row += 1
                # if there are too many accounts (>25), split them into two dropdowns
                else:
                    split_idx = (len(to_candidates) + 1) // 2
                    p1 = to_candidates[:split_idx]
                    p2 = to_candidates[split_idx:]
                    sel1 = TransferAccountSelect(
                        p1,
                        f"Transfer To (1 - {len(p1)})...",
                        self.account_currencies,
                        is_from=False,
                    )
                    sel1.row = current_row
                    self.add_item(sel1)
                    current_row += 1

                    sel2 = TransferAccountSelect(
                        p2,
                        f"Transfer To ({len(p1)+1} - {len(to_candidates)})...",
                        self.account_currencies,
                        is_from=False,
                    )
                    sel2.row = current_row
                    self.add_item(sel2)
                    current_row += 1

        # 4. Action Buttons row
        currencies_differ = self.are_currencies_different()
        is_target_ready = (not currencies_differ) or (self.target_amount is not None)
        is_ready = bool(
            self.selected_category
            and self.selected_from_account
            and self.selected_to_account
            and is_target_ready
        )

        self.confirm_btn.row = current_row
        self.confirm_btn.disabled = not is_ready
        self.add_item(self.confirm_btn)

        # Cross-currency Target Amount Button
        if self.selected_to_account and currencies_differ:
            to_curr = self.get_account_currency(self.selected_to_account)
            if self.target_amount is None:
                self.target_amount_btn.label = f"💱 Set Target Amount ({to_curr})"
                self.target_amount_btn.style = discord.ButtonStyle.primary
            else:
                self.target_amount_btn.label = f"💱 Target: {format_currency_amount(self.target_amount, to_curr)}"
                self.target_amount_btn.style = discord.ButtonStyle.secondary
            self.target_amount_btn.row = current_row
            self.add_item(self.target_amount_btn)

        self.date_btn.row = current_row
        self.date_btn.label = self._format_date_label()
        self.add_item(self.date_btn)

        if self.selected_category or self.selected_from_account or self.selected_to_account:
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

        from_curr = self.get_account_currency(self.selected_from_account)
        to_curr = self.get_account_currency(self.selected_to_account)
        currencies_differ = self.are_currencies_different()

        if status == "confirmed":
            color = discord.Color.green()
            title = "✅ Transfer Logged to Excel"
        elif status == "saving":
            color = discord.Color.gold()
            title = "⏳ Saving Transfer to Excel..."
        elif status == "error":
            color = discord.Color.red()
            title = "❌ Error Saving to Excel"
        elif status == "cancelled":
            color = discord.Color.dark_grey()
            title = "❌ Transfer Cancelled"
        else:
            color = discord.Color.teal()
            title = "🔄 Log New Transfer"

        embed = discord.Embed(
            title=title,
            color=color,
            timestamp=get_current_datetime(),
        )

        # Amount from source, with its currency code only once a source is chosen
        from_code_display = f" ({from_curr})" if from_curr else ""
        embed.add_field(
            name="Source Amount",
            value=f"{format_currency_amount(self.amount, from_curr)}{from_code_display}",
            inline=True,
        )
        embed.add_field(name="Description", value=self.description, inline=True)
        embed.add_field(name="Type", value="Transfer", inline=True)

        if self.selected_category:
            cat_display = f"**{self.selected_category}**"
            if self.category_is_suggested:
                cat_display += " *(suggested)*"
        else:
            cat_display = "*Please select below*"
        from_display = f"**{self.selected_from_account}** ({from_curr})" if self.selected_from_account else "*Please select below*"

        if self.selected_to_account:
            to_display = f"**{self.selected_to_account}** ({to_curr})"
        elif self.selected_from_account:
            to_display = "*Please select below*"
        else:
            to_display = "*Select source account first*"

        embed.add_field(name="Category", value=cat_display, inline=True)
        embed.add_field(name="From Account", value=from_display, inline=True)
        embed.add_field(name="To Account", value=to_display, inline=True)

        # Cross-Currency Target Amount & Rate field
        if currencies_differ and self.selected_to_account:
            if self.target_amount is not None:
                rate = (self.target_amount / self.amount) if self.amount else 0
                tgt_display = (
                    f"**{format_currency_amount(self.target_amount, to_curr)}** ({to_curr})\n"
                    f"*(1 {from_curr} ≈ {rate:,.4f} {to_curr})*"
                )
            else:
                tgt_display = f"⚠️ **Required**: Click '**Set Target Amount ({to_curr})**' below"

            embed.add_field(
                name=f"Target Amount ({to_curr})",
                value=tgt_display,
                inline=True,
            )

        embed.add_field(name="Date", value=date_display, inline=True)

        if status == "pending":
            if not self.selected_category and not self.selected_from_account:
                embed.set_footer(text="Select Category and Source Account (Transfer From).")
            elif not self.selected_from_account:
                embed.set_footer(text="Select Source Account (Transfer From).")
            elif not self.selected_to_account:
                embed.set_footer(text="Select Destination Account (Transfer To).")
            elif not self.selected_category:
                embed.set_footer(text="Select Transfer Category.")
            elif currencies_differ and self.target_amount is None:
                embed.set_footer(text=f"💱 Cross-currency transfer ({from_curr} → {to_curr})! Click 'Set Target Amount ({to_curr})' to continue.")
            else:
                embed.set_footer(text="Ready! Click 'Confirm Transfer' to insert into Excel.")
            if self.category_is_suggested:
                embed.set_footer(text=f"{embed.footer.text} Category suggested from your history.")
        elif status == "saving":
            embed.set_footer(text="Inserting into Excel at correct chronological position...")
        elif status == "confirmed":
            if currencies_differ and self.target_amount is not None:
                embed.set_footer(text=f"Logged: {format_currency_amount(self.amount, from_curr)} → {format_currency_amount(self.target_amount, to_curr)} on {self.selected_date}")
            else:
                embed.set_footer(text=f"Logged into Excel Transactions table on {self.selected_date}")
        elif status == "error":
            embed.set_footer(text=self.error_message or "Failed to record transaction.")

        return embed

    async def _open_target_amount_modal(self, interaction: discord.Interaction):
        to_curr = self.get_account_currency(self.selected_to_account)
        modal = TargetAmountModal(
            to_currency=to_curr,
            to_account=self.selected_to_account or "Destination",
            current_val=self.target_amount,
            on_amount_set=self._handle_target_amount_set,
        )
        await interaction.response.send_modal(modal)

    async def _handle_target_amount_set(self, interaction: discord.Interaction, target_val: float):
        self.target_amount = target_val
        self.rebuild_items()
        await interaction.response.edit_message(embed=self.build_embed(status="pending"), view=self)

    async def _open_date_modal(self, interaction: discord.Interaction):
        modal = TransferDateModal(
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
        self.selected_from_account = None
        self.selected_to_account = None
        self.target_amount = None
        self.rebuild_items()
        await interaction.response.edit_message(embed=self.build_embed(status="pending"), view=self)

    async def _confirm_callback(self, interaction: discord.Interaction):
        # Removing the components makes a second click impossible and keeps the
        # channel history free of dead buttons once the row is no longer actionable.
        await interaction.response.edit_message(embed=self.build_embed(status="saving"), view=None)

        effective_target = self.target_amount if self.target_amount is not None else self.amount

        if self.on_confirm_callback:
            try:
                await self.on_confirm_callback(
                    date=self.selected_date,
                    description=self.description,
                    category=self.selected_category,
                    from_account=self.selected_from_account,
                    to_account=self.selected_to_account,
                    amount=self.amount,
                    target_amount=effective_target,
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

from datetime import datetime
from typing import Callable, List, Optional
import discord

from services.excel_service import parse_date_input


class TransferDateModal(discord.ui.Modal, title="Change Transfer Date"):
    date_input = discord.ui.TextInput(
        label="Transfer Date",
        placeholder="YYYY-MM-DD (e.g. 2026-10-20), or 'yesterday'",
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
                "Please use `YYYY-MM-DD` (e.g. `2026-10-18`), `DD/MM/YYYY`, or keywords like `yesterday`, `2d`.",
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
        view.rebuild_items()
        await interaction.response.edit_message(embed=view.build_embed(), view=view)


class TransferAccountSelect(discord.ui.Select):
    def __init__(self, accounts: List[str], placeholder: str, is_from: bool = True):
        options = [
            discord.SelectOption(label=acc, value=acc)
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
        date_str: Optional[str] = None,
        on_confirm_callback: Optional[Callable] = None,
        timeout: float = 300.0,
    ):
        super().__init__(timeout=timeout)
        self.author = author
        self.description = description
        self.amount = amount
        self.categories = categories
        self.accounts = accounts
        self.on_confirm_callback = on_confirm_callback

        self.selected_date: str = date_str or datetime.now().strftime("%Y-%m-%d")
        self.selected_category: Optional[str] = None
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
        today_str = datetime.now().strftime("%Y-%m-%d")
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
          4. Action Buttons (Confirm, Date, Change Dropdowns, Cancel)
        Guarantees total action rows never exceed Discord's 5-row limit.
        """
        self.clear_items()
        current_row = 0

        # 1. Category Select
        if not self.selected_category:
            self.category_select.row = current_row
            self.add_item(self.category_select)
            current_row += 1

        # 2. From Account Select
        if not self.selected_from_account:
            if len(self.accounts) <= 25:
                sel = TransferAccountSelect(
                    self.accounts,
                    placeholder="Select Source Account (Transfer From)...",
                    is_from=True,
                )
                sel.row = current_row
                self.add_item(sel)
                current_row += 1
            else:
                split_idx = (len(self.accounts) + 1) // 2
                p1 = self.accounts[:split_idx]
                p2 = self.accounts[split_idx:]
                sel1 = TransferAccountSelect(p1, f"Transfer From (1 - {len(p1)})...", is_from=True)
                sel1.row = current_row
                self.add_item(sel1)
                current_row += 1

                sel2 = TransferAccountSelect(p2, f"Transfer From ({len(p1)+1} - {len(self.accounts)})...", is_from=True)
                sel2.row = current_row
                self.add_item(sel2)
                current_row += 1

        # 3. To Account Select (only after From Account is chosen)
        elif not self.selected_to_account:
            # Filter out the source account so you can't transfer to the same account
            to_candidates = [a for a in self.accounts if a != self.selected_from_account]
            if len(to_candidates) <= 25:
                sel = TransferAccountSelect(
                    to_candidates,
                    placeholder="Select Destination Account (Transfer To)...",
                    is_from=False,
                )
                sel.row = current_row
                self.add_item(sel)
                current_row += 1
            else:
                split_idx = (len(to_candidates) + 1) // 2
                p1 = to_candidates[:split_idx]
                p2 = to_candidates[split_idx:]
                sel1 = TransferAccountSelect(p1, f"Transfer To (1 - {len(p1)})...", is_from=False)
                sel1.row = current_row
                self.add_item(sel1)
                current_row += 1

                sel2 = TransferAccountSelect(p2, f"Transfer To ({len(p1)+1} - {len(to_candidates)})...", is_from=False)
                sel2.row = current_row
                self.add_item(sel2)
                current_row += 1

        # 4. Action Buttons row
        is_ready = bool(self.selected_category and self.selected_from_account and self.selected_to_account)
        self.confirm_btn.row = current_row
        self.confirm_btn.disabled = not is_ready
        self.add_item(self.confirm_btn)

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
        today_str = datetime.now().strftime("%Y-%m-%d")
        date_display = (
            f"**{self.selected_date}** *(Today)*"
            if self.selected_date == today_str
            else f"**{self.selected_date}** *(Custom/Past)*"
        )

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
            timestamp=datetime.now(),
        )

        embed.add_field(name="Amount", value=f"${self.amount:,.2f}", inline=True)
        embed.add_field(name="Description", value=self.description, inline=True)
        embed.add_field(name="Type", value="Transfer", inline=True)

        cat_display = f"**{self.selected_category}**" if self.selected_category else "*Please select below*"
        from_display = f"**{self.selected_from_account}**" if self.selected_from_account else "*Please select below*"

        if self.selected_to_account:
            to_display = f"**{self.selected_to_account}**"
        elif self.selected_from_account:
            to_display = "*Please select below*"
        else:
            to_display = "*Select source account first*"

        embed.add_field(name="Category", value=cat_display, inline=True)
        embed.add_field(name="From Account", value=from_display, inline=True)
        embed.add_field(name="To Account", value=to_display, inline=True)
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
            else:
                embed.set_footer(text="Ready! Click 'Confirm Transfer' to insert into Excel.")
        elif status == "saving":
            embed.set_footer(text="Inserting into Excel at correct chronological position...")
        elif status == "confirmed":
            embed.set_footer(text=f"Logged into Excel Transactions table on {self.selected_date}")
        elif status == "error":
            embed.set_footer(text=self.error_message or "Failed to record transaction.")

        return embed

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
        self.selected_from_account = None
        self.selected_to_account = None
        self.rebuild_items()
        await interaction.response.edit_message(embed=self.build_embed(status="pending"), view=self)

    async def _confirm_callback(self, interaction: discord.Interaction):
        for item in self.children:
            if isinstance(item, (discord.ui.Select, discord.ui.Button)):
                item.disabled = True

        await interaction.response.edit_message(embed=self.build_embed(status="saving"), view=self)

        if self.on_confirm_callback:
            try:
                await self.on_confirm_callback(
                    date=self.selected_date,
                    description=self.description,
                    category=self.selected_category,
                    from_account=self.selected_from_account,
                    to_account=self.selected_to_account,
                    amount=self.amount,
                )
                await interaction.edit_original_response(embed=self.build_embed(status="confirmed"), view=self)
            except Exception as e:
                self.error_message = str(e)
                await interaction.edit_original_response(embed=self.build_embed(status="error"), view=self)
        else:
            await interaction.edit_original_response(embed=self.build_embed(status="confirmed"), view=self)

        self.stop()

    async def _cancel_callback(self, interaction: discord.Interaction):
        for item in self.children:
            if isinstance(item, (discord.ui.Select, discord.ui.Button)):
                item.disabled = True

        embed = self.build_embed(status="cancelled")
        await interaction.response.edit_message(embed=embed, view=self)
        self.stop()

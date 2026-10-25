from datetime import datetime
from typing import Callable, List, Optional
import discord


class CategorySelect(discord.ui.Select):
    def __init__(self, categories: List[str]):
        options = [
            discord.SelectOption(label=cat, value=cat)
            for cat in categories[:25]
        ]
        super().__init__(
            placeholder="Select Expense Category...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        view: ExpenseView = self.view  # type: ignore
        view.selected_category = self.values[0]
        view.rebuild_items()
        await interaction.response.edit_message(embed=view.build_embed(), view=view)


class AccountSelect(discord.ui.Select):
    def __init__(self, accounts: List[str], placeholder: str = "Select Account (Paid From)..."):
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

    async def callback(self, interaction: discord.Interaction):
        view: ExpenseView = self.view  # type: ignore
        view.selected_account = self.values[0]
        view.rebuild_items()
        await interaction.response.edit_message(embed=view.build_embed(), view=view)


class ExpenseView(discord.ui.View):
    def __init__(
        self,
        author: discord.User | discord.Member,
        description: str,
        amount: float,
        categories: List[str],
        accounts: List[str],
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

        self.selected_category: Optional[str] = None
        self.selected_account: Optional[str] = None
        self.error_message: Optional[str] = None

        # Create components
        self.category_select = CategorySelect(categories)

        if len(accounts) <= 25:
            self.account_select = AccountSelect(accounts, "Select Account (Paid From)...")
            self.acc_select_1 = None
            self.acc_select_2 = None
        else:
            split_idx = (len(accounts) + 1) // 2
            part1 = accounts[:split_idx]
            part2 = accounts[split_idx:]
            self.account_select = None
            self.acc_select_1 = AccountSelect(part1, f"Select Account (1 - {len(part1)})...")
            self.acc_select_2 = AccountSelect(part2, f"Select Account ({len(part1)+1} - {len(accounts)})...")

        # Buttons
        self.confirm_btn = discord.ui.Button(
            label="Confirm Expense",
            style=discord.ButtonStyle.success,
            disabled=True,
        )
        self.confirm_btn.callback = self._confirm_callback

        self.reset_btn = discord.ui.Button(
            label="Change Selection",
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

    def rebuild_items(self):
        """
        Dynamically rebuilds the view components.
        When a dropdown is selected, it is removed from the view.
        """
        self.clear_items()
        current_row = 0

        # Only display category select if not yet chosen
        if not self.selected_category:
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

        # Show 'Change Selection' button if at least one choice was made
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
        if status == "confirmed":
            color = discord.Color.green()
            title = "✅ Expense Logged to Excel"
        elif status == "saving":
            color = discord.Color.gold()
            title = "⏳ Saving Expense to Excel..."
        elif status == "error":
            color = discord.Color.red()
            title = "❌ Error Saving to Excel"
        elif status == "cancelled":
            color = discord.Color.dark_grey()
            title = "❌ Expense Cancelled"
        else:
            color = discord.Color.blurple()
            title = "📝 Log New Expense"

        embed = discord.Embed(
            title=title,
            color=color,
            timestamp=datetime.now(),
        )

        embed.add_field(name="Amount", value=f"${self.amount:,.2f}", inline=True)
        embed.add_field(name="Description", value=self.description, inline=True)
        embed.add_field(name="Type", value="Expense", inline=True)

        cat_display = f"**{self.selected_category}**" if self.selected_category else "*Please select below*"
        acc_display = f"**{self.selected_account}**" if self.selected_account else "*Please select below*"

        embed.add_field(name="Category", value=cat_display, inline=True)
        embed.add_field(name="Paid From (Account)", value=acc_display, inline=True)
        embed.add_field(name="Date", value=datetime.now().strftime("%Y-%m-%d"), inline=True)

        if status == "pending":
            if not self.selected_category or not self.selected_account:
                embed.set_footer(text="Select Category and Account, then click Confirm.")
            else:
                embed.set_footer(text="Ready! Click 'Confirm Expense' to write to Excel.")
        elif status == "saving":
            embed.set_footer(text="Connecting to Microsoft 365...")
        elif status == "confirmed":
            embed.set_footer(text="Synced to Office 365 Excel sheet")
        elif status == "error":
            embed.set_footer(text=self.error_message or "Failed to record transaction.")

        return embed

    async def _reset_callback(self, interaction: discord.Interaction):
        """Allows resetting selections to bring back the dropdowns."""
        self.selected_category = None
        self.selected_account = None
        self.rebuild_items()
        await interaction.response.edit_message(embed=self.build_embed(status="pending"), view=self)

    async def _confirm_callback(self, interaction: discord.Interaction):
        for item in self.children:
            if isinstance(item, (discord.ui.Select, discord.ui.Button)):
                item.disabled = True

        await interaction.response.edit_message(embed=self.build_embed(status="saving"), view=self)

        if self.on_confirm_callback:
            try:
                date_str = datetime.now().strftime("%Y-%m-%d")
                await self.on_confirm_callback(
                    date=date_str,
                    description=self.description,
                    category=self.selected_category,
                    account=self.selected_account,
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

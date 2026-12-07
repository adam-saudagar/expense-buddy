"""
One account dropdown per side of a transaction form.

Discord allows 25 options in a select and 5 action rows per message, and a select owns
a whole row, so the account list cannot be split across several selects without pushing
the form past the row cap. This picker keeps everything in one row: the recent accounts
come first, and the rest hides behind a sentinel option that pages the same select.
"""

from typing import Callable, Dict, List, Optional

import discord

# Sentinel option values. The prefix keeps them out of the account namespace, so a real
# account can never collide with a paging entry.
OTHER_ACCOUNTS = "__other_accounts__"
MORE_ACCOUNTS = "__more_accounts__"
RECENT_ACCOUNTS = "__recent_accounts__"
NO_ACCOUNTS = "__no_accounts__"

# Discord's hard limit for one select.
MAX_OPTIONS = 25


class AccountPicker(discord.ui.Select):
    """
    Input: the full account list, the recently used accounts, the currency map, a
    placeholder for the recent view, the side's getter/setter, and optionally the
    accounts to leave out (the chosen source account, for a transfer destination).
    Output: one select that never leaves the message. Its options are the recent
    accounts plus an "Other Accounts…" sentinel; choosing a sentinel pages this same
    select, and the side's current value is always marked default so the box shows it.
    """

    def __init__(
        self,
        accounts: List[str],
        recent_accounts: List[str],
        get_selected: Callable[[], Optional[str]],
        set_selected: Callable[[str], None],
        account_currencies: Optional[Dict[str, str]] = None,
        placeholder: str = "Select Account...",
        excluded: Optional[Callable[[], Optional[str]]] = None,
    ):
        self.accounts = accounts
        self.recent_accounts = recent_accounts
        self.account_currencies = account_currencies or {}
        self.get_selected = get_selected
        self.set_selected = set_selected
        self.excluded = excluded
        self.recent_placeholder = placeholder
        self.mode = "recent"
        self.page = 0

        options = self._build_options()
        if not options:
            options = [self._empty_option()]
        super().__init__(
            placeholder=self._placeholder(),
            min_values=1,
            max_values=1,
            options=options,
            disabled=not self._options_available(),
        )

    # ---- account lists -------------------------------------------------------

    def _eligible(self) -> List[str]:
        """Input: none. Output: the accounts this side may offer, minus the excluded one."""
        skip = (self.excluded() or "").strip().lower() if self.excluded else ""
        return [acc for acc in self.accounts if not skip or acc.strip().lower() != skip]

    def _recent(self) -> List[str]:
        """Input: none. Output: eligible accounts in recently-used order, canonical casing."""
        lookup = {acc.strip().lower(): acc for acc in self._eligible()}
        recents: List[str] = []
        for name in self.recent_accounts:
            canonical = lookup.get(name.strip().lower())
            if canonical and canonical not in recents:
                recents.append(canonical)
        return recents

    def _others(self) -> List[str]:
        """Input: none. Output: eligible accounts that are not in the recent list."""
        recent = {acc.lower() for acc in self._recent()}
        return [acc for acc in self._eligible() if acc.lower() not in recent]

    # ---- option building -----------------------------------------------------

    def _account_option(self, account: str) -> discord.SelectOption:
        """Input: an account name. Output: its option, marked default when it is the pick."""
        currency = self.account_currencies.get(account)
        return discord.SelectOption(
            label=account[:100],
            value=account,
            description=f"Currency: {currency}" if currency else None,
            default=account == self.get_selected(),
        )

    def _empty_option(self) -> discord.SelectOption:
        """Input: none. Output: the single option a select shows when it has nothing to offer."""
        return discord.SelectOption(
            label="No accounts available",
            value=NO_ACCOUNTS,
            description="Pick a different source account first" if self.excluded else None,
        )

    def _page(self) -> tuple[List[str], int, bool]:
        """
        Input: none.
        Output: the accounts on the current others page, the page count, and whether a
        "More Accounts…" sentinel is needed. The page leaves room for that sentinel and
        for the "Recent Accounts" one.
        """
        others = self._others()
        # Slots go to the accounts, then to "⚡ Recent Accounts", then to "📂 More Accounts…".
        page_size = MAX_OPTIONS - (1 if self._recent() else 0)
        page_count = max(1, -(-len(others) // page_size))
        if page_count > 1:
            page_size -= 1
            page_count = max(1, -(-len(others) // page_size))
        return others[self.page * page_size:self.page * page_size + page_size], page_count, page_count > 1

    def _build_options(self) -> List[discord.SelectOption]:
        """Input: none. Output: the options for the current mode and page, capped at 25."""
        selected = self.get_selected()
        if self.mode == "recent" and self._recent():
            options = [self._account_option(acc) for acc in self._recent()[: self._recent_limit()]]
            if self._others():
                options.append(discord.SelectOption(label="📂 Other Accounts…", value=OTHER_ACCOUNTS))
        else:
            page_accounts, page_count, has_more = self._page()
            options = [self._account_option(acc) for acc in page_accounts]
            if has_more:
                options.append(discord.SelectOption(label="📂 More Accounts…", value=MORE_ACCOUNTS))
            if self._recent():
                options.append(discord.SelectOption(label="⚡ Recent Accounts", value=RECENT_ACCOUNTS))

        # A value that is not on this page is pinned on top, so a selection never vanishes.
        if selected and not any(option.value == selected for option in options):
            options.insert(0, self._account_option(selected))
        return options[:MAX_OPTIONS]

    def _recent_limit(self) -> int:
        """Input: none. Output: how many recent accounts fit beside the "Other" sentinel."""
        return MAX_OPTIONS - 1 if self._others() else MAX_OPTIONS

    def _options_available(self) -> bool:
        """Input: none. Output: whether any account can be offered at all."""
        return bool(self._eligible())

    def _placeholder(self) -> str:
        """Input: none. Output: the text shown while nothing is picked."""
        return self.recent_placeholder if self.mode == "recent" else "📂 Other Accounts…"

    # ---- state ---------------------------------------------------------------

    def refresh(self) -> None:
        """
        Input: none.
        Output: none; re-reads the account lists and rebuilds the options, marking the
        current value as default. Called by the view before the select is re-added.
        """
        self.page = min(self.page, max(0, self._page()[1] - 1))
        if self.mode == "others" and not self._others():
            self.mode = "recent"
        self.options = self._build_options() or [self._empty_option()]
        self.placeholder = self._placeholder()
        self.disabled = not self._options_available()

    def reset(self) -> None:
        """Input: none. Output: none; returns to the first page, recent list first."""
        self.mode = "recent"
        self.page = 0
        self.refresh()

    async def callback(self, interaction: discord.Interaction):
        """Input: the Discord interaction carrying the chosen option value. Output: none;
        pages the list on a sentinel, otherwise hands the account to the view."""
        value = self.values[0]
        if value == OTHER_ACCOUNTS:
            self.mode, self.page = "others", 0
        elif value == MORE_ACCOUNTS:
            page_count = self._page()[1]
            self.page = (self.page + 1) % page_count
        elif value == RECENT_ACCOUNTS:
            self.mode, self.page = "recent", 0
        elif value != NO_ACCOUNTS:
            self.set_selected(value)

        self.view.rebuild_items()  # type: ignore[attr-defined]
        await interaction.response.edit_message(embed=self.view.build_embed(), view=self.view)  # type: ignore[attr-defined]

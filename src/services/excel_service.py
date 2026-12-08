import logging
import time
from datetime import datetime
from typing import Any, Dict, Final, List, Optional, Tuple

from rapidfuzz import fuzz

from src.core import config
from src.core.money import is_zero, parse_balance
from src.core.utils import clean_onedrive_path, parse_serial_date
from src.models.account import Account, AccountKind
from src.models.columns import ACCOUNTS, DESCRIPTION_ALIASES
from src.models.rows import cell, text
from src.models.perspective import Perspective, TransactionView
from src.models.transaction import Transaction, TransactionKind

# A past description suggests a category once WRatio clears this score. Below it the
# pairs are visibly unrelated ("uber" vs "supermarket" = 67.5, "cash" vs "car wash" = 77).
_DESCRIPTION_MATCH_THRESHOLD: Final[int] = 85

# Three letters are not specific enough to separate "car" from "carpet" (WRatio 90).
_MIN_SUGGESTION_LENGTH: Final[int] = 4

_CATEGORY_TABLES: Final[dict[TransactionKind, str]] = {
    TransactionKind.EXPENSE: "ExpenseCategory",
    TransactionKind.INCOME: "IncomeCategory",
    TransactionKind.TRANSFER: "TransferCategory",
}
from src.services.graph_client import GraphClient
from src.services.msal_auth import MsalAuthManager

logger = logging.getLogger("expense-buddy.excel")


class ExcelService:
    """
    High-level service interface for managing Office 365 Excel workbook operations,
    caching categories/accounts, and inserting formatted transactions.
    """

    def __init__(
        self,
        client_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
        file_path: Optional[str] = None,
    ):
        self.auth_manager = MsalAuthManager(client_id=client_id, tenant_id=tenant_id)
        self.file_path = clean_onedrive_path(file_path or config.EXCEL_FILE_PATH)
        self.graph = GraphClient(auth_manager=self.auth_manager, file_path=self.file_path)

        # In-memory caches for fast Discord UI & Web response
        self._categories_cache: Dict[TransactionKind, List[str]] = {}
        self._accounts_cache: Optional[List[str]] = None
        self._account_currencies_cache: Optional[Dict[str, str]] = None
        self._columns_cache: Dict[str, List[str]] = {}
        self._account_types_cache: Optional[Dict[str, str]] = None
        self._exchange_rates_cache: Optional[Dict[str, float]] = None
        self._description_aliases_cache: Optional[List[Tuple[str, str]]] = None
        self._table_rows_cache: Dict[str, Tuple[float, List[List[Any]]]] = {}

    # Delegate authentication methods to MsalAuthManager
    def is_authenticated(self) -> bool:
        return self.auth_manager.is_authenticated()

    def initiate_device_login(self) -> Dict[str, Any]:
        return self.auth_manager.initiate_device_login()

    def complete_device_login(self, flow: Dict[str, Any]) -> Dict[str, Any]:
        res = self.auth_manager.complete_device_login(flow)
        self.refresh_cache()
        return res

    def get_access_token(self, allow_interactive: bool = False) -> str:
        return self.auth_manager.get_access_token(allow_interactive=allow_interactive)

    # OneDrive & Table discovery
    def find_excel_files(self) -> List[Dict[str, str]]:
        return self.graph.find_excel_files()

    def list_tables(self) -> List[Dict[str, Any]]:
        return self.graph.list_tables()

    def get_table_columns(self, table_name: str) -> List[str]:
        if table_name in self._columns_cache:
            return self._columns_cache[table_name]
        cols = self.graph.get_table_columns(table_name)
        self._columns_cache[table_name] = cols
        return cols

    def get_table_rows(self, table_name: str, force_refresh: bool = False) -> List[List[Any]]:
        now = time.time()
        if not force_refresh and table_name in self._table_rows_cache:
            cache_time, cached_rows = self._table_rows_cache[table_name]
            if now - cache_time < 30:  # 30-second TTL
                return cached_rows

        rows = self.graph.get_table_rows(table_name)
        self._table_rows_cache[table_name] = (now, rows)
        return rows

    def get_categories(self, kind: TransactionKind, force_refresh: bool = False) -> List[str]:
        """
        Retrieves one category list from the workbook.
        Input: which kind of category (expense, income or transfer) and whether to
        bypass the in-memory cache.
        Output: category names in sheet order, de-duplicated; [] when the table cannot
        be read.
        """
        if not force_refresh and kind in self._categories_cache:
            return self._categories_cache[kind]

        table = _CATEGORY_TABLES[kind]
        try:
            rows = self.get_table_rows(table, force_refresh=force_refresh)
            categories: List[str] = []
            for row in rows:
                value = text(cell(row, 0))
                if value and value not in categories:
                    categories.append(value)
            self._categories_cache[kind] = categories
            return categories
        except Exception as e:
            logger.error("Failed to fetch %s: %s", table, e)
            return self._categories_cache.get(kind, [])

    def get_description_aliases(self, force_refresh: bool = False) -> List[Tuple[str, str]]:
        """
        Retrieves the description-to-group pairs the category drill-down merges under.
        Input: whether to bypass the in-memory cache.
        Output: (Description, Group) pairs in sheet order, skipping rows missing either
        cell and keeping the first row for a repeated Description; [] when the table is
        absent or cannot be read, which leaves the drill-down grouping by description
        alone. Rows are returned as written — normalising them is the caller's job.
        """
        if not force_refresh and self._description_aliases_cache is not None:
            return self._description_aliases_cache

        try:
            rows = self.get_table_rows("DescriptionAliases", force_refresh=force_refresh)
            aliases: List[Tuple[str, str]] = []
            seen = set()
            for row in rows:
                description = text(cell(row, DESCRIPTION_ALIASES["description"]))
                group = text(cell(row, DESCRIPTION_ALIASES["group"]))
                if not description or not group or description.lower() in seen:
                    continue
                seen.add(description.lower())
                aliases.append((description, group))
            self._description_aliases_cache = aliases
            return aliases
        except Exception as e:
            logger.error("Failed to fetch DescriptionAliases: %s", e)
            return self._description_aliases_cache or []

    @staticmethod
    def _is_settled(value: Any) -> bool:
        """
        Determines whether an account balance is effectively zero.
        Input: raw Accounts 'Current Balance' cell.
        Output: True when the balance is a readable number within MONEY_EPSILON of zero;
        an empty cell counts as zero, an unreadable cell never does.
        """
        return is_zero(parse_balance(value))

    def get_accounts(self, force_refresh: bool = False) -> List[str]:
        """
        Retrieves selectable account names from the Accounts table.
        Input: force_refresh bypasses the in-memory cache.
        Output: list of account names excluding settled (zero-balance) accounts.
        """
        if not force_refresh and self._accounts_cache:
            return self._accounts_cache

        try:
            rows = self.get_table_rows("Accounts", force_refresh=force_refresh)
            accounts = []
            currencies = {}
            for row in rows:
                if row and str(row[0]).strip():
                    if self._is_settled(row[5] if len(row) > 5 else None):
                        continue
                    val = str(row[0]).strip()
                    curr = str(row[1]).strip() if len(row) > 1 and row[1] else "EUR"
                    if val not in accounts:
                        accounts.append(val)
                    currencies[val] = curr
            self._accounts_cache = accounts
            self._account_currencies_cache = currencies
            return accounts
        except Exception as e:
            logger.error("Failed to fetch Accounts: %s", e)
            return self._accounts_cache or []

    def get_account_currencies(self, force_refresh: bool = False) -> Dict[str, str]:
        if not force_refresh and self._account_currencies_cache is not None:
            return self._account_currencies_cache

        try:
            rows = self.get_table_rows("Accounts", force_refresh=force_refresh)
            currencies = {}
            for row in rows:
                if row and str(row[0]).strip():
                    val = str(row[0]).strip()
                    curr = str(row[1]).strip() if len(row) > 1 and row[1] else "EUR"
                    currencies[val] = curr
            self._account_currencies_cache = currencies
            return currencies
        except Exception as e:
            logger.error("Failed to fetch account currencies: %s", e)
            return self._account_currencies_cache or {}

    def get_exchange_rates(self, force_refresh: bool = False) -> Dict[str, float]:
        """
        Retrieves exchange rates from the Currency table.
        Rates are relative to base currency EUR (EUR = 1.0).
        To convert an amount in currency C to EUR: amount / rate.
        """
        if not force_refresh and self._exchange_rates_cache is not None:
            return self._exchange_rates_cache

        rates = {"EUR": 1.0}
        try:
            rows = self.get_table_rows("Currency", force_refresh=force_refresh)
            for row in rows:
                if row and len(row) >= 2 and str(row[0]).strip():
                    curr = str(row[0]).strip().upper()
                    try:
                        rate = float(row[1]) if row[1] else 1.0
                        if rate > 0:
                            rates[curr] = rate
                    except (ValueError, TypeError):
                        pass
            self._exchange_rates_cache = rates
            return rates
        except Exception as e:
            logger.error("Failed to fetch Currency exchange rates: %s", e)
            return self._exchange_rates_cache or rates

    def get_recent_accounts(
        self,
        limit: int = 10,
        transaction_type: Optional[str] = None,
        force_refresh: bool = False,
    ) -> List[str]:
        """
        Retrieves the most recently used accounts from the Transactions table,
        optionally filtered by transaction_type ("Expense", "Income", "Transfer").
        Preserves canonical casing from the Accounts table and avoids duplicates.
        """
        try:
            accounts = self.get_accounts(force_refresh=force_refresh)
            account_map = {acc.strip().lower(): acc for acc in accounts}
            rows = self.get_table_rows("Transactions", force_refresh=force_refresh)

            recent_accounts: List[str] = []
            seen = set()

            clean_type = transaction_type.strip().lower() if transaction_type else None

            # Scan transactions in reverse chronological order (newest first)
            for r in reversed(rows):
                if not r or len(r) < 6:
                    continue

                row_type = str(r[2]).strip().lower() if r[2] else ""
                if clean_type and row_type != clean_type:
                    continue

                from_acc = str(r[4]).strip() if len(r) > 4 and r[4] else ""
                to_acc = str(r[5]).strip() if len(r) > 5 and r[5] else ""

                if clean_type == "expense":
                    candidates = [from_acc]
                elif clean_type == "income":
                    candidates = [to_acc]
                else:
                    candidates = [from_acc, to_acc]

                for c in candidates:
                    if c and c != "-" and c.lower() in account_map:
                        canonical = account_map[c.lower()]
                        if canonical not in seen:
                            seen.add(canonical)
                            recent_accounts.append(canonical)
                            if len(recent_accounts) >= limit:
                                return recent_accounts

            return recent_accounts
        except Exception as e:
            logger.error("Failed to fetch recent accounts: %s", e)
            return []

    def get_suggested_category(
        self,
        description: str,
        kind: TransactionKind,
        force_refresh: bool = False,
    ) -> Optional[str]:
        """
        Input: the description the user just typed and the kind of transaction being
        logged; force_refresh bypasses the 30 s Transactions cache.
        Output: the category of the closest past row of that kind whose description
        scores at least _DESCRIPTION_MATCH_THRESHOLD on rapidfuzz WRatio, the newest row
        winning an equal score; None when the description is shorter than
        _MIN_SUGGESTION_LENGTH, nothing comes close, or the table cannot be read.
        """
        typed = " ".join(description.lower().split())
        if len(typed) < _MIN_SUGGESTION_LENGTH:
            return None

        try:
            best_score = 0.0
            best_category: Optional[str] = None
            seen: set[str] = set()

            # Newest first, so the first row carrying a description is its latest use and
            # an equal score keeps the more recent decision.
            for values in reversed(self.get_table_rows("Transactions", force_refresh=force_refresh)):
                tx = Transaction.from_row(values)
                if tx is None or tx.kind is not kind:
                    continue

                candidate = " ".join(tx.description.lower().split())
                if not candidate or candidate in seen:
                    continue
                seen.add(candidate)

                score = fuzz.WRatio(typed, candidate)
                if score >= _DESCRIPTION_MATCH_THRESHOLD and score > best_score:
                    best_score = score
                    best_category = tx.category

            return best_category
        except Exception as e:
            # A suggestion must never fail the command that asked for it.
            logger.error("Failed to match a past description for a category: %s", e)
            return None

    def get_viewers(self, force_refresh: bool = False) -> List[Dict[str, str]]:
        try:
            rows = self.get_table_rows("Viewers", force_refresh=force_refresh)
            viewers = []
            for row in rows:
                if row and len(row) >= 2 and str(row[0]).strip():
                    viewers.append({
                        "username": str(row[0]).strip(),
                        "password": str(row[1]).strip(),
                    })
            return viewers
        except Exception as e:
            logger.error("Failed to fetch Viewers table: %s", e)
            return []

    def authenticate_viewer(self, username: str, password: str) -> Optional[str]:
        clean_user = username.strip().lower()
        clean_pass = password.strip()
        viewers = self.get_viewers(force_refresh=True)
        for v in viewers:
            if v["username"].lower() == clean_user and v["password"] == clean_pass:
                return v["username"]
        return None

    def get_account_types(self, force_refresh: bool = False) -> Dict[str, str]:
        if not force_refresh and self._account_types_cache is not None:
            return self._account_types_cache

        # Table names are f"{col}Table" against the live workbook. "Recievable" is the
        # workbook's actual spelling (not a typo) — correcting it breaks classification.
        column_to_account_type = {
            "Current": "current",
            "Recievable": "recievable",
            "Payable": "payable",
            "Saving": "saving",
        }

        account_types: Dict[str, str] = {}
        try:
            for col, t in column_to_account_type.items():
                rows = self.get_table_rows(f"{col}Table", force_refresh=force_refresh)
                for r in rows:
                    if r and str(r[0]).strip():
                        account_types[str(r[0]).strip().lower()] = t
            self._account_types_cache = account_types
            return account_types
        except Exception as e:
            logger.error("Failed to fetch account types: %s", e)
            return self._account_types_cache or {}
    def get_viewer_accounts(self, username: str, force_refresh: bool = False) -> List[Account]:
        """
        Retrieves the accounts this viewer is allowed to see.
        Input: the session username and whether to bypass the row cache.
        Output: Account objects; the admin sees every account, a viewer only the rows
        whose Viewer column names them. No display state — see Perspective.account_view.
        """
        clean_user = (username or "").strip().lower()
        is_admin = clean_user == "admin"
        account_types = self.get_account_types(force_refresh=force_refresh)

        try:
            accounts: List[Account] = []
            for row in self.get_table_rows("Accounts", force_refresh=force_refresh):
                viewer_field = text(cell(row, ACCOUNTS["viewer"])).lower()
                if not (is_admin or viewer_field == clean_user):
                    continue

                name = text(cell(row, ACCOUNTS["name"]))
                kind_value = account_types.get(name.lower(), AccountKind.CURRENT.value)
                account = Account.from_row(row, AccountKind(kind_value))
                if account is not None:
                    accounts.append(account)
            return accounts
        except Exception as e:
            logger.error("Failed to fetch viewer accounts for %s: %s", username, e)
            return []

    def get_viewer_transactions(
        self,
        account_names: List[str],
        is_admin: bool = False,
        force_refresh: bool = False,
    ) -> List[TransactionView]:
        """
        Retrieves the transactions touching any of the given accounts.
        Input: account names this viewer may see, whether they are the admin, and
        whether to bypass the row cache.
        Output: TransactionView rows newest-first, with hidden sides masked, direction
        and label resolved for this perspective, and amounts converted to EUR.
        """
        acc_set = {a.strip().lower() for a in account_names}
        perspective = Perspective.ADMIN if is_admin else Perspective.VIEWER

        try:
            account_currency_map: Dict[str, str] = {}
            for row in self.get_table_rows("Accounts", force_refresh=force_refresh):
                name = str(row[ACCOUNTS["name"]]).strip().lower() if row else ""
                if name:
                    currency = row[ACCOUNTS["currency"]] if len(row) > ACCOUNTS["currency"] else None
                    account_currency_map[name] = str(currency).strip() if currency else "EUR"

            kinds = {
                name: AccountKind(value)
                for name, value in self.get_account_types(force_refresh=force_refresh).items()
            }
            rates = self.get_exchange_rates(force_refresh=force_refresh)

            views: List[TransactionView] = []
            for values in self.get_table_rows("Transactions", force_refresh=force_refresh):
                tx = Transaction.from_row(values)
                if tx is None:
                    logger.warning("Skipping Transactions row with no readable date")
                    continue

                is_from = tx.from_account.lower() in acc_set
                is_to = tx.to_account.lower() in acc_set
                if not (is_from or is_to):
                    continue

                # The currency of the account this viewer paid from or was paid into.
                currency_account = tx.from_account if (not is_to or is_from) else tx.to_account
                currency = account_currency_map.get(currency_account.lower(), "EUR")
                views.append(perspective.view(tx, kinds, is_from, is_to, currency, rates))

            views.reverse()
            return views
        except Exception as e:
            logger.error("Failed to fetch viewer transactions: %s", e)
            return []

    def refresh_cache(self):
        """Forces refreshing category, account, currency, exchange-rate and description-alias caches from the live workbook.

        Input: none.
        Output: none (mutates caches in place).

        Deliberately does not clear _account_types_cache or _columns_cache: editing the
        classification tables or table columns in Excel needs a process restart to show up.
        """
        self._table_rows_cache.clear()
        for kind in TransactionKind:
            self.get_categories(kind, force_refresh=True)
        self.get_accounts(force_refresh=True)
        self.get_account_currencies(force_refresh=True)
        self.get_exchange_rates(force_refresh=True)
        self.get_description_aliases(force_refresh=True)

    def _insert_transaction_row(
        self,
        row_values: List[Any],
        serial_date: int,
        dt: datetime,
        log_type: str = "transaction",
    ) -> Dict[str, Any]:
        try:
            columns = self.get_table_columns("Transactions")
            total_cols = len(columns)
        except Exception:
            total_cols = 22

        if len(row_values) < total_cols:
            row_values.extend([None] * (total_cols - len(row_values)))

        rows = self.get_table_rows("Transactions")
        insert_index: Optional[int] = None
        for i in range(len(rows) - 1, -1, -1):
            s = rows[i][0] if rows[i] else None
            if isinstance(s, (int, float)) and 30000 <= s <= 75000:
                if s <= serial_date:
                    insert_index = i + 1
                    break

        date_human = dt.strftime("%Y-%m-%d")
        if insert_index is not None and insert_index < len(rows):
            logger.info(
                "Inserting %s row for %s (serial %d) at chronological table index %d",
                log_type, date_human, serial_date, insert_index
            )
            res = self.graph.add_table_row("Transactions", row_values, index=insert_index)
        else:
            logger.info(
                "Appending %s row for %s (serial %d) at end of Transactions table",
                log_type, date_human, serial_date
            )
            res = self.graph.add_table_row("Transactions", row_values)

        self._table_rows_cache.pop("Transactions", None)
        return res

    def add_expense_transaction(
        self,
        date_str: str,
        description: str,
        category: str,
        account: str,
        amount: float,
    ) -> Dict[str, Any]:
        serial_date, dt = parse_serial_date(date_str)
        row_values: List[Any] = [
            serial_date,
            description,
            "Expense",
            category,
            account,
            "-",
            amount,
            amount,
        ]
        return self._insert_transaction_row(row_values, serial_date, dt, log_type="expense")

    def add_income_transaction(
        self,
        date_str: str,
        description: str,
        category: str,
        to_account: str,
        amount: float,
        from_source: str = "-",
        target_amount: Optional[float] = None,
    ) -> Dict[str, Any]:
        serial_date, dt = parse_serial_date(date_str)
        tgt_amt = target_amount if target_amount is not None else amount
        row_values: List[Any] = [
            serial_date,
            description,
            "Income",
            category,
            from_source,
            to_account,
            amount,
            tgt_amt,
        ]
        return self._insert_transaction_row(row_values, serial_date, dt, log_type="income")

    def add_transfer_transaction(
        self,
        date_str: str,
        description: str,
        category: str,
        from_account: str,
        to_account: str,
        amount: float,
        target_amount: Optional[float] = None,
    ) -> Dict[str, Any]:
        serial_date, dt = parse_serial_date(date_str)
        tgt_amt = target_amount if target_amount is not None else amount
        row_values: List[Any] = [
            serial_date,
            description,
            "Transfer",
            category,
            from_account,
            to_account,
            amount,
            tgt_amt,
        ]
        return self._insert_transaction_row(row_values, serial_date, dt, log_type="transfer")

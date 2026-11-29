import logging
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from src.core import config
from src.core.utils import (
    EXCEL_EPOCH,
    clean_onedrive_path,
    excel_serial_to_date,
    parse_date_input,
    parse_serial_date,
)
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
        self._categories_cache: Optional[List[str]] = None
        self._income_categories_cache: Optional[List[str]] = None
        self._transfer_categories_cache: Optional[List[str]] = None
        self._accounts_cache: Optional[List[str]] = None
        self._account_currencies_cache: Optional[Dict[str, str]] = None
        self._columns_cache: Dict[str, List[str]] = {}
        self._account_types_cache: Optional[Dict[str, str]] = None
        self._exchange_rates_cache: Optional[Dict[str, float]] = None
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

    def get_categories(self, force_refresh: bool = False) -> List[str]:
        if not force_refresh and self._categories_cache:
            return self._categories_cache

        try:
            rows = self.get_table_rows("ExpenseCategory", force_refresh=force_refresh)
            categories = []
            for row in rows:
                if row and str(row[0]).strip():
                    val = str(row[0]).strip()
                    if val not in categories:
                        categories.append(val)
            self._categories_cache = categories
            return categories
        except Exception as e:
            logger.error("Failed to fetch ExpenseCategory: %s", e)
            return self._categories_cache or []

    def get_income_categories(self, force_refresh: bool = False) -> List[str]:
        if not force_refresh and self._income_categories_cache:
            return self._income_categories_cache

        try:
            rows = self.get_table_rows("IncomeCategory", force_refresh=force_refresh)
            categories = []
            for row in rows:
                if row and str(row[0]).strip():
                    val = str(row[0]).strip()
                    if val not in categories:
                        categories.append(val)
            self._income_categories_cache = categories
            return categories
        except Exception as e:
            logger.error("Failed to fetch IncomeCategory: %s", e)
            return self._income_categories_cache or []

    def get_transfer_categories(self, force_refresh: bool = False) -> List[str]:
        if not force_refresh and self._transfer_categories_cache:
            return self._transfer_categories_cache

        try:
            rows = self.get_table_rows("TransferCategory", force_refresh=force_refresh)
            categories = []
            for row in rows:
                if row and str(row[0]).strip():
                    val = str(row[0]).strip()
                    if val not in categories:
                        categories.append(val)
            self._transfer_categories_cache = categories
            return categories
        except Exception as e:
            logger.error("Failed to fetch TransferCategory: %s", e)
            return self._transfer_categories_cache or []

    @staticmethod
    def _parse_balance(value: Any) -> Optional[float]:
        """
        Converts a raw Accounts balance cell into a numeric balance.
        Input: value from the Accounts 'Current Balance' column.
        Output: float balance, or None when the value is missing or non-numeric.
        """
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            cleaned = value.strip()
            if not cleaned:
                return None
            try:
                return float(cleaned)
            except ValueError:
                return None
        return None

    @staticmethod
    def _is_settled(value: Any) -> bool:
        """
        Determines whether an account balance is effectively zero.
        Input: raw Accounts 'Current Balance' cell.
        Output: True when the balance is a valid number within ±0.001 of zero.
        """
        balance = ExcelService._parse_balance(value)
        return balance is not None and abs(balance) < 0.001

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

    def get_viewer_accounts(self, username: str, force_refresh: bool = False) -> List[Dict[str, Any]]:
        clean_user = username.strip().lower()
        is_admin = clean_user == "admin"
        account_types = self.get_account_types(force_refresh=force_refresh)

        try:
            rows = self.get_table_rows("Accounts", force_refresh=force_refresh)
            viewer_accounts = []
            for r in rows:
                viewer_field = str(r[7]).strip().lower() if len(r) > 7 and r[7] else ""

                if is_admin or (viewer_field == clean_user):
                    acc_name = str(r[0]).strip()
                    acc_type = account_types.get(acc_name.lower(), "current")
                    raw_bal = r[5] if len(r) > 5 else 0.0
                    balance = float(raw_bal) if isinstance(raw_bal, (int, float)) else 0.0

                    if is_admin:
                        is_positive_good = True
                    else:
                        # Receivables and payables are both treated as amounts due:
                        # positive = owed to the admin, negative = credit/overpaid.
                        is_positive_good = acc_type not in ("recievable", "payable")

                    if abs(balance) < 0.001:
                        color = "neutral"
                        status_label = "Settled"
                    elif balance > 0:
                        color = "emerald" if is_positive_good else "rose"
                        if not is_admin:
                            if acc_type in ("recievable", "payable"):
                                status_label = "Amount Due"
                            else:
                                status_label = "Available"
                        else:
                            if acc_type == "recievable":
                                status_label = "Receivable"
                            else:
                                status_label = "Available"
                    else:
                        color = "rose" if is_positive_good else "emerald"
                        if not is_admin:
                            if acc_type in ("recievable", "payable"):
                                status_label = "Credit / Overpaid"
                            else:
                                status_label = "Overdrawn"
                        else:
                            if acc_type == "recievable":
                                status_label = "Overpaid"
                            else:
                                status_label = "Overdrawn"

                    viewer_accounts.append({
                        "name": acc_name,
                        "currency": str(r[1]).strip() if len(r) > 1 and r[1] else "EUR",
                        "initial": float(r[2]) if len(r) > 2 and isinstance(r[2], (int, float)) else 0.0,
                        "total_in": float(r[3]) if len(r) > 3 and isinstance(r[3], (int, float)) else 0.0,
                        "total_out": float(r[4]) if len(r) > 4 and isinstance(r[4], (int, float)) else 0.0,
                        "current_balance": balance,
                        "description": str(r[6]).strip() if len(r) > 6 and r[6] else "",
                        "account_type": acc_type,
                        "is_positive_good": is_positive_good,
                        "color": color,
                        "status_label": status_label,
                        "viewer": viewer_field,
                    })
            return viewer_accounts
        except Exception as e:
            logger.error("Failed to fetch viewer accounts for %s: %s", username, e)
            return []

    def get_viewer_transactions(
        self,
        account_names: List[str],
        is_admin: bool = False,
        force_refresh: bool = False,
    ) -> List[Dict[str, Any]]:
        acc_set = {a.strip().lower() for a in account_names}
        account_currency_map: Dict[str, str] = {}
        for acc in self.get_table_rows("Accounts", force_refresh=force_refresh):
            if acc and str(acc[0]).strip():
                acc_name = str(acc[0]).strip().lower()
                curr = str(acc[1]).strip() if len(acc) > 1 and acc[1] else "EUR"
                account_currency_map[acc_name] = curr

        account_types = self.get_account_types(force_refresh=force_refresh)
        exchange_rates = self.get_exchange_rates(force_refresh=force_refresh)

        try:
            rows = self.get_table_rows("Transactions", force_refresh=force_refresh)
            matched = []
            for r in rows:
                if len(r) < 7:
                    continue
                from_acc = str(r[4]).strip() if len(r) > 4 and r[4] else ""
                to_acc = str(r[5]).strip() if len(r) > 5 and r[5] else ""

                is_from = from_acc.lower() in acc_set
                is_to = to_acc.lower() in acc_set

                if not (is_from or is_to):
                    continue

                # Format date
                s = r[0]
                if isinstance(s, (int, float)):
                    date_str = excel_serial_to_date(s)
                else:
                    date_str = str(s).strip()

                amount = float(r[6]) if isinstance(r[6], (int, float)) else 0.0
                target_amount = float(r[7]) if len(r) > 7 and isinstance(r[7], (int, float)) else amount

                if is_from and is_to:
                    direction = "transfer"
                    tx_currency = account_currency_map.get(from_acc.lower(), "EUR")
                    display_amount = amount
                    display_account = f"{from_acc} ➔ {to_acc}"
                    viewer_account = from_acc
                elif is_to:
                    viewer_account = to_acc
                    tx_currency = account_currency_map.get(to_acc.lower(), "EUR")
                    display_amount = target_amount if target_amount > 0 else amount

                    to_acc_type = account_types.get(to_acc.lower(), "current")
                    if to_acc_type in ("recievable", "payable") and not is_admin:
                        direction = "outgoing"
                    else:
                        direction = "incoming"

                    if not is_admin:
                        display_account = to_acc
                    else:
                        display_account = f"{from_acc} ➔ {to_acc}" if from_acc and from_acc != "-" else to_acc
                else:
                    viewer_account = from_acc
                    tx_currency = account_currency_map.get(from_acc.lower(), "EUR")
                    display_amount = amount

                    from_acc_type = account_types.get(from_acc.lower(), "current")
                    if from_acc_type in ("recievable", "payable") and not is_admin:
                        direction = "incoming"
                    else:
                        direction = "outgoing"

                    if not is_admin:
                        display_account = from_acc
                    else:
                        display_account = f"{from_acc} ➔ {to_acc}" if to_acc and to_acc != "-" else from_acc

                desc = str(r[1]).strip() if r[1] else (str(r[3]).strip() if len(r) > 3 and r[3] else "Transaction")
                tx_type = str(r[2]).strip() if r[2] else "Expense"

                # Calculate normalized amount in EUR
                # Excel column index 17 ('Expense in EUR2') can be used for expenses if populated
                raw_eur = r[17] if len(r) > 17 else None
                if tx_type.lower() == "expense" and isinstance(raw_eur, (int, float)) and raw_eur > 0:
                    amount_eur = float(raw_eur)
                else:
                    curr_rate = exchange_rates.get(tx_currency.upper(), 1.0)
                    amount_eur = display_amount / curr_rate if curr_rate > 0 else display_amount

                budget_left = float(r[11]) if len(r) > 11 and isinstance(r[11], (int, float)) else None
                budget_allowance = float(r[18]) if len(r) > 18 and isinstance(r[18], (int, float)) else None
                serial_date = int(s) if isinstance(s, (int, float)) else None

                matched.append({
                    "date": date_str,
                    "serial_date": serial_date,
                    "description": desc,
                    "type": tx_type,
                    "category": str(r[3]).strip() if r[3] else "General",
                    "from_account": from_acc if (is_admin or is_from) else "—",
                    "to_account": to_acc if (is_admin or is_to) else "—",
                    "display_account": display_account,
                    "viewer_account": viewer_account,
                    "amount": display_amount,
                    "target_amount": target_amount,
                    "currency": tx_currency,
                    "amount_eur": round(amount_eur, 2),
                    "direction": direction,
                    "budget_left": budget_left,
                    "budget_allowance": budget_allowance,
                })

            matched.reverse()
            return matched
        except Exception as e:
            logger.error("Failed to fetch viewer transactions: %s", e)
            return []

    def refresh_cache(self):
        """Forces refreshing category, account, currency and exchange-rate caches from the live workbook.

        Input: none.
        Output: none (mutates caches in place).

        Deliberately does not clear _account_types_cache or _columns_cache: editing the
        classification tables or table columns in Excel needs a process restart to show up.
        """
        self._table_rows_cache.clear()
        self.get_categories(force_refresh=True)
        self.get_income_categories(force_refresh=True)
        self.get_transfer_categories(force_refresh=True)
        self.get_accounts(force_refresh=True)
        self.get_account_currencies(force_refresh=True)
        self.get_exchange_rates(force_refresh=True)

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

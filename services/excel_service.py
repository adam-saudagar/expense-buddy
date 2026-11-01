import re
import json
import time
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import msal
import requests

import config

logger = logging.getLogger("expense-buddy.excel")

CACHE_FILE = config.DATA_DIR / ".msal_token_cache.bin"
GRAPH_BASE_URL = "https://graph.microsoft.com/v1.0"
SCOPES = ["Files.ReadWrite", "User.Read"]

# Excel serial epoch (days since Dec 30, 1899)
EXCEL_EPOCH = datetime(1899, 12, 30)


def clean_onedrive_path(raw_path: str) -> str:
    path = raw_path.strip()
    if not path:
        return ""
    path = re.split(r"[?&]", path)[0]
    if "onedrive.live.com" in path or "sharepoint.com" in path or path.startswith("http"):
        match = re.search(r"/personal/[^/]+/(.+)$", path)
        if match:
            path = match.group(1)
        else:
            match_doc = re.search(r"(Documents/.+)$", path, re.IGNORECASE)
            if match_doc:
                path = match_doc.group(1)
    return path.strip("/")


def parse_date_input(val: str) -> Optional[str]:
    """
    Parses human-friendly date strings into YYYY-MM-DD.
    Supports:
      - 'today', 'yesterday'
      - '1d', '2d', '3d ago'
      - 'YYYY-MM-DD', 'DD/MM/YYYY', 'DD.MM.YYYY', 'DD-MM-YYYY'
    """
    if not val:
        return None
    cleaned = val.strip().lower()
    now = datetime.now()

    if cleaned in ("today",):
        return now.strftime("%Y-%m-%d")
    if cleaned in ("yesterday",):
        return (now - timedelta(days=1)).strftime("%Y-%m-%d")

    match_rel = re.match(r"^-?(\d+)d(?:ays)?(?:_?ago)?$", cleaned)
    if match_rel:
        days = int(match_rel.group(1))
        return (now - timedelta(days=days)).strftime("%Y-%m-%d")

    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


class ExcelService:
    def __init__(
        self,
        client_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
        file_path: Optional[str] = None,
    ):
        self.client_id = client_id or config.MS_CLIENT_ID
        self.tenant_id = tenant_id or config.MS_TENANT_ID or "common"
        self.file_path = clean_onedrive_path(file_path or config.EXCEL_FILE_PATH)

        self.token_cache = msal.SerializableTokenCache()
        self._load_cache()

        # In-memory caches for fast Discord UI response
        self._categories_cache: Optional[List[str]] = None
        self._income_categories_cache: Optional[List[str]] = None
        self._transfer_categories_cache: Optional[List[str]] = None
        self._accounts_cache: Optional[List[str]] = None
        self._account_currencies_cache: Optional[Dict[str, str]] = None
        self._columns_cache: Dict[str, List[str]] = {}
        self._account_types_cache: Optional[Dict[str, str]] = None
        self._table_rows_cache: Dict[str, Tuple[float, List[List[Any]]]] = {}


    def _load_cache(self):
        # Fallback migration if cache exists in BASE_DIR but not DATA_DIR
        if not CACHE_FILE.exists() and (config.BASE_DIR / ".msal_token_cache.bin").exists():
            try:
                CACHE_FILE.write_text((config.BASE_DIR / ".msal_token_cache.bin").read_text(encoding="utf-8"), encoding="utf-8")
            except Exception as e:
                logger.warning("Failed to copy token cache to DATA_DIR: %s", e)

        if CACHE_FILE.exists():
            try:
                self.token_cache.deserialize(CACHE_FILE.read_text(encoding="utf-8"))
            except Exception as e:
                logger.warning("Failed to deserialize token cache: %s", e)

    def _save_cache(self):
        if self.token_cache.has_state_changed:
            CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
            CACHE_FILE.write_text(self.token_cache.serialize(), encoding="utf-8")

    def _get_authority(self) -> str:
        return f"https://login.microsoftonline.com/{self.tenant_id}"

    def is_authenticated(self) -> bool:
        """
        Checks if a valid account or token exists in the cache.
        Reloads cache from disk to ensure cross-process synchronization.
        """
        self._load_cache()
        app = msal.PublicClientApplication(
            client_id=self.client_id,
            authority=self._get_authority(),
            token_cache=self.token_cache,
        )
        return len(app.get_accounts()) > 0

    def initiate_device_login(self) -> Dict[str, Any]:
        """
        Initiates Microsoft Graph Device Code Flow and returns flow dictionary
        containing 'user_code', 'verification_uri', 'message', 'expires_in'.
        """
        app = msal.PublicClientApplication(
            client_id=self.client_id,
            authority=self._get_authority(),
            token_cache=self.token_cache,
        )
        flow = app.initiate_device_flow(scopes=SCOPES)
        if "user_code" not in flow:
            raise RuntimeError(f"Failed to initiate device flow: {flow}")
        return flow

    def complete_device_login(self, flow: Dict[str, Any]) -> Dict[str, Any]:
        """
        Blocks until user authorizes device flow or expires, then saves token cache.
        """
        app = msal.PublicClientApplication(
            client_id=self.client_id,
            authority=self._get_authority(),
            token_cache=self.token_cache,
        )
        result = app.acquire_token_by_device_flow(flow)
        if "access_token" in result:
            self._save_cache()
            self.refresh_cache()
            return result
        else:
            err = result.get("error_description") or result.get("error") or "Authentication failed or timed out."
            raise RuntimeError(err)

    def get_access_token(self, allow_interactive: bool = False) -> str:
        self._load_cache()
        app = msal.PublicClientApplication(
            client_id=self.client_id,
            authority=self._get_authority(),
            token_cache=self.token_cache,
        )

        accounts = app.get_accounts()
        if accounts:
            result = app.acquire_token_silent(scopes=SCOPES, account=accounts[0])
            if result and "access_token" in result:
                self._save_cache()
                return result["access_token"]

        if not allow_interactive:
            raise RuntimeError("Microsoft 365 is not connected. Please run '/setup' in Discord to connect.")

        flow = self.initiate_device_login()
        logger.info(flow["message"])
        result = self.complete_device_login(flow)
        return result["access_token"]


    def _headers(self) -> Dict[str, str]:
        token = self.get_access_token()
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    def _get_item_url_prefix(self) -> str:
        cleaned = clean_onedrive_path(self.file_path)
        return f"{GRAPH_BASE_URL}/me/drive/root:/{cleaned}:/workbook"

    def list_tables(self) -> List[Dict[str, Any]]:
        url = f"{self._get_item_url_prefix()}/tables"
        res = requests.get(url, headers=self._headers(), timeout=20)
        res.raise_for_status()
        return res.json().get("value", [])

    def get_table_columns(self, table_name: str) -> List[str]:
        if table_name in self._columns_cache:
            return self._columns_cache[table_name]
        url = f"{self._get_item_url_prefix()}/tables/{table_name}/columns"
        res = requests.get(url, headers=self._headers(), timeout=20)
        res.raise_for_status()
        cols = [c.get("name", "") for c in res.json().get("value", [])]
        self._columns_cache[table_name] = cols
        return cols

    def get_table_rows(self, table_name: str, force_refresh: bool = False) -> List[List[Any]]:
        now = time.time()
        if not force_refresh and table_name in self._table_rows_cache:
            cache_time, cached_rows = self._table_rows_cache[table_name]
            if now - cache_time < 30:  # 30-second cache TTL
                return cached_rows

        url = f"{self._get_item_url_prefix()}/tables/{table_name}/rows"
        res = requests.get(url, headers=self._headers(), timeout=20)
        res.raise_for_status()
        rows = []
        for row in res.json().get("value", []):
            values = row.get("values", [[]])[0]
            rows.append(values)
        self._table_rows_cache[table_name] = (now, rows)
        return rows

    def get_categories(self, force_refresh: bool = False) -> List[str]:
        if not force_refresh and self._categories_cache:
            return self._categories_cache

        try:
            rows = self.get_table_rows("ExpenseCategory")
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
        """Fetches distinct categories from the IncomeCategory table."""
        if not force_refresh and self._income_categories_cache:
            return self._income_categories_cache

        try:
            rows = self.get_table_rows("IncomeCategory")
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
        """Fetches distinct categories from the TransferCategory table."""
        if not force_refresh and self._transfer_categories_cache:
            return self._transfer_categories_cache

        try:
            rows = self.get_table_rows("TransferCategory")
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


    def get_accounts(self, force_refresh: bool = False) -> List[str]:
        if not force_refresh and self._accounts_cache:
            return self._accounts_cache

        try:
            rows = self.get_table_rows("Accounts")
            accounts = []
            currencies = {}
            for row in rows:
                if row and str(row[0]).strip():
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
        """
        Returns a dictionary mapping account names to their currency (e.g. {'Revolut': 'EUR', 'SBI Bank Acount': 'INR'}).
        """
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

    def get_viewers(self, force_refresh: bool = False) -> List[Dict[str, str]]:
        """
        Fetches username and password list from the Viewers table.
        """
        try:
            rows = self.get_table_rows("Viewers")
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
        """
        Authenticates a viewer against the Viewers table.
        Returns the canonical username if credentials match, else None.
        """
        clean_user = username.strip().lower()
        clean_pass = password.strip()
        viewers = self.get_viewers(force_refresh=True)
        for v in viewers:
            if v["username"].lower() == clean_user and v["password"] == clean_pass:
                return v["username"]
        return None

    def get_account_types(self, force_refresh: bool = False) -> Dict[str, str]:
        """
        Returns a mapping of account_name.lower() -> account_type:
        'recievable', 'payable', 'current', 'saving'.
        Discovered dynamically from workbook tables (e.g. Table6, Table12, Current, Table13).
        """
        if not force_refresh and self._account_types_cache is not None:
            return self._account_types_cache

        # add Table to key to get the table name
        columnToAccountType = {
            "Current": "current",
            "Recievable": "recievable",
            "Payable": "payable",
            "Saving": "saving",
        }

        account_types: Dict[str, str] = {}
        try:
            for col, t in columnToAccountType.items():
                rows = self.get_table_rows(col+"Table")
                for r in rows:
                    if r and str(r[0]).strip():
                        account_types[str(r[0]).strip().lower()] = t
            self._account_types_cache = account_types
            return account_types
        except Exception as e:
            logger.error("Failed to fetch account types: %s", e)
            return self._account_types_cache or {}

    def get_viewer_accounts(self, username: str, force_refresh: bool = False) -> List[Dict[str, Any]]:
        """
        Returns all accounts from the Accounts table assigned to this viewer.
        Columns: ['Account Name', 'Currency', 'Initial', 'Total In', 'Total Out', 'Current Balance', 'Description', 'Viewer']
        Enriches each account with perspective-aware color, classification, and status labels:
        - Non-admin:
          * Recievable: positive is RED (they owe), negative is GREEN (they overpaid/credit)
          * Payable: positive is GREEN (they receive), negative is RED
          * Current / Saving: positive is GREEN, negative is RED
        - Admin:
          * Recievable: positive is GREEN (asset), negative is RED
          * Payable: positive is RED (liability), negative is GREEN
          * Current / Saving: positive is GREEN, negative is RED
        """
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

                    # Perspective calculation:
                    if is_admin:
                        if acc_type == "recievable":
                            is_positive_good = True
                        elif acc_type == "payable":
                            is_positive_good = False
                        else:
                            is_positive_good = True
                    else:
                        if acc_type == "recievable":
                            is_positive_good = False
                        elif acc_type == "payable":
                            is_positive_good = True
                        else:
                            is_positive_good = True

                    # Color assignment: 'emerald' (green), 'rose' (red), 'neutral' (slate)
                    if abs(balance) < 0.001:
                        color = "neutral"
                        status_label = "Settled"
                    elif balance > 0:
                        color = "emerald" if is_positive_good else "rose"
                        if not is_admin:
                            if acc_type == "recievable":
                                status_label = "Amount Due"
                            elif acc_type == "payable":
                                status_label = "To Receive"
                            else:
                                status_label = "Available"
                        else:
                            if acc_type == "recievable":
                                status_label = "Receivable"
                            elif acc_type == "payable":
                                status_label = "Payable"
                            else:
                                status_label = "Available"
                    else:
                        color = "rose" if is_positive_good else "emerald"
                        if not is_admin:
                            if acc_type == "recievable":
                                status_label = "Credit / Overpaid"
                            elif acc_type == "payable":
                                status_label = "Amount Due"
                            else:
                                status_label = "Overdrawn"
                        else:
                            if acc_type == "recievable":
                                status_label = "Overpaid"
                            elif acc_type == "payable":
                                status_label = "Credit"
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
        """
        Returns all transactions where From Account or To Account is in account_names.
        Returned in reverse chronological order (newest first).
        - For non-admin accounts:
          * If account is receivable, direction is inverted (incoming to receivable -> outflow/debt; outgoing from receivable -> inflow/credit).
          * Accounts not assigned to the viewer are concealed from display_account.
        - For admin accounts:
          * Standard accounting direction and full route display are preserved.
        """
        acc_set = {a.strip().lower() for a in account_names}
        account_currency_map: Dict[str, str] = {}
        for acc in self.get_table_rows("Accounts", force_refresh=force_refresh):
            if acc and str(acc[0]).strip():
                acc_name = str(acc[0]).strip().lower()
                curr = str(acc[1]).strip() if len(acc) > 1 and acc[1] else "EUR"
                account_currency_map[acc_name] = curr

        account_types = self.get_account_types(force_refresh=force_refresh)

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
                    date_str = (EXCEL_EPOCH + timedelta(days=s)).strftime("%Y-%m-%d")
                else:
                    date_str = str(s).strip()

                amount = float(r[6]) if isinstance(r[6], (int, float)) else 0.0
                target_amount = float(r[7]) if len(r) > 7 and isinstance(r[7], (int, float)) else amount

                # Direction, currency, and display_account resolution:
                if is_from and is_to:
                    # Internal transfer between two accounts belonging to the viewer
                    direction = "transfer"
                    tx_currency = account_currency_map.get(from_acc.lower(), "EUR")
                    display_amount = amount
                    display_account = f"{from_acc} ➔ {to_acc}"
                    viewer_account = from_acc
                elif is_to:
                    # Money transferred TO viewer's account
                    viewer_account = to_acc
                    tx_currency = account_currency_map.get(to_acc.lower(), "EUR")
                    display_amount = target_amount if target_amount > 0 else amount

                    to_acc_type = account_types.get(to_acc.lower(), "current")
                    if to_acc_type == "recievable" and not is_admin:
                        # For viewer: money into receivable means debt increased -> outflow
                        direction = "outgoing"
                    else:
                        direction = "incoming"

                    if not is_admin:
                        # Conceal external unassigned account
                        display_account = to_acc
                    else:
                        display_account = f"{from_acc} ➔ {to_acc}" if from_acc and from_acc != "-" else to_acc
                else:
                    # Money transferred FROM viewer's account (is_from)
                    viewer_account = from_acc
                    tx_currency = account_currency_map.get(from_acc.lower(), "EUR")
                    display_amount = amount

                    from_acc_type = account_types.get(from_acc.lower(), "current")
                    if from_acc_type == "recievable" and not is_admin:
                        # For viewer: money from receivable (e.g. pay back / credit) -> inflow
                        direction = "incoming"
                    else:
                        direction = "outgoing"

                    if not is_admin:
                        # Conceal external unassigned account
                        display_account = from_acc
                    else:
                        display_account = f"{from_acc} ➔ {to_acc}" if to_acc and to_acc != "-" else from_acc

                desc = str(r[1]).strip() if r[1] else (str(r[3]).strip() if len(r) > 3 and r[3] else "Transaction")

                matched.append({
                    "date": date_str,
                    "description": desc,
                    "type": str(r[2]).strip() if r[2] else "Expense",
                    "category": str(r[3]).strip() if r[3] else "General",
                    "from_account": from_acc if (is_admin or is_from) else "—",
                    "to_account": to_acc if (is_admin or is_to) else "—",
                    "display_account": display_account,
                    "viewer_account": viewer_account,
                    "amount": display_amount,
                    "currency": tx_currency,
                    "direction": direction,
                })

            # Reverse chronological order (newest first)
            matched.reverse()
            return matched
        except Exception as e:
            logger.error("Failed to fetch viewer transactions: %s", e)
            return []

    def refresh_cache(self):
        """Forces refreshing all category and account caches from the live workbook."""
        self.get_categories(force_refresh=True)
        self.get_income_categories(force_refresh=True)
        self.get_transfer_categories(force_refresh=True)
        self.get_accounts(force_refresh=True)
        self.get_account_currencies(force_refresh=True)

    def _parse_serial_date(self, date_str: str) -> Tuple[int, datetime]:
        """Parses a date string into an Excel serial integer and a datetime object."""
        parsed = parse_date_input(date_str)
        if parsed:
            dt = datetime.strptime(parsed, "%Y-%m-%d")
        else:
            try:
                dt = datetime.strptime(date_str, "%Y-%m-%d")
            except ValueError:
                dt = datetime.now()
        serial_date = (dt - EXCEL_EPOCH).days
        return serial_date, dt

    def _insert_transaction_row(
        self,
        row_values: List[Any],
        serial_date: int,
        dt: datetime,
        log_type: str = "transaction",
    ) -> Dict[str, Any]:
        """
        Pads row_values and inserts into Transactions table at the correct chronological index.
        """
        # Pad with None for calculated columns up to total columns count
        try:
            columns = self.get_table_columns("Transactions")
            total_cols = len(columns)
        except Exception:
            total_cols = 22

        if len(row_values) < total_cols:
            row_values.extend([None] * (total_cols - len(row_values)))

        # Find the correct insertion index to preserve chronological ordering
        rows = self.get_table_rows("Transactions")
        insert_index: Optional[int] = None
        for i in range(len(rows) - 1, -1, -1):
            s = rows[i][0] if rows[i] else None
            # Only consider valid realistic Excel dates (years 1982 to 2105)
            if isinstance(s, (int, float)) and 30000 <= s <= 75000:
                if s <= serial_date:
                    insert_index = i + 1
                    break

        url = f"{self._get_item_url_prefix()}/tables/Transactions/rows/add"
        payload: Dict[str, Any] = {"values": [row_values]}

        date_human = dt.strftime("%Y-%m-%d")
        if insert_index is not None and insert_index < len(rows):
            payload["index"] = insert_index
            logger.info(
                "Inserting %s row for %s (serial %d) at chronological table index %d",
                log_type, date_human, serial_date, insert_index
            )
        else:
            logger.info(
                "Appending %s row for %s (serial %d) at end of Transactions table",
                log_type, date_human, serial_date
            )

        res = requests.post(url, headers=self._headers(), json=payload, timeout=25)
        res.raise_for_status()
        self._table_rows_cache.pop("Transactions", None)
        return res.json()

    def add_expense_transaction(
        self,
        date_str: str,
        description: str,
        category: str,
        account: str,
        amount: float,
    ) -> Dict[str, Any]:
        """
        Inserts an Expense row into Transactions:
        [Date, Description, "Expense", Category, From Account, "-", Amount, Target Amount]
        """
        serial_date, dt = self._parse_serial_date(date_str)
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
        """
        Inserts an Income row into Transactions:
        [Date, Description, "Income", Category, From Source, To Account, Amount, Target Amount]
        """
        serial_date, dt = self._parse_serial_date(date_str)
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
        """
        Inserts a Transfer row into Transactions:
        [Date, Description, "Transfer", Category, From Account, To Account, Amount, Target Amount]
        """
        serial_date, dt = self._parse_serial_date(date_str)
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


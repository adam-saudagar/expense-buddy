import re
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional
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
        self._accounts_cache: Optional[List[str]] = None
        self._columns_cache: Dict[str, List[str]] = {}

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
            CACHE_FILE.write_text(self.token_cache.serialize(), encoding="utf-8")

    def _get_authority(self) -> str:
        return f"https://login.microsoftonline.com/{self.tenant_id}"

    def get_access_token(self) -> str:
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

        flow = app.initiate_device_flow(scopes=SCOPES)
        if "user_code" not in flow:
            raise RuntimeError(f"Failed to initiate device flow: {flow}")

        logger.info(flow["message"])
        result = app.acquire_token_by_device_flow(flow)
        if "access_token" in result:
            self._save_cache()
            return result["access_token"]
        else:
            raise RuntimeError(f"Authentication failed: {result.get('error_description')}")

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

    def get_table_rows(self, table_name: str) -> List[List[Any]]:
        url = f"{self._get_item_url_prefix()}/tables/{table_name}/rows"
        res = requests.get(url, headers=self._headers(), timeout=20)
        res.raise_for_status()
        rows = []
        for row in res.json().get("value", []):
            values = row.get("values", [[]])[0]
            rows.append(values)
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

    def get_accounts(self, force_refresh: bool = False) -> List[str]:
        if not force_refresh and self._accounts_cache:
            return self._accounts_cache

        try:
            rows = self.get_table_rows("Accounts")
            accounts = []
            for row in rows:
                if row and str(row[0]).strip():
                    val = str(row[0]).strip()
                    if val not in accounts:
                        accounts.append(val)
            self._accounts_cache = accounts
            return accounts
        except Exception as e:
            logger.error("Failed to fetch Accounts: %s", e)
            return self._accounts_cache or []

    def refresh_cache(self):
        """Forces refreshing categories and accounts from the live workbook."""
        self.get_categories(force_refresh=True)
        self.get_accounts(force_refresh=True)

    def add_expense_transaction(
        self,
        date_str: str,
        description: str,
        category: str,
        account: str,
        amount: float,
    ) -> Dict[str, Any]:
        """
        Appends or inserts an Expense row into the Transactions table at the correct chronological index.
        Columns:
          0: Date (serial integer)
          1: Description
          2: Type ("Expense")
          3: Category
          4: From Account
          5: To Account ("-")
          6: Amount
          7: Target Amount
          8+: None (calculated columns, auto-populated by Excel)
        """
        parsed = parse_date_input(date_str)
        if parsed:
            dt = datetime.strptime(parsed, "%Y-%m-%d")
        else:
            try:
                dt = datetime.strptime(date_str, "%Y-%m-%d")
            except ValueError:
                dt = datetime.now()

        serial_date = (dt - EXCEL_EPOCH).days

        # Base input values matching existing sheet structure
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

        # Pad with None for calculated columns up to total columns count
        try:
            columns = self.get_table_columns("Transactions")
            total_cols = len(columns)
        except Exception:
            total_cols = 22

        if len(row_values) < total_cols:
            row_values.extend([None] * (total_cols - len(row_values)))

        # Find the correct insertion index to preserve chronological ordering
        # We scan backwards from the newest row to find the last row <= serial_date.
        # This is immune to any future date typos (e.g. year 7026) in the sheet.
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

        # If insert_index is within existing rows, insert at that position;
        # if it equals len(rows) or is None, append at the end.
        if insert_index is not None and insert_index < len(rows):
            payload["index"] = insert_index
            logger.info(
                "Inserting expense row for %s (serial %d) at chronological table index %d",
                dt.strftime("%Y-%m-%d"), serial_date, insert_index
            )
        else:
            logger.info(
                "Appending expense row for %s (serial %d) at end of Transactions table",
                dt.strftime("%Y-%m-%d"), serial_date
            )

        res = requests.post(url, headers=self._headers(), json=payload, timeout=25)
        res.raise_for_status()
        return res.json()

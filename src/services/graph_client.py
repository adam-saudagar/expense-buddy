import logging
from typing import Any, Dict, List, Optional
import requests

from src.core import config
from src.core.utils import clean_onedrive_path
from src.services.msal_auth import MsalAuthManager

logger = logging.getLogger("expense-buddy.graph")

GRAPH_BASE_URL = "https://graph.microsoft.com/v1.0"


class GraphClient:
    """
    Microsoft Graph API client for communicating with OneDrive and Excel workbooks.
    """

    def __init__(
        self,
        auth_manager: Optional[MsalAuthManager] = None,
        file_path: Optional[str] = None,
    ):
        self.auth = auth_manager or MsalAuthManager()
        self.file_path = clean_onedrive_path(file_path or config.EXCEL_FILE_PATH)

    def _headers(self) -> Dict[str, str]:
        return self.auth.get_headers()

    def get_item_url_prefix(self) -> str:
        cleaned = clean_onedrive_path(self.file_path)
        return f"{GRAPH_BASE_URL}/me/drive/root:/{cleaned}:/workbook"

    def find_excel_files(self) -> List[Dict[str, str]]:
        """
        Searches the user's OneDrive for available .xlsx files.
        """
        url = f"{GRAPH_BASE_URL}/me/drive/root/search(q='.xlsx')"
        res = requests.get(url, headers=self._headers(), timeout=20)
        res.raise_for_status()
        items = res.json().get("value", [])
        files = []
        for item in items:
            name = item.get("name", "")
            if name.lower().endswith(".xlsx") and not name.startswith("~$"):
                # Compute relative path from parentReference
                path = item.get("parentReference", {}).get("path", "")
                if "/root:" in path:
                    rel_dir = path.split("/root:", 1)[1].strip("/")
                    full_rel = f"{rel_dir}/{name}" if rel_dir else name
                else:
                    full_rel = name
                files.append({"name": name, "path": full_rel})
        return files

    def list_tables(self) -> List[Dict[str, Any]]:
        url = f"{self.get_item_url_prefix()}/tables"
        res = requests.get(url, headers=self._headers(), timeout=20)
        res.raise_for_status()
        return res.json().get("value", [])

    def get_table_columns(self, table_name: str) -> List[str]:
        url = f"{self.get_item_url_prefix()}/tables/{table_name}/columns"
        res = requests.get(url, headers=self._headers(), timeout=20)
        res.raise_for_status()
        return [c.get("name", "") for c in res.json().get("value", [])]

    def get_table_rows(self, table_name: str) -> List[List[Any]]:
        url = f"{self.get_item_url_prefix()}/tables/{table_name}/rows"
        res = requests.get(url, headers=self._headers(), timeout=20)
        res.raise_for_status()
        rows = []
        for row in res.json().get("value", []):
            values = row.get("values", [[]])[0]
            rows.append(values)
        return rows

    def add_table_row(
        self,
        table_name: str,
        row_values: List[Any],
        index: Optional[int] = None,
    ) -> Dict[str, Any]:
        url = f"{self.get_item_url_prefix()}/tables/{table_name}/rows/add"
        payload: Dict[str, Any] = {"values": [row_values]}
        if index is not None:
            payload["index"] = index
        res = requests.post(url, headers=self._headers(), json=payload, timeout=25)
        res.raise_for_status()
        return res.json()

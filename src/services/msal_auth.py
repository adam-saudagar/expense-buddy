import logging
from pathlib import Path
from typing import Any, Dict, List, Optional
import msal

from src.core import config

logger = logging.getLogger("expense-buddy.auth")

DEFAULT_SCOPES = ["Files.ReadWrite", "User.Read"]


class MsalAuthManager:
    """
    Manages Microsoft Authentication Library (MSAL) token caching, device code flow,
    and access token acquisition.
    """

    def __init__(
        self,
        client_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
        cache_file: Optional[Path] = None,
        scopes: Optional[List[str]] = None,
    ):
        self.client_id = client_id or config.MS_CLIENT_ID
        self.tenant_id = tenant_id or config.MS_TENANT_ID or "common"
        self.cache_file = cache_file or (config.DATA_DIR / ".msal_token_cache.bin")
        self.scopes = scopes or DEFAULT_SCOPES
        self.token_cache = msal.SerializableTokenCache()
        self._load_cache()

    def _get_authority(self) -> str:
        return f"https://login.microsoftonline.com/{self.tenant_id}"

    def _load_cache(self):
        if self.cache_file.exists():
            try:
                self.token_cache.deserialize(self.cache_file.read_text(encoding="utf-8"))
            except Exception as e:
                logger.warning("Failed to deserialize token cache: %s", e)

    def _save_cache(self):
        if self.token_cache.has_state_changed:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            self.cache_file.write_text(self.token_cache.serialize(), encoding="utf-8")

    def _build_app(self) -> msal.PublicClientApplication:
        return msal.PublicClientApplication(
            client_id=self.client_id,
            authority=self._get_authority(),
            token_cache=self.token_cache,
        )

    def is_authenticated(self) -> bool:
        """
        Checks if a valid account or token exists in the cache.
        Reloads cache from disk to ensure cross-process synchronization.
        """
        self._load_cache()
        app = self._build_app()
        return len(app.get_accounts()) > 0

    def initiate_device_login(self) -> Dict[str, Any]:
        """
        Initiates Microsoft Graph Device Code Flow and returns flow dictionary
        containing 'user_code', 'verification_uri', 'message', 'expires_in'.
        """
        app = self._build_app()
        flow = app.initiate_device_flow(scopes=self.scopes)
        if "user_code" not in flow:
            raise RuntimeError(f"Failed to initiate device flow: {flow}")
        return flow

    def complete_device_login(self, flow: Dict[str, Any]) -> Dict[str, Any]:
        """
        Blocks until user authorizes device flow or expires, then saves token cache.
        """
        app = self._build_app()
        result = app.acquire_token_by_device_flow(flow)
        if "access_token" in result:
            self._save_cache()
            return result
        else:
            err = result.get("error_description") or result.get("error") or "Authentication failed or timed out."
            raise RuntimeError(err)

    def get_access_token(self, allow_interactive: bool = False) -> str:
        """
        Returns cached or refreshed access token.
        If allow_interactive is True, runs device flow interactively.
        """
        self._load_cache()
        app = self._build_app()

        accounts = app.get_accounts()
        if accounts:
            result = app.acquire_token_silent(scopes=self.scopes, account=accounts[0])
            if result and "access_token" in result:
                self._save_cache()
                return result["access_token"]

        if not allow_interactive:
            raise RuntimeError("Microsoft 365 is not connected. Please run '/setup' in Discord to connect.")

        flow = self.initiate_device_login()
        logger.info(flow["message"])
        result = self.complete_device_login(flow)
        return result["access_token"]

    def get_headers(self) -> Dict[str, str]:
        """Returns standard authorization headers with current bearer token."""
        token = self.get_access_token()
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

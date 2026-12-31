import os
from pathlib import Path
from dotenv import load_dotenv

# BASE_DIR points to the project root directory where .env resides
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Load .env if present
load_dotenv(BASE_DIR / ".env")

# Data directory for persistent storage (token cache, logs)
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

# SQLite database file (created by Alembic migrations)
DB_PATH = Path(os.getenv("DB_PATH", str(DATA_DIR / "expense.db")))

# Discord Configuration
DISCORD_BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN", "")

# Microsoft Graph Configuration
MS_CLIENT_ID = os.getenv("MS_CLIENT_ID", "")
MS_CLIENT_SECRET = os.getenv("MS_CLIENT_SECRET", "")
MS_TENANT_ID = os.getenv("MS_TENANT_ID", "common")
EXCEL_FILE_PATH = os.getenv("EXCEL_FILE_PATH", "Expenses.xlsx")

# Web Portal Configuration
WEB_HOST = os.getenv("WEB_HOST", "0.0.0.0")
WEB_PORT = int(os.getenv("WEB_PORT", os.getenv("PORT", 8000)))
SESSION_SECRET = os.getenv("SESSION_SECRET", "expense-buddy-viewer-portal-secret-key-365")

# Persistent Settings (saved in data/settings.json)
SETTINGS_FILE = DATA_DIR / "settings.json"


def get_setting(key: str, default: object = None) -> object:
    """Reads a setting value from data/settings.json with fallback."""
    import json
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if key in data:
                    return data[key]
        except Exception:
            pass
    return default


def set_setting(key: str, value: object) -> None:
    """Writes a setting key-value pair to data/settings.json."""
    import json
    data = {}
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {}
    data[key] = value
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def get_timezone_name() -> str:
    """
    Returns the configured timezone name.
    Checks data/settings.json first, then .env TIMEZONE, falling back to 'Europe/Berlin'.
    """
    tz = get_setting("timezone")
    if tz and isinstance(tz, str) and tz.strip():
        return tz.strip()
    env_tz = os.getenv("TIMEZONE")
    if env_tz and env_tz.strip():
        return env_tz.strip()
    return "Europe/Berlin"


def set_timezone_name(tz_name: str) -> None:
    """Saves the chosen timezone name to persistent settings."""
    set_setting("timezone", tz_name.strip())


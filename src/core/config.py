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

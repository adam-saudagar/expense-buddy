# Expense Buddy 🤖💸

An interactive Discord bot built with Python that logs personal expenses directly into an **Office 365 Excel workbook** hosted on OneDrive via Microsoft Graph API.

---

## ✨ Features

- **Comprehensive Transaction Logging**:
  - **Expense**: `/expense amount:<amount> description:<description> [date:<date>]`
  - **Income**: `/income amount:<amount> description:<description> [date:<date>]`
  - **Transfer**: `/transfer amount:<amount> description:<description> [date:<date>] [target_amount:<target_amount>]`
- **Custom / Past Date Support**: Log transactions from previous dates with the optional `date` parameter (e.g. `2026-10-18`, `yesterday`), or click the interactive **📅 Date** button in Discord to open a date picker modal.
- **Chronological Table Placement**: When logging an older date, the bot finds the exact chronological index and inserts the row in place, keeping Excel's relative row formulas (`Daily Expense`, `Monthly Expense`, `Budget Left`) perfectly accurate.
- **Interactive UI**: Rich Discord embeds with interactive dropdown menus (`discord.ui.Select`) to pick categories and source/destination accounts.
- **Smart Row & Discord Limit Management**: Dynamically splits dropdowns when accounts exceed 25 items and sequences selection steps so component rows never exceed Discord's 5-row maximum limit.
- **Dynamic Excel Sync**: Queries `ExpenseCategory`, `IncomeCategory`, `TransferCategory`, and `Accounts` tables dynamically from Office 365.
- **Excel Formula Compatibility**: Automatically inserts rows into the `Transactions` table and ensures Excel's calculated/formula columns auto-propagate.
- **On-Demand Cache Refresh**: Run `/sync` in Discord to instantly refresh all categories and accounts whenever you make changes to your Excel sheet.
- **Persistent Microsoft Authentication**: Uses MSAL (Microsoft Authentication Library) with Device Code Flow and local token caching—log in once, and it stays authenticated.

---

## 📁 Project Structure

```text
expense-buddy/
├── .env.example              # Environment variables template
├── .env                      # Your local secret credentials (git-ignored)
├── Dockerfile                # Multi-service container image definition
├── docker-compose.yml        # Orchestration for bot and web services
├── pyproject.toml            # Python packaging and project metadata
├── requirements.txt          # Python dependencies
├── data/                     # Persistent local volume (logs, MSAL token cache)
├── src/                      # Source code package
│   ├── core/                 # Shared core configurations, formatting, & utilities
│   │   ├── config.py         # Environment configuration loader
│   │   ├── formatting.py     # Unified currency and number formatting
│   │   └── utils.py          # Date parsing, Excel date serialization & path cleaning
│   ├── services/             # External integration services
│   │   ├── msal_auth.py      # Microsoft MSAL authentication & token caching
│   │   ├── graph_client.py   # Microsoft Graph API REST wrapper
│   │   └── excel_service.py  # High-level Excel workbook & transaction service facade
│   ├── bot/                  # Discord Bot application
│   │   ├── main.py           # Bot entry point and Discord client lifecycle
│   │   ├── cogs/             # Modular Discord slash command groups (Cogs)
│   │   │   ├── setup.py      # /setup command
│   │   │   ├── transactions.py # /expense, /income, /transfer commands
│   │   │   └── sync.py       # /sync cache refresh command
│   │   └── ui/               # Discord interactive views, dropdowns, and modals
│   │       ├── expense_view.py
│   │       ├── income_view.py
│   │       └── transfer_view.py
│   └── web/                  # FastAPI & HTMX Web Viewer Portal
│       ├── app.py            # FastAPI application factory & router inclusion
│       ├── deps.py           # Shared service dependencies
│       ├── helpers.py        # Currency totals & transaction filtering logic
│       ├── templates.py      # Jinja2 template setup & custom filters
│       ├── routes/           # Modular route handlers
│       │   ├── auth.py       # Login & logout endpoints
│       │   └── dashboard.py  # Dashboard view & HTMX partial endpoints
│       └── templates/        # Jinja2 HTML templates & partials
└── tests/                    # pytest integration suite (live workbook copy)
    ├── workbook_path.py      # Test-workbook resolution & production guard
    └── integration/          # Contract, classification, web & write-path tests
```

---

## 📊 Excel Workbook Structure

The bot is designed to work with an Excel workbook (`.xlsx`) on OneDrive containing the following Excel Tables:

| Table Name | Description |
|---|---|
| `ExpenseCategory` | List of expense categories (e.g. *Food, Transport, Utilities, etc.*) |
| `IncomeCategory` | List of income categories (e.g. *Salary, Return, Cashback, etc.*) |
| `TransferCategory` | List of transfer categories (e.g. *Self Transfer, Bill paid, Loan, etc.*) |
| `Accounts` | List of accounts/payment methods (e.g. *Checking, Credit Card, Cash, etc.*) |
| `Transactions` | Table where all transactions are recorded: <br>`[Date, Description, Type, Category, From Account, To Account, Amount, Target Amount, ...]` |

*(Calculated columns from column 9 onwards are automatically calculated by Excel).*

---

## 🚀 Setup & Installation

### 1. Prerequisites
- Python 3.10 or higher (Python 3.14 compatible).
- A Discord Bot Token (from [Discord Developer Portal](https://discord.com/developers/applications)).
- A Microsoft account with OneDrive / Office 365.

### 2. Clone and Setup Virtual Environment

```bash
git clone <your-repo-url>
cd expense-buddy

# Create virtual environment
python3 -m venv .venv

# Activate virtual environment
source .venv/bin/activate   # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

---

### 3. Microsoft 365 / Azure AD App Registration

To allow the bot to read and write to your OneDrive workbook:

1. Go to **[Microsoft Entra Admin Center](https://entra.microsoft.com/)** or **[Azure Portal](https://portal.azure.com/)**.
2. Navigate to **Identity** -> **Applications** -> **App registrations** -> **New registration**:
   - **Name**: `ExpenseBuddy`
   - **Supported account types**: Select *Accounts in any organizational directory and personal Microsoft accounts* (or your specific tenant).
   - **Redirect URI**: Select **Mobile and desktop applications** and enter:
     `https://login.microsoftonline.com/common/oauth2/nativeclient`
   - Click **Register**.
3. Under **Authentication** (left sidebar):
   - Scroll to **Advanced settings** -> **Allow public client flows** -> Toggle to **Yes**.
   - Click **Save**.
4. Under **API Permissions** (left sidebar):
   - Click **Add a permission** -> **Microsoft Graph** -> **Delegated permissions**.
   - Select `Files.ReadWrite` and `User.Read`.
   - Click **Add permissions**.
5. Under **Overview** (left sidebar):
   - Copy the **Application (client) ID**.

---

### 4. Configure Environment Variables

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

Edit `.env` with your values:

```ini
# Discord Configuration
DISCORD_BOT_TOKEN=your_discord_bot_token_here

# Microsoft 365 / Azure App Registration
MS_CLIENT_ID=your_azure_client_id_here
MS_TENANT_ID=common

# Excel File Path (relative to your OneDrive root)
EXCEL_FILE_PATH=test/test.xlsx
```

---

### 5. Verify Excel Connection

Run the integration suite before starting the bot:

```bash
.venv/bin/pip install -r requirements-dev.txt
cp .env.test.example .env.test   # duplicate the live workbook in OneDrive, keep the tables
.venv/bin/python3 -m pytest -m "not write"
```

- Duplicate your live workbook once and point `TEST_EXCEL_FILE_PATH` at the copy. Its filename must differ from the production workbook, otherwise the suite aborts.
- If running for the first time, start the bot once (`python -m src.bot.main`) and approve the one-time device login (`https://login.microsoft.com/device`); the suite reuses `data/.msal_token_cache.bin`.
- The suite verifies your credentials, discovers every table, and checks that `ExpenseCategory`, `Accounts`, `Transactions` and the classification tables are intact.

---

### 6. Run the Discord Bot

```bash
.venv/bin/python -m src.bot.main
```

To run in the background on a server/Linux machine:

```bash
nohup .venv/bin/python -m src.bot.main > /dev/null 2>&1 &
```

Or view logs in real time:

```bash
tail -f data/bot.log
```

---

### 7. Run the Web Viewer Portal

```bash
uvicorn src.web.app:app --host 0.0.0.0 --port 8000
```

---

### 8. Run with Docker & Docker Compose 🐳

Expense Buddy runs as decoupled microservices using Docker Compose:
- **`web`**: The FastAPI & HTMX Web Portal accessible at `http://localhost:8000`.
- **`bot`**: The Discord Bot background service.

```bash
# Build and run both services in the background
docker compose up --detach --build

# View container logs
docker compose logs -f

# View logs for a specific service (web or bot)
docker compose logs -f web
docker compose logs -f bot

# Run only the web portal
docker compose up -d web

# Stop services
docker compose down
```

Both containers share a persistent Docker volume `expense_buddy_data` mounted to `/app/data` which preserves the Microsoft Graph OAuth token (`.msal_token_cache.bin`) and logs across container rebuilds.


---

## 🌐 HTMX Web Viewer Portal

Expense Buddy includes a dark-mode web portal for non-admin viewers (family, friends, debtors) to securely log in and check their balances and transaction histories without exposing unassigned accounts.

### Features
1. **Secure Session-Based Login**: Viewers authenticate with credentials stored in the `Viewers` table in your Excel workbook.
2. **Account Scoping & Privacy**: Non-admin viewers can **only see the accounts assigned to them**. All other accounts (credit cards, bank accounts, other people's IOUs) are concealed.
3. **Perspective-Based Flow & Coloring**:
   - **Receivable Accounts** (e.g., IOUs):
     - Money spent on their behalf is displayed as an **Outflow** (colored **Red** - amount due).
     - Money paid back is displayed as an **Inflow** (colored **Green** - credit / settlement).
     - Positive balance represents amount due (colored **Red**).
   - **Payable Accounts**: Treated like receivables in the web portal: a positive balance shows **Amount Due** (colored **Red**) and a negative balance shows **Credit / Overpaid** (colored **Green**). Analytics is the only difference—payables are liabilities, while receivables are assets. Admin sees payables as normal accounts (positive **Available**, negative **Overdrawn**).
   - **Current / Savings Accounts**: Positive balance is colored **Green** (available funds).
   - **No Negative Signs**: Non-admin viewers are shown clean positive numbers with badges (`Amount Due`, `Credit / Overpaid`, `Available`, `Overdrawn`) to eliminate confusion.
4. **Live Search & Filter**: Instant, debounced search across descriptions, categories, dates, and accounts powered by HTMX partial rendering with pagination.

Access the portal locally or in production at `http://localhost:8000` (or your configured `WEB_PORT`).

---

## 💬 Discord Bot Usage

### First-Time Setup / Connect Excel 🔐
When deploying to a new server or Docker container, connect your Microsoft 365 account directly from Discord:

```text
/setup
```

1. The bot will send a link button to `https://microsoft.com/devicelogin` and a one-time code.
2. Click the link and enter the code in your browser.
3. Once approved, the bot saves the authentication token into the persistent Docker volume (`expense_buddy_data`), enabling both the **Discord Bot** and the **Web Viewer Portal** instantly!
4. To re-link or change accounts later: `/setup force:True`.

---

### 1. Log an Expense (`/expense`)
Use the `/expense` slash command:

```text
/expense amount:25.00 description:Groceries date:2026-10-18
```

1. Select **Expense Category** and **Account (Paid From)**.
2. Optionally click **📅 Date** to change the date.
3. Click **Confirm Expense** to insert into Excel.

---

### 2. Log an Income (`/income`)
Use the `/income` slash command:

```text
/income amount:3500.00 description:Salary date:2026-10-25
```

1. Select **Income Category** (from `IncomeCategory` table).
2. Select **Deposit To (Account)**.
3. Click **Confirm Income** to insert into Excel.

---

### 3. Log a Transfer Between Accounts (`/transfer`)
Use the `/transfer` slash command:

```text
/transfer amount:200.00 description:Savings date:2026-10-25
/transfer amount:100.00 description:Transfer to India target_amount:9100.00
```

1. Select **Transfer Category** (from `TransferCategory` table).
2. Select **Source Account (Transfer From)**.
3. Select **Destination Account (Transfer To)** — the source account is automatically excluded to avoid self-transfers.
4. Click **Confirm Transfer** to insert into Excel.

---

### Refresh Categories & Accounts (`/sync`)
If you add or rename categories or accounts in your Excel workbook:

```text
/sync
```
Reloads `ExpenseCategory`, `IncomeCategory`, `TransferCategory`, and `Accounts` instantly without restarting the bot.

---

## 🛠️ Troubleshooting

- **400 Bad Request on Graph API**: Ensure you are using Delegated authentication (Device Code Flow). Personal OneDrive accounts do not support client credentials (application-only) flow.
- **Slash commands not appearing**: Ensure the bot was invited with the `applications.commands` OAuth2 scope enabled in the Discord Developer Portal.
- **Token expiration**: Tokens are automatically refreshed using the cached refresh token in `.msal_token_cache.bin`.

# Expense Buddy 🤖💸

An interactive Discord bot built with Python that logs personal expenses directly into an **Office 365 Excel workbook** hosted on OneDrive via Microsoft Graph API.

---

## ✨ Features

- **Comprehensive Transaction Logging**:
  - **Expense**: `!exp <description> <amount>` or `!exp <amount> <description>` (or `/exp`).
  - **Income**: `!inc <description> <amount>` or `!inc <amount> <description>` (or `/inc` / `/income`).
  - **Transfer**: `!tr <description> <amount>` or `!tr <amount> <description>` (or `/tr` / `/transfer`).
- **Custom / Past Date Support**: Log transactions from previous dates with `!exp Coffee 4.50 2026-10-18`, `!inc Freelance 500 yesterday`, `!tr Savings 100 2d`, or click the interactive **📅 Date** button in Discord to open a date picker modal.
- **Chronological Table Placement**: When logging an older date, the bot finds the exact chronological index and inserts the row in place, keeping Excel's relative row formulas (`Daily Expense`, `Monthly Expense`, `Budget Left`) perfectly accurate.
- **Interactive UI**: Rich Discord embeds with interactive dropdown menus (`discord.ui.Select`) to pick categories and source/destination accounts.
- **Smart Row & Discord Limit Management**: Dynamically splits dropdowns when accounts exceed 25 items and sequences selection steps so component rows never exceed Discord's 5-row maximum limit.
- **Dynamic Excel Sync**: Queries `ExpenseCategory`, `IncomeCategory`, `TransferCategory`, and `Accounts` tables dynamically from Office 365.
- **Excel Formula Compatibility**: Automatically inserts rows into the `Transactions` table and ensures Excel's calculated/formula columns auto-propagate.
- **On-Demand Cache Refresh**: Run `!sync` in Discord to instantly refresh all categories and accounts whenever you make changes to your Excel sheet.
- **Persistent Microsoft Authentication**: Uses MSAL (Microsoft Authentication Library) with Device Code Flow and local token caching—log in once, and it stays authenticated.

---

## 📁 Project Structure

```text
expense-buddy/
├── .env.example              # Environment variables template
├── .env                      # Your local secret credentials (git-ignored)
├── requirements.txt          # Python dependencies
├── config.py                 # Configuration and environment variable loader
├── bot.py                    # Main Discord bot entry point and commands
├── test_excel.py             # CLI utility to verify Excel connection & table discovery
├── bot.log                   # Application runtime log file
├── ui/
│   ├── expense_view.py       # Interactive Expense View (category & account selects)
│   ├── income_view.py        # Interactive Income View (category & destination selects)
│   └── transfer_view.py      # Interactive Transfer View (category, from & to selects)
├── services/
│   └── excel_service.py      # Microsoft Graph API integration & Excel client
└── web/                      # FastAPI & HTMX Web Viewer Portal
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
DISCORD_COMMAND_PREFIX=!

# Microsoft 365 / Azure App Registration
MS_CLIENT_ID=your_azure_client_id_here
MS_TENANT_ID=common

# Excel File Path (relative to your OneDrive root)
EXCEL_FILE_PATH=test/test.xlsx
```

> **Note**: In the Discord Developer Portal, ensure **Message Content Intent** is enabled under the **Bot** tab.

---

### 5. Verify Excel Connection

Run the verification script before starting the bot:

```bash
.venv/bin/python test_excel.py
```

- If running for the first time, it will prompt you with a one-time login link (`https://login.microsoft.com/device`) and code.
- Approve the access in your browser.
- The script will test your credentials, discover all tables in your workbook, and verify that `ExpenseCategory`, `Accounts`, and `Transactions` are accessible.

---

### 6. Run the Discord Bot

```bash
.venv/bin/python bot.py
```

To run in the background on a server/Linux machine:

```bash
nohup .venv/bin/python bot.py > /dev/null 2>&1 &
```

Or view logs in real time:

```bash
tail -f bot.log
```

---

### 7. Run with Docker & Docker Compose 🐳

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
   - **Payable Accounts**: Positive balance is colored **Green** (amount to receive).
   - **Current / Savings Accounts**: Positive balance is colored **Green** (available funds).
   - **No Negative Signs**: Non-admin viewers are shown clean positive numbers with badges (`Amount Due`, `Credit / Overpaid`, `Available`, `To Receive`) to eliminate confusion.
4. **Live Search & Filter**: Instant, debounced search across descriptions, categories, dates, and accounts powered by HTMX partial rendering with pagination.

Access the portal locally or in production at `http://localhost:8000` (or your configured `WEB_PORT`).

---

## 💬 Discord Bot Usage

### First-Time Setup / Connect Excel 🔐
When deploying to a new server or Docker container, connect your Microsoft 365 account directly from Discord:

```text
!setup
```
*(or `/setup`)*

1. The bot will send a link button to `https://microsoft.com/devicelogin` and a one-time code.
2. Click the link and enter the code in your browser.
3. Once approved, the bot saves the authentication token into the persistent Docker volume (`expense_buddy_data`), enabling both the **Discord Bot** and the **Web Viewer Portal** instantly!
4. To re-link or change accounts later: `!setup force`.

---

### 1. Log an Expense (`!exp` / `/exp`)
In any Discord channel the bot has access to:

```text
!exp Coffee 4.50
!exp 15.00 Lunch
!exp Coffee 4.50 2026-10-18
!exp yesterday Lunch at Chipotle 12.50
!exp 15.00 Team dinner 2d
```
Or use the slash command:
```text
/exp amount:25.00 description:Groceries date:2026-10-18
```

1. Select **Expense Category** and **Account (Paid From)**.
2. Optionally click **📅 Date** to change the date.
3. Click **Confirm Expense** to insert into Excel.

---

### 2. Log an Income (`!inc` / `/inc`)
```text
!inc Salary 3500
!inc 3500 Salary
!inc Freelance 500 2026-10-25
!inc yesterday Cashback 15.00
```
Or use the slash command:
```text
/inc amount:3500.00 description:Salary date:2026-10-25
/income amount:50.00 description:Cashback
```

1. Select **Income Category** (from `IncomeCategory` table).
2. Select **Deposit To (Account)**.
3. Click **Confirm Income** to insert into Excel.

---

### 3. Log a Transfer Between Accounts (`!tr` / `/tr`)
```text
!tr Savings 200
!tr 200 Savings
!tr Loan payback 250 2026-10-25
!tr yesterday Rent 500
```
Or use the slash command:
```text
/tr amount:200.00 description:Savings
/transfer amount:500.00 description:Rent date:2026-10-25
```

1. Select **Transfer Category** (from `TransferCategory` table).
2. Select **Source Account (Transfer From)**.
3. Select **Destination Account (Transfer To)** — the source account is automatically excluded to avoid self-transfers.
4. Click **Confirm Transfer** to insert into Excel.

---

### Refresh Categories & Accounts
If you add or rename categories or accounts in your Excel workbook:

```text
!sync
```
Reloads `ExpenseCategory`, `IncomeCategory`, `TransferCategory`, and `Accounts` instantly without restarting the bot.

---

## 🛠️ Troubleshooting

- **400 Bad Request on Graph API**: Ensure you are using Delegated authentication (Device Code Flow). Personal OneDrive accounts do not support client credentials (application-only) flow.
- **Bot doesn't respond to `!exp`**: Ensure **Message Content Intent** is toggled ON in the [Discord Developer Portal](https://discord.com/developers/applications) -> Bot -> Privileged Gateway Intents.
- **Token expiration**: Tokens are automatically refreshed using the cached refresh token in `.msal_token_cache.bin`.

# Expense Buddy 🤖💸

An interactive Discord bot built with Python that logs personal expenses directly into an **Office 365 Excel workbook** hosted on OneDrive via Microsoft Graph API.

---

## ✨ Features

- **Intuitive Expense Command**: Supports both `!exp <description> <amount>` and `!exp <amount> <description>` (e.g. `!exp Coffee 3.50` or `!exp 15.00 Lunch`).
- **Custom / Past Date Support**: Log expenses from previous dates with `!exp Coffee 4.50 2026-10-18` or `!exp yesterday Lunch 12.00`, or click the interactive **📅 Date** button in Discord to open a date picker modal.
- **Chronological Table Placement**: When logging an older date, the bot finds the exact chronological index and inserts the row in place, keeping Excel's relative row formulas (`Daily Expense`, `Monthly Expense`, `Budget Left`) perfectly accurate.
- **Slash Command Support**: Fully synced Discord slash command `/exp amount:3.50 description:Coffee date:2026-10-18`.
- **Interactive UI**: Rich Discord embeds with interactive dropdown menus (`discord.ui.Select`) to pick an **Expense Category** and an **Account**.
- **Handles >25 Dropdown Items**: Automatically splits accounts into cleanly grouped dropdowns to comply with Discord's 25-option limit without omitting accounts.
- **Dynamic Excel Sync**: Dynamically queries the `ExpenseCategory` and `Accounts` tables from your Excel sheet on Office 365.
- **Excel Formula Compatibility**: Automatically inserts rows into the `Transactions` table and ensures Excel's calculated/formula columns auto-propagate.
- **On-Demand Cache Refresh**: Run `!sync` in Discord to instantly refresh categories and accounts whenever you make changes to your Excel sheet.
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
│   └── expense_view.py       # Interactive Discord View (selects & buttons)
└── services/
    └── excel_service.py      # Microsoft Graph API integration & Excel client
```

---

## 📊 Excel Workbook Structure

The bot is designed to work with an Excel workbook (`.xlsx`) on OneDrive containing the following Excel Tables:

| Table Name | Description |
|---|---|
| `ExpenseCategory` | List of expense categories (e.g. *Food, Transport, Utilities, etc.*) |
| `Accounts` | List of accounts/payment methods (e.g. *Checking, Credit Card, Cash, etc.*) |
| `Transactions` | Table where expenses are appended with columns: <br>`[Date, Description, Type, Category, From Account, To Account, Amount, Target Amount, ...]` |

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

### 7. Run with Docker & Docker Compose

You can build and run Expense Buddy in a Docker container:

```bash
# Build and run in detached mode
docker compose up --detach --build

# View container logs
docker compose logs -f

# Stop the container
docker compose down
```

The container automatically mounts a persistent Docker volume `expense_buddy_data` to `/app/data`, which stores `.msal_token_cache.bin` and `bot.log` so your authentication state persists across container rebuilds and CI/CD deployments.

---

## 💬 Bot Usage

### Log an Expense
In any Discord channel the bot has access to:

```text
!exp Coffee 4.50
```
or log with a specific past date directly:
```text
!exp Coffee 4.50 2026-10-18
!exp yesterday Lunch at Chipotle 12.50
!exp 15.00 Team dinner 2d
```
or use the slash command:
```text
/exp amount:25.00 description:Groceries date:2026-10-18
```

1. The bot displays an interactive embed with dropdowns.
2. If you want to change the date, click the **📅 Date** button to type any date in a modal popup.
3. Select your **Expense Category** and **Account** (dropdowns disappear once chosen).
4. Click **Confirm Expense**.
5. The transaction is inserted into Excel at its exact chronological place!

### Refresh Categories & Accounts
If you add or rename categories/accounts in Excel:

```text
!sync
```

---

## 🛠️ Troubleshooting

- **400 Bad Request on Graph API**: Ensure you are using Delegated authentication (Device Code Flow). Personal OneDrive accounts do not support client credentials (application-only) flow.
- **Bot doesn't respond to `!exp`**: Ensure **Message Content Intent** is toggled ON in the [Discord Developer Portal](https://discord.com/developers/applications) -> Bot -> Privileged Gateway Intents.
- **Token expiration**: Tokens are automatically refreshed using the cached refresh token in `.msal_token_cache.bin`.

---
name: expense-buddy
description: >-
  Use this skill whenever working on Expense Buddy, including developing, debugging,
  testing, running, or deploying the Discord bot, the FastAPI HTMX web viewer portal,
  or the Microsoft 365 Excel Graph API sync services.
---

# Expense Buddy Development & Operations Runbook

Expense Buddy is an interactive personal finance system consisting of:
1. **Discord Bot** (`discord.py`): Interactive slash commands (`/expense`, `/income`, `/transfer`, `/setup`, `/sync`) with dynamic dropdowns and modals.
2. **Web Viewer Portal** (`FastAPI` + `Jinja2` + `HTMX`): Perspective-aware dashboard for non-admin viewers and admin with account scoping and debounced live search.
3. **Office 365 Excel Sync** (`Microsoft Graph API` + `MSAL`): Reads and writes transactions chronologically directly into OneDrive Excel workbooks.

---

## 📁 Repository Layout (`src/` Architecture)

```text
expense-buddy/
├── .env                              # Credentials (DISCORD_BOT_TOKEN, MS_CLIENT_ID, etc.)
├── Dockerfile                        # Multi-service container image definition (PYTHONPATH=/app)
├── docker-compose.yml                # Microservice orchestration for bot and web services
├── pyproject.toml                    # Package metadata and dependencies
├── requirements.txt                  # Python runtime dependencies
├── data/                             # Local volume: .msal_token_cache.bin & bot.log (git-ignored)
│
├── src/
│   ├── core/                         # Cross-cutting foundational modules
│   │   ├── config.py                 # Environment configuration (BASE_DIR, DATA_DIR, etc.)
│   │   ├── formatting.py             # Currency & number formatting (format_currency_amount, etc.)
│   │   └── utils.py                  # Date parsing (parse_date_input), Excel serial arithmetic
│   │
│   ├── services/                     # External integration services (Single Responsibility)
│   │   ├── msal_auth.py              # MSAL Device Code Flow & token cache persistence
│   │   ├── graph_client.py           # Authenticated Microsoft Graph API HTTP wrapper
│   │   └── excel_service.py          # High-level Excel tables, caching, & row insertion facade
│   │
│   ├── bot/                          # Discord Bot application
│   │   ├── main.py                   # Bot client initialization, on_ready, and Cog loader
│   │   ├── cogs/                     # Discord slash command groups
│   │   │   ├── setup.py              # /setup command & Microsoft login link view
│   │   │   ├── transactions.py       # /expense, /income, /transfer commands & async handlers
│   │   │   └── sync.py               # /sync on-demand cache refresh command
│   │   └── ui/                       # Discord interactive UI components
│   │       ├── expense_view.py       # ExpenseView dropdowns & DateModal
│   │       ├── income_view.py        # IncomeView dropdowns & IncomeDateModal
│   │       └── transfer_view.py      # TransferView cross-currency flows & TargetAmountModal
│   │
│   └── web/                          # FastAPI & HTMX Web Portal
│       ├── app.py                    # App factory (create_app), session middleware & router inclusion
│       ├── deps.py                   # Shared dependency injection (ExcelService instance)
│       ├── helpers.py                # compute_currency_totals & filter_and_paginate_transactions
│       ├── templates.py              # Jinja2Templates instance & custom formatting filters
│       ├── routes/                   # Modular route handlers
│       │   ├── auth.py               # /login and /logout endpoints
│       │   └── dashboard.py          # / dashboard & /partials/accounts, /partials/transactions
│       └── templates/                # Jinja2 HTML templates & partials
│
└── tests/                            # Test suite
    ├── conftest.py                   # Sys.path configuration
    ├── unit/                         # Fast isolated unit tests
    │   ├── test_formatting.py        # Currency symbols and numbers
    │   ├── test_utils.py             # Date parsing & Excel serial conversion
    │   └── test_web_helpers.py       # Currency totals & transaction pagination
    └── integration/                  # Live OneDrive / Excel workbook verification
        ├── test_excel.py             # Microsoft Graph connection & table discovery
        └── test_account_types.py     # Live account classification test
```

---

## 🛠️ Common Workflows & Commands

### 1. Environment & Dependencies
- Virtual environment: `.venv`
- Always run commands using `.venv/bin/python` or `.venv/bin/pip`.
- Install dependencies:
  ```bash
  .venv/bin/pip install -r requirements.txt
  ```

### 2. Running Unit Tests
Always run unit tests before and after making code changes:
```bash
.venv/bin/python3 -m unittest discover -s tests/unit
```

### 3. Testing Live Excel & Account Classifications
To verify Microsoft Graph connection, OneDrive workbook discovery, and table classifications:
```bash
# Verify Microsoft Graph connection & tables
.venv/bin/python3 tests/integration/test_excel.py

# Verify live account classifications (Current, Receivable, Payable, Saving)
.venv/bin/python3 tests/integration/test_account_types.py
```

### 4. Running the Discord Bot Locally
```bash
.venv/bin/python3 -m src.bot.main
```
Logs are automatically written to `data/bot.log` and printed to `stdout`.

### 5. Running the Web Viewer Portal Locally
```bash
uvicorn src.web.app:app --host 0.0.0.0 --port 8000 --reload
```
Access in browser at `http://localhost:8000`.

### 6. Running with Docker Compose
```bash
# Build and run in background
docker compose up --detach --build

# Check status
docker compose ps

# View logs
docker compose logs -f
```

---

## 🔑 Key Architectural Concepts & Invariants

### 1. Excel Workbook Tables
The Excel sheet in OneDrive requires the following tables:
- `ExpenseCategory`: Single-column table with expense categories.
- `IncomeCategory`: Single-column table with income categories.
- `TransferCategory`: Single-column table with transfer categories.
- `Accounts`: `[Account Name, Currency, Initial, Total In, Total Out, Current Balance, Description, Viewer]`
- `Transactions`: `[Date, Description, Type, Category, From Account, To Account, Amount, Target Amount, ...]`
- `Viewers`: `[Username, Password]` for web portal authentication.
- `CurrentTable`, `RecievableTable`, `PayableTable`, `SavingTable`: Account classification tables.

### 2. Date Serialization & Chronological Placement
- Excel stores dates as serial numbers (days since December 30, 1899).
- When logging transactions (`src/services/excel_service.py`), older dates are inserted at their exact chronological row index rather than simply appended to the end of the table. This keeps calculated columns accurate.
- Use `parse_serial_date` and `excel_serial_to_date` in `src.core.utils`.

### 3. Discord UI Limits & Rules
- **Dropdown Limits**: Discord allows a maximum of 25 options per `discord.ui.Select`. Account selection splits into two dropdowns: the first displays the top recently used accounts (`⚡ Recent Accounts...`), and the second displays the remaining accounts (`📂 Other Accounts...`).
- **Action Row Limit**: Discord messages have a strict maximum limit of **5 component rows**.
  - Dropdowns and buttons are sequenced and dynamically rebuilt (`rebuild_items()`).
  - Chosen dropdowns are collapsed to conserve rows.
- **Cross-Currency Transfers**: If source and destination accounts use different currencies, require the user to explicitly input the target amount via `TargetAmountModal`.

### 4. Web Portal Perspective Rules
- **Non-Admin Viewers**:
  - Only see accounts assigned to them in the `Accounts` table.
  - **Receivable Accounts** (IOUs): Positive balance means they owe money (labeled **Amount Due**, colored **Red**).
  - Negative values are converted to positive displays with clear badge status pills.
- **Admin**:
  - Sees all accounts across the entire workbook.
  - Standard balance directions apply (Receivables are assets, Payables are liabilities).

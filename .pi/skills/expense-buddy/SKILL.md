---
name: expense-buddy
description: >-
  Use this skill whenever working on Expense Buddy, including developing, debugging,
  testing, running, or deploying the Discord bot, the FastAPI HTMX web viewer portal,
  or the Microsoft 365 Excel Graph API sync services.
---

# Expense Buddy Development & Operations Runbook

Expense Buddy is an interactive personal finance system consisting of:
1. **Discord Bot** (`discord.py`): Interactive slash commands (`/expense`, `/income`, `/transfer`, `/setup`, `/sync`, `/setting timezone`) with dynamic dropdowns and modals.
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
│   │   │   ├── sync.py               # /sync on-demand cache refresh command
│   │   │   └── settings.py           # /setting timezone configuration command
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
└── tests/                            # pytest integration suite (workbook copy only)
    ├── conftest.py                   # Fixtures: workbook_path, service, marker
    ├── workbook_path.py              # Path resolution + production-workbook guard
    ├── test_harness.py               # Guard/resolver tests (no credentials needed)
    └── integration/                  # Live Microsoft Graph / Excel verification
        ├── test_workbook_contract.py # Tables, column positions, categories, rates
        ├── test_classification.py    # One classification per account, perspective flags
        ├── test_web_reads.py         # Totals/analytics reconcile against the workbook
        └── test_write_paths.py       # Expense/income/transfer appends (marked `write`)
```

---

## 🧭 Engineering Workflow & Project Rules

`AGENTS.md` at the repository root is the always-loaded source of truth. The following rules from it are mandatory and complement this runbook:

- **Package layout**: Keep the `src/` layout intact. Never add loose code, test scripts, or compatibility shims to the repository root.
- **Imports**: All intra-project imports must be absolute package imports (e.g. `from src.core import config`).
- **Feature work**: Before implementing a feature, create a `.md` plan listing the features, modules/files created or changed, each module's purpose, data flow, and a step-by-step plan. Do not start implementation until the plan is approved, and implement one verified step at a time.
- **Bug fixes**: First explain the root cause and which code is affected, propose multiple solutions, and only make changes after a solution is approved.
- **Tests**: Do not write tests unless explicitly requested. When tests are changed or expected, follow the unit and integration commands below.
- **Blocking I/O**: Always wrap blocking Excel/Graph calls in `asyncio.to_thread(...)` when called from async bot code.
- **Web portal**: Keep route handlers focused and modular in `src/web/routes/`, and return partial HTML fragments from `src/web/templates/partials/` for HTMX endpoints.

---

## 🛠️ Common Workflows & Commands

### 1. Environment & Dependencies
- Virtual environment: `.venv`
- Always run commands using `.venv/bin/python` or `.venv/bin/pip`.
- Install dependencies:
  ```bash
  .venv/bin/pip install -r requirements.txt
  ```

### 2. Running the Integration Test Suite
Run the suite before and after making code changes:
```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python3 -m pytest
.venv/bin/python3 -m pytest -m "not write"   # read-only subset
```

### 3. Test Workbook Setup & Safety Guarantees
The suite runs against a throwaway copy of the workbook, never the production one:
```bash
cp .env.test.example .env.test   # then set TEST_EXCEL_FILE_PATH to the copy
```
- Duplicate the live `.xlsx` in OneDrive once and keep all tables. The filename **must differ** from `EXCEL_FILE_PATH`.
- The guard in `tests/workbook_path.py` aborts the session (`pytest.exit`) when the test path equals the production path **or** shares its filename — `clean_onedrive_path` leaves folder prefixes in place, so filename comparison is what catches `/Documents/Expenses.xlsx` vs `Expenses.xlsx`.
- No `.env.test` → every integration test skips with `set TEST_EXCEL_FILE_PATH in .env.test to run integration tests`. A skipped run is **not** a pass.
- Expired MSAL cache → skip with an instruction to run `python -m src.bot.main` once; the suite never starts a device login.
- `@pytest.mark.write` tests append `[TEST] <marker>` rows to the copy. `graph_client` has no delete call, so they persist for manual cleanup in Excel.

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

### 3. Discord UI Limits & Account Dropdowns
- **Dual Dropdown Splitting**:
  - **Dropdown 1 (`⚡ Recent Accounts...`)**: Displays the top 10 most recently used accounts, filtered by transaction type (`Expense` paid-from, `Income` deposit-to, `Transfer` source/dest).
  - **Dropdown 2 (`📂 Other Accounts...`)**: Displays all remaining accounts not in Dropdown 1.
- **Discord 400 Prevention (Empty Select Guard)**:
  - Discord select menus **must have between 1 and 25 items**. Never instantiate or add a `discord.ui.Select` with an empty options list.
  - If `rest_accounts` is empty (all accounts were recent), render only a single dropdown (`account_select`).
  - If `recent_accounts` is empty (e.g. brand new sheet), fall back to a single dropdown if `len(accounts) <= 25`, or split evenly only if `> 25`.
- **Action Row Limit**: Discord messages have a strict maximum limit of **5 component rows**.
  - Dropdowns and buttons are sequenced and dynamically rebuilt (`rebuild_items()`).
  - Chosen dropdowns are collapsed to conserve rows.
- **Cross-Currency Transfers**: If source and destination accounts use different currencies, require the user to explicitly input the target amount via `TargetAmountModal`.

### 4. Web Portal Perspective Rules
- **Non-Admin Viewers**:
  - Only see accounts assigned to them in the `Accounts` table.
  - **Receivable Accounts** (IOUs): Positive balance means they owe money (labeled **Amount Due**, colored **Red**).
  - **Payable Accounts**: Treated like receivables in the viewer portal: a positive balance is **Amount Due** (colored **Red**) and a negative balance is **Credit / Overpaid** (colored **Green**). Only analytics differs: payables are liabilities while receivables are assets.
  - Negative values are converted to positive displays with clear badge status pills.
- **Admin**:
  - Sees all accounts across the entire workbook.
  - Payables use normal account semantics (positive **Available**, negative **Overdrawn**). Analytics treats Payable as a liability and Current/Receivable/Saving as assets.

### 5. In-Memory Caching & Table Invalidation
- `ExcelService._table_rows_cache` caches raw table rows with a 30-second TTL to keep interactions fast.
- Writing any transaction (`add_expense_transaction`, etc.) must invalidate `self._table_rows_cache.pop("Transactions", None)`.
- Invoking `/sync` (`refresh_cache()`) must clear `self._table_rows_cache.clear()` to force fresh workbook reads.

### 6. Mock Data & Privacy Rules for Tests
- **Never use real personal data**: Never hardcode real bank names, personal IOU names, usernames, or live account names from the user's Excel sheet into unit tests, documentation, or code examples.
- **Use synthetic fixtures**: Always use generic placeholder names in tests and examples:
  - Accounts: `"Bank Alpha"`, `"Bank Beta"`, `"Savings Account"`, `"Credit Card"`, `"Cash Wallet"`, `"Personal Loan"`
  - Users: `"alice"`, `"bob"`, `"viewer1"`
  - Categories: `"Groceries"`, `"Utilities"`, `"Salary"`

### 7. Slash Command Architecture (Single Command per Operation)
- **Strictly One Command per Operation**: Every bot feature has exactly one dedicated slash command.
- **No Command Aliases**: Never create alias command groups or secondary shortcut commands for the same operation (e.g. use strictly `/setting timezone`, never create aliases like `/settings` or `/timezone`).

### 8. Timezone Management & Date Evaluation
- Bot dates default to the configured local timezone stored persistently in `data/settings.json`.
- Users view or update the timezone solely via `/setting timezone [timezone]`.
- All transaction views (`ExpenseView`, `IncomeView`, `TransferView`) evaluate today's default date using `get_current_date()` from `src.core.utils`.


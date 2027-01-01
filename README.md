# Expense Buddy 🤖💸

A personal finance tracker backed by a local SQLite ledger, with a Discord bot and a FastAPI + HTMX web portal.

## ✨ Features

- **Discord bot**: `/expense`, `/income`, `/transfer`, `/budget`, `/setting timezone` with dropdowns, account pickers and confirmation views.
- **Web portal**: session login, per-viewer account scoping, searchable transaction history, financial analytics (budget card, category breakdown, monthly cash flow, net worth, drill-downs) and an **admin master-data UI** at `/admin`.
- **SQLite source of truth**: balances, budgets and EUR conversions are derived in Python from the ledger (`src/services/ledger.py`); no spreadsheet formula columns, no Graph/OneDrive calls.
- **Combined process**: one entrypoint (`python -m src.main`) runs the Discord bot and the web portal together; one Docker service.
- **Monthly budgets**: budgets live in the `budgets` table and reset each month (no carry-over).

## 📁 Project Structure

```text
src/core/          config.py · formatting.py · money.py · utils.py
src/services/      db.py · orm.py · repository.py · ledger.py · passwords.py · errors.py
src/models/        account.py · transaction.py · perspective.py · analytics.py
src/bot/           main.py · cogs/{transactions,budget,settings}.py · ui/
src/web/           app.py · deps.py · helpers.py · history.py · analytics_service.py
                   routes/{auth,dashboard,analytics,admin}.py · templates/
src/main.py        combined bot + web portal entrypoint
tools/seed_dev.py  deterministic dev mock-data seeder
alembic/           schema migrations
tests/fixtures/    SQL scenario fixtures for integration tests
data/              expense.db · settings.json · bot.log   (git-ignored)
```

## 🚀 Setup & Installation

### 1. Prerequisites

- Python 3.10+ (the included Docker image uses 3.12)
- A Discord bot token

### 2. Clone and Setup Virtual Environment

```bash
git clone <repo-url>
cd expense-buddy
python3 -m venv .venv
source .venv/bin/activate
.venv/bin/pip install -r requirements.txt
```

### 3. Configure Environment Variables

Create `.env` (see `.env.example`):

```bash
# SQLite database file (defaults to DATA_DIR/expense.db)
# DB_PATH=data/expense.db

# Discord
DISCORD_BOT_TOKEN=your_discord_bot_token_here

# Web portal
WEB_HOST=0.0.0.0
WEB_PORT=8000
SESSION_SECRET=change-this-to-a-long-random-string
```

### 4. Prepare the Database

Apply the Alembic migrations:

```bash
DB_PATH=data/expense.db .venv/bin/alembic upgrade head
```

Seed viewers, accounts, categories, currencies and transactions from the admin UI or a SQLite backup. For local development without real data, use the mock-data seeder below.

### 5. Local Dev Mock Data

```bash
.venv/bin/python3 -m tools.seed_dev --db-path data/expense.dev.db --replace
DB_PATH=data/expense.dev.db .venv/bin/python3 -m src.main
```

Creates a deterministic generic database (`data/expense.dev.db`): 3 viewers (`admin/admin`, `alice/alice`, `bob/bob`), 8 accounts across EUR/INR/USD, categories, aliases, monthly budgets for the last 3 months and 6 months of transactions (~236 rows including cross-currency transfers). The seeder refuses to overwrite production `data/expense.db`.

## ▶️ Running

### Combined bot + portal (recommended)

```bash
.venv/bin/python3 -m src.main
```

This starts the Discord bot and the FastAPI portal in one asyncio process (shared `ExpenseRepository`), listening at `WEB_PORT` (default `http://localhost:8000`).

### Standalone surfaces (development)

```bash
# Web portal → http://localhost:8000
uvicorn src.web.app:app --host 0.0.0.0 --port 8000 --reload

# Discord bot only
.venv/bin/python3 -m src.bot.main
```

### Docker

```bash
docker compose up --detach --build
docker compose logs -f
```

`docker-compose.yml` runs a single `app` service (`python -m src.main`) using the `expense_buddy_data` volume for `/app/data` (SQLite database, settings, logs).

## 🌐 Web Portal

- Viewers log in with their username/password (stored as PBKDF2 hashes in the `viewers` table) and see only accounts assigned to them (`accounts.viewer`).
- The `admin` user sees all accounts, can open `/analytics`, and can manage master data at `/admin`: accounts, categories, currencies/rates, viewers and description aliases.
- All mutations show a flash notice or error message.

## 💬 Discord Commands

- `/expense amount description [date]` — log an expense.
- `/income amount description [date]` — log an income.
- `/transfer amount description [from] [to] [date] [target_amount]` — transfer between accounts.
- `/budget [amount] [month]` — set the monthly allowance (supports expressions like `500+100`) or show the month's allowance/spent/left; budgets reset monthly.
- `/setting timezone [timezone]` — view or change the timezone used for dates.

## 💾 Data & Backups

`data/expense.db` is the single source of truth.

```bash
# Safe backup while the app is stopped
sqlite3 data/expense.db ".backup data/expense-backup-$(date +%F).db"

# Verify backup
sqlite3 data/expense-backup.db "PRAGMA integrity_check;"
```

Schema changes are managed with Alembic:

```bash
alembic upgrade head                 # apply pending migrations
alembic revision --autogenerate -m "describe change"
```

## 🧪 Testing

```bash
.venv/bin/python3 -m pytest tests/ -q
```

Integration tests cover the analytics budget contract, receivable running-balance colours and description aliases. Each test builds its own temporary SQLite database from the ORM schema and seeds it by executing a scenario `.sql` file in `tests/fixtures/`; expected figures are hand-computed.

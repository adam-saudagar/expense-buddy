---
name: expense-buddy
description: >-
  Use this skill whenever working on Expense Buddy, including developing, debugging,
  testing, running, or deploying the Discord bot, the FastAPI HTMX web viewer portal,
  or its SQLite repository and ledger services.
---

# Expense Buddy Runbook

Personal finance system backed by a local SQLite ledger shared by:

1. **Discord bot** (`discord.py`): `/expense`, `/income`, `/transfer`, `/budget`, `/setting timezone` — slash commands with dropdowns and modals.
2. **Web portal** (`FastAPI` + `Jinja2` + `HTMX`): perspective-aware dashboard, analytics and admin master-data UI at `/admin`.

Repo rules (src/ layout, absolute imports, a GitHub issue before implementation, root cause before fix, no unsolicited tests, modular routes, privacy fixtures) live in `AGENTS.md`, which is always loaded. This runbook covers only what `AGENTS.md` does not.

---

## 📁 Layout

```text
src/core/          config.py · formatting.py · money.py · utils.py
src/services/      db.py · orm.py · repository.py · ledger.py · passwords.py · errors.py
src/models/        account.py · transaction.py · perspective.py · analytics.py
src/bot/           main.py · cogs/{transactions,budget,settings}.py
                   ui/{expense,income,transfer}_view.py
src/web/           app.py · deps.py · helpers.py · history.py · templates.py · analytics_service.py
                   routes/{auth,dashboard,analytics,admin}.py
                   templates/{base,dashboard,analytics,admin,login}.html · templates/partials/
src/main.py        combined Discord bot + uvicorn entrypoint
tools/seed_dev.py  deterministic dev mock-data seeder (dev only)
alembic/           env.py · versions/   (schema migrations)
tests/fixtures/    analytics.sql · running_balance.sql · aliases.sql
data/              expense.db · settings.json · bot.log   (git-ignored)
```

**Boundaries:** `ExpenseRepository` is the only facade web/bot use; SQLAlchemy lives in `src/services/{db,orm,repository}.py`; ledger math lives in `src/services/ledger.py`.

---

## 🛠️ Commands

```bash
# Dependencies
.venv/bin/pip install -r requirements.txt

# Apply schema migrations (DB_PATH defaults to data/expense.db)
.venv/bin/alembic upgrade head

# Dev mock database (separate from production data/expense.db)
.venv/bin/python3 -m tools.seed_dev --db-path data/expense.dev.db --replace
DB_PATH=data/expense.dev.db .venv/bin/python3 -m src.main

# Combined bot + web portal (single process, Docker entrypoint)
.venv/bin/python3 -m src.main

# Standalone surfaces for dev
uvicorn src.web.app:app --host 0.0.0.0 --port 8000 --reload
.venv/bin/python3 -m src.bot.main

# Docker (one service)
docker compose up --detach --build
docker compose logs -f

# Tests
.venv/bin/python3 -m pytest tests/ -q
```

---

## 🔑 Invariants

### 1. SQLite schema & migrations

- Tables: `accounts`, `categories`, `transactions`, `budgets`, `currencies`, `viewers`, `description_aliases`, tracked by Alembic (`alembic_version`).
- `accounts` holds only `id`, `name` (unique), `currency`, `kind` (`current|receivable|payable|saving`), `description`, `viewer` — **no opening_balance column**. Non-zero openings are `transfer` rows (`category=Initial`, positive credits the account, negative debits it, dated at the earliest transaction date).
- `transactions`: `id`, ISO `date`, `description`, `kind` (`expense|income|transfer`), `category_id`, nullable `from_account_id`/`to_account_id`, `amount > 0`, nullable `target_amount`. Expense rows keep only the source side, income rows only the destination, transfer rows both. **`target_amount` is set only on cross-currency transfers** (NULL for expenses, incomes and same-currency transfers); `ExpenseRepository.add_transaction` enforces this and requires a target when the two account currencies differ.
- `budgets(month PK 'YYYY-MM', allowance >= 0)`; `currencies(code PK, rate_to_eur > 0)` with EUR base = 1.0; `viewers(username unique, password_hash)` PBKDF2; `description_aliases(description PK, group_name)` (first row for a repeated description wins, matching ignores case/punctuation/trailing digits; aliased groups never fuzzy-merge).
- Schema changes: edit `src/services/orm.py`, generate `alembic revision --autogenerate`, keep the generated migration in its own commit.

### 2. Ledger rules

- `src/services/ledger.py` is the single accounting rule: receiving side credits `target_amount` when present and positive, otherwise `amount`; sending side debits `amount`; `account_effect` covers self-transfers; `derive_balance(total_in, total_out) = total_in - total_out`; `to_eur(amount, currency, rates)` divides by rate (fallback 1.0).
- Balances, total in/out, EUR conversions, budget spend and net worth are **derived**, never stored columns. `ExpenseRepository` computes view objects inside the SQLAlchemy session; templates/bot never see ORM rows.
- **Budgets reset monthly**: `budget_left = allowance − that month's expense spend in EUR`. Unused allowance does not roll over. `/budget amount [YYYY-MM]` sets it; `/budget` without amount shows status.
- Foreign keys are ON; SQLite runs in WAL mode with `busy_timeout=5000`. Writes are real immediately — there is no cache to invalidate.

### 3. Discord UI limits

- **Empty select guard:** a `discord.ui.Select` must have 1–25 options. Never instantiate one with an empty list (HTTP 400).
  - `rest_accounts` empty (all recent) → render only `account_select`.
  - `recent_accounts` empty (new database) → single dropdown if `len(accounts) <= 25`, otherwise split evenly.
- **5 action rows max** per message. Dropdowns and buttons are sequenced and rebuilt via `rebuild_items()`; chosen dropdowns collapse to conserve rows.
- **Cross-currency transfers:** when source and destination currencies differ, require an explicit target amount via `TargetAmountModal`.
- No `/setup` or `/sync` commands.

### 4. Web portal perspective rules

- **Non-admin viewer:** sees only accounts assigned to them in `accounts.viewer`; receivable (IOU) positive balance = **Amount Due** red; payable treated like receivable here (positive **Amount Due** red, negative **Credit / Overpaid** green); only analytics differs (payables liabilities, receivables assets); negative values flipped positive with pill.
- **Admin:** sees all accounts; payables normal semantics (positive **Available**, negative **Overdrawn**); analytics counts Current/Receivable/Saving as assets and Payable as a liability; admin-only `/admin` master data UI; viewer gets redirected away.
- Login compares PBKDF2 hashes via `repository.authenticate_viewer`.
- Write routes catch `RepositoryError` (`ValidationError`/`NotFoundError`/`ConflictError`) and redirect with flash messages; unexpected exceptions remain 500s.

### 5. Timezone

Bot dates come from `get_current_date()` / `get_current_datetime()` in `src.core.utils`, resolved against the timezone persisted in `data/settings.json`. Users change it only via `/setting timezone`.

### 6. Fixtures & dev data

- Integration tests seed their own temp SQLite DBs by executing `tests/fixtures/{analytics,running_balance,aliases}.sql` after `Base.metadata.create_all`; `tests/conftest.py` is only a small `executescript` runner. Keep expected figures hand-computed in the test comments.
- `python -m tools.seed_dev --db-path data/expense.dev.db --replace` creates generic deterministic mock data for local UI/bot work; dev logins are `admin/admin`, `alice/alice`, `bob/bob`. It refuses to overwrite production `data/expense.db` and its default path is `data/expense.dev.db`.

### 7. Analytics date range

The spend chart (donut + category list) is filtered by **one** range at a time, held in the page's JS state (`currentSelectedRange`, `currentStartDate`, `currentEndDate`) and in the URL when it comes from a reload:

- Presets: `this_month`, `last_month`, `ytd`, plus a `YYYY-MM` month picker. `3m` and `all` were removed (issue #37) — they now fall through to this month's window, which is `resolve_date_range`'s documented fallback for any key it does not know.
- Custom range: both `start_date` and `end_date` are required. `resolve_date_range` ignores a half-open pair, so Apply does nothing until both are filled; a reversed pair is swapped rather than rejected.
- Applying a custom range deselects the pills and sets `selected_range = "custom"`; clicking a pill clears the custom dates. The picker keeps its values while you drill in.
- Drill-down links carry the window: `loadCategoryDrilldown` appends `start_date`/`end_date` when custom, `_drilldown_query` in `routes/analytics.py` then keeps them across the group drill-in and its back link.

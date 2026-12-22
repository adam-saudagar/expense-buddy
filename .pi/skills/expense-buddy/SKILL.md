---
name: expense-buddy
description: >-
  Use this skill whenever working on Expense Buddy, including developing, debugging,
  testing, running, or deploying the Discord bot, the FastAPI HTMX web viewer portal,
  or the Microsoft 365 Excel Graph API sync services.
---

# Expense Buddy Runbook

Personal finance system with three surfaces:

1. **Discord bot** (`discord.py`): `/expense`, `/income`, `/transfer`, `/setup`, `/sync`, `/setting timezone` — slash commands with dropdowns and modals.
2. **Web portal** (`FastAPI` + `Jinja2` + `HTMX`): perspective-aware dashboard with account scoping, analytics, and debounced live search.
3. **Excel sync** (`Microsoft Graph` + `MSAL`): reads and writes transactions chronologically into OneDrive workbooks.

Repo rules (src/ layout, absolute imports, a GitHub issue before implementation, root cause before fix, no unsolicited tests, `asyncio.to_thread` for Excel/Graph, modular routes, privacy fixtures) live in `AGENTS.md`, which is always loaded. This runbook covers only what `AGENTS.md` does not.

---

## 📁 Layout

```text
src/core/          config.py · formatting.py · utils.py
src/services/      msal_auth.py · graph_client.py · excel_service.py
src/bot/           main.py · cogs/{setup,transactions,sync,settings}.py
                   ui/{expense,income,transfer}_view.py
src/web/           app.py · deps.py · helpers.py · history.py · templates.py · analytics_service.py
                   routes/{auth,dashboard,analytics}.py
                   templates/{base,dashboard,analytics,login}.html · templates/partials/
data/              .msal_token_cache.bin · settings.json · bot.log   (git-ignored)
```

**Facade rule:** `excel_service.ExcelService` is the only module allowed to import `graph_client`. Cogs, views, routes and templates go through it.

---

## 🛠️ Commands

```bash
# Dependencies
.venv/bin/pip install -r requirements.txt

# Discord bot (logs to data/bot.log and stdout)
.venv/bin/python3 -m src.bot.main

# Web portal → http://localhost:8000
uvicorn src.web.app:app --host 0.0.0.0 --port 8000 --reload

# Docker
docker compose up --detach --build
docker compose ps
docker compose logs -f
```

---

## 🔑 Invariants

### 1. Excel workbook tables

The OneDrive sheet requires these tables:

- `ExpenseCategory`, `IncomeCategory`, `TransferCategory` — single-column category lists.
- `Accounts`: `[Account Name, Currency, Initial, Total In, Total Out, Current Balance, Description, Viewer]`
- `Transactions`: `[Date, Description, Type, Category, From Account, To Account, Amount, Target Amount, ...]`
- `Viewers`: `[Username, Password]` for portal auth.
- `DescriptionAliases` (optional): `[Description, Group]` — folds description variants into one row in the category drill-down, so `McD` can show under `McDonald's`. Matching ignores case, punctuation and trailing digits; the first row wins for a repeated `Description`, and an aliased group never fuzzy-merges with anything else. A workbook without this table is fine — the drill-down falls back to grouping by description similarity (`group_by_description`).
- `CurrentTable`, `RecievableTable`, `PayableTable`, `SavingTable` — account classifications.

**Every column position lives in `src/models/columns.py`** (`ACCOUNTS`, `TRANSACTIONS`, ...). Graph returns a table row as a plain list, so every read is positional: declare a new table's map there and nowhere else, and read it with `cell(row, MAP["key"])`. That is what keeps a column inserted in Excel from silently shifting a balance into the wrong field (see #8) — if the workbook's order changes, that module is the single place to correct it.

> **`RecievableTable` is spelled that way in the workbook — do not correct it.** See the comment in `get_account_types()`.

### 2. Date serialization & chronological placement

- Excel stores dates as serial numbers (days since 1899-12-30). Use `parse_serial_date` / `excel_serial_to_date` in `src.core.utils`.
- Older-dated transactions are inserted at their exact chronological row index rather than appended, so calculated columns stay correct. That logic lives in `src/services/excel_service.py` — any new write path must go through it, or balance columns drift.

### 3. Discord UI limits

- **Empty select guard:** a `discord.ui.Select` must have 1–25 options. Never instantiate one with an empty list (HTTP 400).
  - `rest_accounts` empty (all recent) → render only `account_select`.
  - `recent_accounts` empty (new sheet) → single dropdown if `len(accounts) <= 25`, otherwise split evenly.
- **5 action rows max** per message. Dropdowns and buttons are sequenced and rebuilt via `rebuild_items()`; chosen dropdowns collapse to conserve rows.
- **Cross-currency transfers:** when source and destination currencies differ, require an explicit target amount via `TargetAmountModal`.

### 4. Web portal perspective rules

- **Non-admin viewer:**
  - Sees only accounts assigned to them in `Accounts.Viewer`.
  - **Receivable (IOU):** positive balance = they owe money → **Amount Due**, red.
  - **Payable:** treated like a receivable here — positive = **Amount Due** (red), negative = **Credit / Overpaid** (green). Only analytics differs: payables are liabilities, receivables assets.
  - Negative values are flipped to positive with a status pill.
- **Admin:** sees the whole workbook. Payables use normal semantics (positive **Available**, negative **Overdrawn**); analytics counts Current/Receivable/Saving as assets and Payable as a liability.

### 5. Caching & invalidation

`get_table_rows()` caches rows per table with a **30-second TTL** (`_table_rows_cache`). Everything else is cached until told otherwise:

- Writing a transaction (`add_expense_transaction`, `add_income_transaction`, …) must `self._table_rows_cache.pop(<table>, None)`.
- `/sync` → `refresh_cache()` clears `_table_rows_cache` and force-refreshes categories, income/transfer categories, accounts, currencies and exchange rates.
- **Gap:** `refresh_cache()` leaves `_account_types_cache` and `_columns_cache` stale — after editing classification tables or columns, restart instead of `/sync` (documented in its docstring).

### 6. Timezone

Bot dates come from `get_current_date()` / `get_current_datetime()` in `src.core.utils`, resolved against the timezone persisted in `data/settings.json`. Users change it only via `/setting timezone`.

### 7. Analytics date range

The spend chart (donut + category list) is filtered by **one** range at a time, held in the page's JS state (`currentSelectedRange`, `currentStartDate`, `currentEndDate`) and in the URL when it comes from a reload:

- Presets: `this_month`, `last_month`, `ytd`, plus a `YYYY-MM` month picker. `3m` and `all` were removed (issue #37) — they now fall through to this month's window, which is `resolve_date_range`'s documented fallback for any key it does not know.
- Custom range: both `start_date` and `end_date` are required. `resolve_date_range` ignores a half-open pair, so Apply does nothing until both are filled; a reversed pair is swapped rather than rejected.
- Applying a custom range deselects the pills and sets `selected_range = "custom"`; clicking a pill clears the custom dates. The picker keeps its values while you drill in.
- Drill-down links carry the window: `loadCategoryDrilldown` appends `start_date`/`end_date` when custom, `_drilldown_query` in `routes/analytics.py` then keeps them across the group drill-in and its back link.

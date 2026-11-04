# Expense Buddy — Agent Guidelines & Instructions

This repository is an Office 365 Excel-synced expense tracking system with a Discord Bot and FastAPI HTMX Web Portal.

## 📐 Code Architecture & Packaging
- Always adhere to the modern **`src/` layout**:
  - `src/core/`: Configuration, formatting, and date/path utilities.
  - `src/services/`: MSAL authentication, Microsoft Graph HTTP client, and Excel workbook service facade.
  - `src/bot/`: Discord Bot client, cogs, and UI components.
  - `src/web/`: FastAPI app, routers (`routes/auth.py`, `routes/dashboard.py`), templates, and helpers.
  - `tests/`: Unit tests in `tests/unit/` and integration tests in `tests/integration/`.
  - `data/`: Local storage for token caches and logs (git-ignored).
- **Never** add loose code, test scripts, or compatibility shims to the root directory.
- All intra-project imports must use absolute package imports (e.g. `from src.core import config`).

## 🧪 Testing & Validation
- Run unit tests after modifying formatting, date parsing, or web helpers:
  ```bash
  .venv/bin/python3 -m unittest discover -s tests/unit
  ```
- Before pushing changes to Graph API or Excel logic, verify against the live workbook (using `PYTHONPATH=.`):
  ```bash
  PYTHONPATH=. .venv/bin/python3 tests/integration/test_excel.py
  PYTHONPATH=. .venv/bin/python3 tests/integration/test_account_types.py
  ```
- Don't write tests unless specified to write.
- **Privacy & Mock Data**: Never hardcode real personal bank names, IOU names, usernames, or live account names into unit tests or examples. Always use generic fixtures (`Bank Alpha`, `Cash Wallet`, `Credit Card`, `Savings Account`).

## 🤖 Discord Bot Guidelines
- Respect Discord's strict limits:
  - Max 25 items per `discord.ui.Select`. Never instantiate a `discord.ui.Select` with 0 options (triggers Discord HTTP 400).
  - Max 5 action rows per message.
- Strictly one command per operation: Never create command aliases or redundant shortcuts (e.g. use strictly `/setting timezone`, never create aliases like `/settings` or `/timezone`).
- Account Selection: Split accounts into `⚡ Recent Accounts...` (top 10 recent, filtered by command type) and `📂 Other Accounts...` (remaining). If all accounts are recent, render a single dropdown.
- Timezone & Dates: Always use `get_current_date()` and `get_current_datetime()` from `src.core.utils`. Users manage timezone via `/setting timezone`.
- Always use asynchronous wrappers (`asyncio.to_thread`) when invoking blocking Excel operations.

## 🌐 Web Portal Guidelines
- Preserve perspective-aware accounting rules in `src/web/helpers.py`.
- Keep route handlers focused and modular in `src/web/routes/`.
- Ensure HTMX endpoints return partial HTML fragments from `src/web/templates/partials/`.

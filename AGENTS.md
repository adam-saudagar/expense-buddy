# Expense Buddy — Agent Guidelines & Instructions

This repository is an Office 365 Excel-synced expense tracking system with a Discord Bot and FastAPI HTMX Web Portal.

## 🧰 Skills
- **`expense-buddy`** (`.pi/skills/expense-buddy/SKILL.md`): Load this skill for every development, debugging, testing, run, or deployment task in this repository. It contains the full `src/` architecture map, run commands, Excel/Graph invariants, Discord UI limits, web perspective rules, and caching behavior.

## 📐 Code Architecture & Packaging
- Always adhere to the modern **`src/` layout**:
  - `src/core/`: Configuration, formatting, and date/path utilities.
  - `src/services/`: MSAL authentication, Microsoft Graph HTTP client, and Excel workbook service facade.
  - `src/bot/`: Discord Bot client, cogs, and UI components.
  - `src/web/`: FastAPI app, routers (`routes/auth.py`, `routes/dashboard.py`), templates, and helpers.
  - `tests/`: Unit tests in `tests/unit/` and integration tests in `tests/integration/`.
  - `data/`: Local storage for token caches and logs (git-ignored).
- **Never** add loose code, test scripts, or compatibility shims to the root directory.
- Whenever writing a method always add comment doc explaing the input and output.
- All intra-project imports must use absolute package imports (e.g. `from src.core import config`).
- For features, always first create a .md file to plan with the following information.
  - List of features which will be implemented with detailed explaination.
  - What modules and files will be created/changed.
  - The purpose of each module and file.
  - How the data will flow between them.
  - Divide the implementation in multiple steps, and provide detailed plan for each step.
  - Don't start the implementation until an approval is given.
  - ONLY implement in steps and wait until the previous step is verified before moving to next steps.
- When fixing a bug, always first explain what is the cause of the bug, which part of the code effects and propose multiple solutions for it, make the changes only after a solution has been approved.

## 🧪 Testing & Validation
- Run the integration suite after modifying formatting, date parsing, web helpers, or any Graph/Excel logic:
  ```bash
  .venv/bin/pip install -r requirements-dev.txt
  cp .env.test.example .env.test   # then set TEST_EXCEL_FILE_PATH to a throwaway workbook copy
  .venv/bin/python3 -m pytest
  .venv/bin/python3 -m pytest -m "not write"   # read-only subset
  ```
- The full suite takes ~6 minutes: every assertion is a live Microsoft Graph round trip, and `get_table_rows` is deliberately force-refreshed so tests observe their own writes. Don't "fix" the runtime by removing `force_refresh` from the write-path tests.
- **The suite never touches the production workbook.** It runs against a throwaway copy named in `TEST_EXCEL_FILE_PATH`. If that path resolves to `EXCEL_FILE_PATH` (same path or same filename) the whole session aborts with `pytest.exit`. Writes append `[TEST]`-labelled rows to the copy only; `graph_client` has no delete call, so they stay there for manual cleanup.
- **No test workbook configured → the suite skips, not fails.** Skipped runs report `set TEST_EXCEL_FILE_PATH in .env.test to run integration tests`. Never report a skipped run as a pass. An expired MSAL token skips with an instruction to run the bot once, since the suite never prompts for login.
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

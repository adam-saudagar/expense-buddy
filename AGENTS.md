# Expense Buddy — Agent Guidelines & Instructions

This repository is an Office 365 Excel-synced expense tracking system with a Discord Bot and FastAPI HTMX Web Portal.

## 🧰 Skills
- **`expense-buddy`** (`.pi/skills/expense-buddy/SKILL.md`): Load this skill for every development, debugging, testing, run, or deployment task in this repository. It contains the full `src/` architecture map, run commands, Excel/Graph invariants, Discord UI limits, web perspective rules, and caching behavior.

## 📐 Code Architecture & Packaging
- Always adhere to the modern **`src/` layout**:
  - `src/core/`: Configuration, formatting, and date/path utilities.
  - `src/services/`: MSAL authentication, Microsoft Graph HTTP client, and Excel workbook service facade.
  - `src/bot/`: Discord Bot client, cogs, and UI components.
  - `src/web/`: FastAPI app, routers (`routes/auth.py`, `routes/dashboard.py`), templates, and helpers (`helpers.py`, `history.py`).
  - `data/`: Local storage for token caches and logs (git-ignored).
- **Never** add loose code, test scripts, or compatibility shims to the root directory.
- Whenever writing a method always add comment doc explaing the input and output.
- **No function that only forwards to another.** A wrapper must add a job the callee cannot do — the `asyncio.to_thread` hop, a log line, a name-to-index map — or it should not exist. If two signatures differ, change the caller in the same commit rather than keeping a pass-through in between.
- All intra-project imports must use absolute package imports (e.g. `from src.core import config`).
- **Track work as GitHub issues**, not as plan files in the repository. Open one with `gh issue create` before changing behaviour. Each issue states:
  - **Features**: what will be implemented and why, which modules and files are created or changed, the purpose of each, how data flows between them, and the implementation divided into steps.
  - **Bugs**: the root cause, which part of the code is affected, and 2–3 proposed solutions with their trade-offs.
  - **Record the chosen approach in the issue before writing code.** Don't start implementation until an approval is given.
  - ONLY implement in steps and wait until the previous step is verified before moving to next steps.
  - **Comment on the issue at every step that lands**, with `gh issue comment <id> --body-file <file>`. Each comment says what changed, why the approach moved if it did, and the evidence it was verified with — the figures checked, the command run, the test result. A correction to a claim already in the body goes in a comment rather than a silent edit, so the trail of decisions stays visible after the code has moved on. Cite code with a permalink, per the rule below.
  - **After committing and pushing, ask for the ticket to be closed**: comment the commit SHA and ask the human to close it. Never close it yourself, and never close a ticket whose work is still in the working tree.
  - Labels: priority is `must-fix`, `should-fix` or `nice-to-have`; type is `security`, `refactor` or `needs-verification`.
- **Never commit or push unless explicitly asked.** Leave every change in the working tree, show the diff, and wait for review. The human commits.
- **Never revert a change the human made.** If a change looks wrong, say what you think is wrong and ask about it — the reasoning behind it may not be visible in the diff.
- **Start every commit subject with the ticket**, as `#6 parse balances through one helper`. The subject is the only line visible in `git log --oneline` and on GitHub's commit list, so an id anywhere else is invisible. Tickets are closed by hand once you have asked, so no `Closes` keyword is needed. A commit spanning several tickets names each one. A commit that advances no ticket — a documentation, config or tooling change — carries no id; do not borrow one.
- **Cite code with a permalink, never a bare line number.** In issues, pull requests and review comments, link code as `[src/core/config.py:27](https://github.com/adam-saudagar/expense-buddy/blob/<full-sha>/src/core/config.py#L27)`; ranges use `#L8-L14`. Always use the full 40-character commit SHA of the commit the finding was written against, so the reference stays correct after the code changes. Gitignored files such as `.env` cannot be linked — name them in prose instead.

## 🧪 Testing & Validation
- **Exactly one automated test exists**: `tests/integration/test_analytics_contract.py`. Run it after touching `src/web/analytics_service.py`, `src/models/` or `src/services/excel_service.py`:
  ```bash
  .venv/bin/python3 -m pytest tests/ -q
  ```
- Its fixture is a pair of CSV sheets in `tests/fixtures/analytics/` (`accounts.csv`, `transactions.csv`), not a workbook. `tests/conftest.py` replaces **only** `get_table_rows`, so parsing, `Perspective` and analytics run for real — never stub anything above that seam.
- **The CSV cells are text; the loader in `conftest.py` restores Graph's types** (numeric cells to int/float, blanks to `""`, text as-is) and validates each header against `ACCOUNTS`/`TRANSACTIONS`. Do not "simplify" it away: a serial date read as the string `"46328"` takes `Transaction.from_row`'s string branch and every date filter then matches nothing while the test still appears to run.
- **Expected figures are hand-computed from the fixture, never recorded from output.** A failure is a bug to investigate, not a fixture to update.
- Don't add other tests unless explicitly asked.
- Everything else is still verified by running the affected surface (see the run commands in the `expense-buddy` skill): start the bot or the web portal, or exercise the code path in a `.venv/bin/python3` REPL.
- Graph/Excel **I/O** is verified against the live workbook, which needs the OneDrive credentials in `.env` — check the `/dashboard` accounts grid and one write path.
- **Privacy & Mock Data**: Never hardcode real personal bank names, IOU names, usernames, or live account names into code, tests, or examples. Always use generic fixtures (`Bank Alpha`, `Cash Wallet`, `Credit Card`, `Savings Account`).

## 🤖 Discord Bot Guidelines
- Respect Discord's strict limits:
  - Max 25 items per `discord.ui.Select`. Never instantiate a `discord.ui.Select` with 0 options (triggers Discord HTTP 400).
  - Max 5 action rows per message.
- Strictly one command per operation: Never create command aliases or redundant shortcuts (e.g. use strictly `/setting timezone`, never create aliases like `/settings` or `/timezone`).
- Account Selection: Split accounts into `⚡ Recent Accounts...` (top 10 recent, filtered by command type) and `📂 Other Accounts...` (remaining). If all accounts are recent, render a single dropdown.
- Timezone & Dates: Always use `get_current_date()` and `get_current_datetime()` from `src.core.utils`. Users manage timezone via `/setting timezone`.
- Always use asynchronous wrappers (`asyncio.to_thread`) when invoking blocking Excel operations.

## 🌐 Web Portal Guidelines
- Keep route handlers focused and modular in `src/web/routes/`.
- Ensure HTMX endpoints return partial HTML fragments from `src/web/templates/partials/`.

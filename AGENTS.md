# Expense Buddy — Agent Guidelines & Instructions

This repository is a SQLite-backed expense tracking system with a Discord Bot and FastAPI HTMX Web Portal.

## 🧰 Skills
- **`expense-buddy`** (`.pi/skills/expense-buddy/SKILL.md`): Load this skill for every development, debugging, testing, run, or deployment task in this repository. It contains the full `src/` architecture map, run commands, SQLite/ledger invariants, Discord UI limits and web perspective rules.

## 📐 Code Architecture & Packaging
- Always adhere to the modern **`src/` layout**:
  - `src/core/`: Configuration, formatting, date/expression utilities and money helpers.
  - `src/services/`: SQLAlchemy engine/session (`db.py`), ORM tables (`orm.py`), `ExpenseRepository` (`repository.py`), ledger accounting (`ledger.py`), password hashing (`passwords.py`) and typed errors (`errors.py`).
  - `src/models/`: computed view objects (`perspective.py`, `analytics.py`) and storage-free enums (`account.py`, `transaction.py`).
  - `src/bot/`: Discord bot client, cogs (`transactions`, `budget`, `settings`) and UI components.
  - `src/web/`: FastAPI app, routers (`auth`, `dashboard`, `analytics`, `admin`), templates, helpers (`helpers.py`, `history.py`, `analytics_service.py`).
  - `src/main.py`: combined bot + web portal entrypoint.
  - `tools/seed_dev.py`: deterministic dev mock-data seeder (never imported by the app).
  - `data/`: SQLite database file, `settings.json` and logs (git-ignored).
- **Never** add loose code, test scripts, or compatibility shims to the root directory.
- Whenever writing a method always add comment doc explaining the input and output.
- **No function that only forwards to another.** A wrapper must add a job the callee cannot do — the `asyncio.to_thread` hop, a log line, a name-to-index map — or it should not exist. If two signatures differ, change the caller in the same commit rather than keeping a pass-through in between.
- All intra-project imports must use absolute package imports (e.g. `from src.core import config`).
- **Data access boundary:** SQLAlchemy lives in `src/services/{db,orm,repository}.py`; routes, templates and bot cogs call `ExpenseRepository` and never receive ORM rows (it maps them to view objects inside the session).
- **Calculations belong in the service layer, not view models.** Balances, EUR conversions, monthly spend, budget left and running balances are computed in `src/services/ledger.py` / `ExpenseRepository`; `Perspective`, `AccountView`, `TransactionView` and templates only mask, decorate or format. Derived values are never stored columns, and one accounting rule lives in one place.
- **Delete dead code; don't park it "for reference".** Search callers first; remove unused helpers, models, templates and duplicated stacks (git history is the archive). Do not move unused code to `tools/` just to keep it.
- **Schema changes go through Alembic** (`alembic revision --autogenerate -m "..."`). Commit generated migration files in their own commit separate from handwritten code. The database must be migrated (`alembic upgrade head`) before the app starts.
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
- **Cite code with a permalink, never a bare line number.** In issues, pull requests and review comments, link code as `[src/core/config.py:27](https://github.com/adam-saudagar/expense-buddy/blob/<full-sha>/src/core/config.py#L27)`; ranges use `#L8-L14`. Always use the full 40-character commit SHA of the finding written against it, so the reference stays correct after the code changes. Gitignored files such as `.env` cannot be linked — name them in prose instead.

## 🔀 Commits & Workflow
- Keep commits small and single-purpose and split by concern (handwritten code, generated/scaffold files, docs). Handwritten code and generated Alembic revisions never share a commit.
- Complete and verify a step before starting the next one in the working tree; don't mix next-step edits into the current step. When splitting a working tree into commits, stage files explicitly and check `git status` afterwards.
- Before any destructive file or database action (`rm`, `mv`, replacing `data/*.db`, etc.), check what is tracked vs untracked; never delete untracked files you did not create.

## 🧪 Testing & Validation
- Run the integration tests after touching `src/web/analytics_service.py`, `src/models/`, `src/services/repository.py`, `src/services/ledger.py` or `src/services/orm.py`:
  ```bash
  .venv/bin/python3 -m pytest tests/ -q
  ```
- The tests live in `tests/integration/` (`test_analytics_contract.py`, `test_running_balance_color.py`, `test_description_aliases.py`). Each fixture creates its own SQLite file under `tmp_path` from the ORM metadata and seeds it by executing a scenario script (`tests/fixtures/{analytics,running_balance,aliases}.sql`); production `data/expense.db` is never opened by tests. Repository, `Perspective` and analytics run for real — don't stub anything above the fixture seeding seam. New fixture scenarios should be `.sql` files with explicit foreign-key IDs, not CSV parsers.
- **Local dev mock data:** `.venv/bin/python3 -m tools.seed_dev --db-path data/expense.dev.db --replace` creates a deterministic generic database (8 accounts, 3 currencies, 6 months, ~236 transactions, viewers `admin/admin`, `alice/alice`, `bob/bob`); run the app with `DB_PATH=data/expense.dev.db` and never point it at the production `data/expense.db`.
- **Expected figures are hand-computed from the fixture, never recorded from output.** A failure is a bug to investigate, not a fixture to update.
- Don't add other tests unless explicitly asked.
- Everything else is verified by running the affected surface (see the run commands in the `expense-buddy` skill): start the combined process (`python -m src.main`), standalone web portal or bot, or exercise the code path in a `.venv/bin/python3` REPL.
- **SQLite data is the source of truth:** back up `data/expense.db` (stop the app, use `sqlite3 data/expense.db ".backup /path/backup.db"` or copy the file after checkpoint) and verify migrations with `alembic upgrade head`.
- **Privacy & Mock Data**: Never hardcode real personal bank names, IOU names, usernames, or live account names into code, tests, or examples. Always use generic fixtures (`Bank Alpha`, `Cash Wallet`, `Credit Card`, `Savings Account`).

## 🤖 Discord Bot Guidelines
- Respect Discord's strict limits:
  - Max 25 items per `discord.ui.Select`. Never instantiate a `discord.ui.Select` with 0 options (triggers Discord HTTP 400).
  - Max 5 action rows per message.
- Strictly one command per operation: Never create command aliases or redundant shortcuts (e.g. use strictly `/setting timezone`, never create aliases like `/settings` or `/timezone`).
- Commands: `/expense`, `/income`, `/transfer`, `/budget`, `/setting timezone`. All write through `ExpenseRepository`.
- Account Selection: Split accounts into `⚡ Recent Accounts...` (top 10 recent, filtered by command type) and `📂 Other Accounts...` (remaining). If all accounts are recent, render a single dropdown.
- Timezone & Dates: Always use `get_current_date()` and `get_current_datetime()` from `src.core.utils`. Users manage timezone via `/setting timezone`.
- SQLite operations are local and fast; use `asyncio.to_thread` only for genuinely blocking work.

## 🌐 Web Portal Guidelines
- Keep route handlers focused and modular in `src/web/routes/`.
- Ensure HTMX endpoints return partial HTML fragments from `src/web/templates/partials/`.
- Viewers see only accounts whose `viewer` matches their username; the `admin` account sees everything and is the only one allowed into `/admin` master-data routes.
- Admin write routes catch `RepositoryError` and redirect with a flash notice/error; unexpected exceptions stay 500.
- Passwords are stored hashed (PBKDF2); login validates through `repository.authenticate_viewer`.

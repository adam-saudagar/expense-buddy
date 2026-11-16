# Integration Test Harness — Design

Date: 2026-11-16
Status: approved approach (A), design pending approval

## Intent

Replace the current test suite with a single pytest-based integration harness that
verifies Expense Buddy against a **dedicated copy** of the live Excel workbook.

Why: the existing files give false confidence. The six `tests/unit/` files test pure
helpers but nothing about the Excel/Graph contract that actually breaks in this
project, and the two `tests/integration/` files are `main()` scripts that no runner
collects — they print emoji and `sys.exit()`, so they are only exercised when a human
remembers to type them. What we need to know after any change is: does the workbook
contract still hold, and do the write paths still produce well-formed rows?

## Goals

- One command, one verdict: `.venv/bin/python3 -m pytest`.
- Tests exercise the real Microsoft Graph + Excel path (auth, table reads, row appends).
- Tests never touch the production workbook. Structural guarantee, not a convention.
- Write-path tests (expense/income/transfer) are included, against a throwaway copy.
- A fresh clone with no test workbook configured runs green (integration tests skip).

## Non-Goals

- Replacing the deleted unit tests with new unit tests. The unit layer goes away; pure
  helpers are covered indirectly where an integration test touches them (analytics,
  currency totals), not by dedicated fixture-driven tests.
- CI wiring. No CI exists today; this design does not add one.
- Creating a test workbook automatically. `graph_client.py` has no table-creation call.

## Anti-Goals

- Leaving permanent junk rows in the real `Transactions` sheet.
- A test suite that goes green because everything skipped, with no signal about it.
- Hardcoded personal account names, bank names, or viewer usernames in test source.
- Adding production API surface whose only caller is a test.

## Constraints (verified in source)

- `ExcelService(client_id, tenant_id, file_path)` is injectable
  (`src/services/excel_service.py:26-35`). `file_path` is normalized through
  `clean_onedrive_path`. Tests can target another workbook without touching
  `config.EXCEL_FILE_PATH`.
- Auth is workbook-independent: `MsalAuthManager` serializes to
  `data/.msal_token_cache.bin` (`src/services/msal_auth.py:28`). A second workbook
  reuses the existing token — no second device-code login.
- `graph_client.py` implements reads plus `add_table_row` only. No PATCH, no DELETE.
  Appended rows cannot be removed through the service, so write tests must assert
  relatively (counts before/after) and must be clearly identifiable for manual cleanup.
- `get_table_rows` caches for 30 seconds (`src/services/excel_service.py:81`). Write
  tests must force-refresh or build a fresh service to observe their own append.
- `config.py` calls `load_dotenv(BASE_DIR / ".env")` at import time, so a `.env.test`
  cannot be swapped in after the fact without import-order games. Env-var + injectable
  `file_path` avoids this entirely.
- pytest is declared in `pyproject.toml` under `[project.optional-dependencies] dev`
  but is not installed in `.venv`.

## Approaches considered

**A — pytest, env-var-scoped session fixture, read-only + append-only writes, no
changes to `src/`.** (chosen)
`tests/conftest.py` resolves a test workbook path from the environment, builds one
`ExcelService` bound to it, and hard-fails if that path resolves to the production
workbook. Read-only tests assert the workbook contract; write tests append labelled
rows and assert relative effects. No production code changes.

**B — A plus real deletion.** Add `delete_table_row` to `graph_client.py` and
`ExcelService` so tests clean up after themselves, keeping one long-lived copy pristine.
Rejected: puts a delete path into production code called only by tests, and row-index
deletion interacts badly with calculated columns and the chronological insert logic.

**C — Rewrite the two scripts in place.** Rejected: not collectible, no assertions —
identical to what is being removed.

## Design

### Deleted

| Path | Reason |
|---|---|
| `tests/unit/` (7 files) | Being replaced; unit layer retired |
| `tests/integration/test_excel.py` | `main()` script, no assertions |
| `tests/integration/test_account_types.py` | `main()` script, no assertions |
| `expected_account_types.example.py` (repo root) | Personal-data snapshot; the workbook's classification tables are themselves the source of truth. Also violates the no-loose-files-at-root rule. |
| `tests/**/__pycache__/`, stale `.pyc` for already-deleted `test_transactions_cog.py` | Generated |

`.gitignore`: drop the now-obsolete `expected_account_types.py` entry; add `.env.test`.

### Created

| Path | Purpose |
|---|---|
| `tests/conftest.py` | Fixtures: `workbook_path`, `service`, `marker`. The guard and skip logic live here. |
| `tests/integration/__init__.py` | Package marker |
| `tests/integration/test_workbook_contract.py` | Read-only: auth, table presence, column headers vs SKILL.md invariants, category tables non-empty, accounts/currencies/exchange-rates shapes |
| `tests/integration/test_classification.py` | Read-only: every account classified exactly once, known types only, classification tables agree with `get_account_types`, `get_viewer_accounts` filtering |
| `tests/integration/test_web_reads.py` | Read-only: `compute_currency_totals` totals reconcile against `Accounts` balances; `compute_net_worth_series`/`compute_monthly_cashflow_series`/`compute_budget_overview` run against live rows and return well-formed series; `filter_and_paginate_transactions` paging |
| `tests/integration/test_write_paths.py` | Write (on the copy only): expense, income, and cross-currency transfer each append exactly one row with the expected column values |
| `.env.test.example` | Committed template: `TEST_EXCEL_FILE_PATH=ExpenseBuddy-test.xlsx` |
| `requirements-dev.txt` | `pytest>=7.0.dev` — matches how the project already installs deps via `requirements.txt` |

### Modified

- `pyproject.toml` — `[tool.pytest.ini_options]`: `testpaths = ["tests"]`,
  `addopts = "-ra"`, `markers = ["write: appends rows to the test workbook"]`.
- `AGENTS.md` — Testing & Validation section: replace both `unittest discover` and
  the two script commands with the pytest commands; keep the "don't write tests unless
  asked" rule; document that `tests/integration/` requires `TEST_EXCEL_FILE_PATH`.
- `README.md` — repo tree line and the `tests/integration/test_excel.py` command.
- `.pi/skills/expense-buddy/SKILL.md` — tests tree and the two run commands.

`docs/plans/` and `.kilo/plans/` are historical records and are left untouched.

### Fixture contract (`tests/conftest.py`)

- `workbook_path` (session scope): reads `TEST_EXCEL_FILE_PATH` from the process env,
  falling back to parsing `.env.test` at the repo root if present. If unset or empty →
  `pytest.skip` for every integration test with the message
  `set TEST_EXCEL_FILE_PATH in .env.test to run integration tests`.
- Guard, executed once per session before any test: normalize both
  `workbook_path` and `config.EXCEL_FILE_PATH` through `clean_onedrive_path` and
  `pytest.exit(...)` if they are equal. This is the structural guarantee that the
  production workbook is never written to. It fires even if someone points
  `TEST_EXCEL_FILE_PATH` at prod by copy-paste.
- `service` (session scope): `ExcelService(file_path=workbook_path)`. One instance, so
  one token, one workbook, and the 30-second cache is explicit in the tests that care.
- `marker` (function scope): `[TEST]` plus a short unique token used in the
  `Description` column of every appended row, so manual cleanup in Excel means
  filtering one prefix. Generated with `uuid4().hex[:8]`.
- Auth failures (expired cache requiring device login) surface as a skip with the
  instruction to run `python -m src.bot.main` once, not as a red test — the suite must
  not perform interactive logins.

### Write-test shape (illustrative)

```
rows_before = len(service.get_table_rows("Transactions", force_refresh=True))
service.add_expense_transaction(
    date_str=today, description=f"[TEST] expense {marker}",
    category=service.get_categories()[0], account=first_account, amount=1.23)
rows_after = len(service.get_table_rows("Transactions", force_refresh=True))
assert rows_after == rows_before + 1
assert appended_cells == [serial_date, description, "Expense", category, account, "-", 1.23, 1.23]
```

Cross-currency transfer is marked `write` and only runs when the copy has at least two
accounts in different currencies; otherwise skip with a reason.

### Commands

```bash
.venv/bin/pip install -r requirements-dev.txt
cp .env.test.example .env.test        # then set TEST_EXCEL_FILE_PATH
.venv/bin/python3 -m pytest           # full suite
.venv/bin/python3 -m pytest -m "not write"   # read-only subset
```

### Data flow

`.env.test` → `conftest.workbook_path` → guard vs `config.EXCEL_FILE_PATH` →
`ExcelService(file_path)` → `GraphClient` → Microsoft Graph → test workbook copy.
Tests read via the service's public methods and feed those same rows into
`src/web/helpers.py` and `src/web/analytics_service.py` to assert the web layer
reconciles with what the workbook actually contains.

## Calls I made (check these while reading)

1. **Unit layer retired, not migrated.** Web helpers and analytics are covered through
   live-workbook tests rather than fixtures. Cost: failures there point at real data,
   which is noisier to debug than a synthetic fixture.
2. **Skip when unconfigured, hard-fail when misconfigured.** No test workbook → skip
   with a loud `-ra` summary line. Test workbook == production → `pytest.exit`.
3. **`expected_account_types.example.py` deleted.** Its role (catching classification
   drift) is replaced by structural invariants — every account classified exactly once,
   no unknown types — which need no personal data and cannot silently go stale.
4. **`requirements-dev.txt` over `pip install -e ".[dev]"`.** Matches how the project
   and `Dockerfile` already install dependencies.
5. **Interactive auth is a skip, not a failure.** Keeps `pytest` runnable in a
   non-interactive shell.

## Left to the operator

Create the test workbook copy once: duplicate the live workbook in OneDrive, preserve
the tables, and put its path in `.env.test`. If you would rather not maintain a copy,
the read-only tests alone would work against the live workbook — but writes are then
dropped from the suite.

## Steps

1. Delete the eight test files, root snapshot file, stale `.pyc`, and update
   `.gitignore`. Verify `git status` shows only deletions plus expected edits.
2. Add `requirements-dev.txt`, install pytest, and add the `pyproject.toml` pytest
   config. Verify `.venv/bin/python3 -m pytest --collect-only` reports 0 items with no
   config errors.
3. Write `tests/conftest.py` with the fixture contract, guard, and skip behaviour.
   Verify: unset env → suite skips cleanly; env == prod path → `pytest.exit`.
4. Add `test_workbook_contract.py` and `test_classification.py`. Verify against the
   test copy.
5. Add `test_web_reads.py`. Verify totals reconcile with `Accounts`.
6. Add `test_write_paths.py` with the `write` marker. Verify each append lands exactly
   one row and only in the copy.
7. Update `AGENTS.md`, `README.md`, `.pi/skills/expense-buddy/SKILL.md`. Verify no
   surviving reference to a deleted path: `grep -rn "unittest discover\|test_account_types\|test_excel.py" --exclude-dir=.git .`
8. Run `graphify update .` so the knowledge graph reflects the new test layout.

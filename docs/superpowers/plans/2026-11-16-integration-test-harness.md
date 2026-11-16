# Integration Test Harness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace Expense Buddy's `main()`-script "tests" with one pytest suite that verifies the live Excel/Graph workbook contract against a dedicated throwaway copy of the workbook.

**Architecture:** A pure helper module (`tests/workbook_path.py`) resolves and hard-validates the test workbook path; `tests/conftest.py` wraps it in session fixtures that build one `ExcelService(file_path=...)` and skip (never fail, never prompt) when unconfigured or unauthenticated. Four integration modules then read the workbook through that service and feed its output into `src/web/helpers.py` and `src/web/analytics_service.py`; one module appends `[TEST]`-labelled rows to the copy and asserts relative effects. No production code changes.

**Tech Stack:** Python 3.14, pytest 7+, Microsoft Graph via `src.services.excel_service.ExcelService`, MSAL token cache at `data/.msal_token_cache.bin`.

**Spec:** `docs/superpowers/specs/2026-11-16-integration-test-harness-design.md`

## Global Constraints

- Production workbook path is `config.EXCEL_FILE_PATH`. The test workbook path comes only from env var `TEST_EXCEL_FILE_PATH`, falling back to parsing `.env.test` at the repo root. Values are normalized with `clean_onedrive_path` before any comparison.
- The session must abort via `pytest.exit(...)` when the normalized test path equals the normalized `config.EXCEL_FILE_PATH`, **or** when their basenames match. The basename rule exists because `clean_onedrive_path` only strips URL prefixes and surrounding slashes — verified: it leaves `Documents/Expenses.xlsx` untouched, so `Expenses.xlsx` and `/Documents/Expenses.xlsx` would otherwise compare unequal while naming the same file. A test copy must therefore have a distinct filename (`ExpenseBuddy-test.xlsx`, not another `Expenses.xlsx`). No test may run after that comparison fails.
- Unset test path → every integration test skips with reason `set TEST_EXCEL_FILE_PATH in .env.test to run integration tests`.
- Unauthenticated MSAL cache → skip with reason `Microsoft Graph token expired; run python -m src.bot.main once to refresh`. The suite must never start an interactive login.
- All appended rows use `Description` = `f"[TEST] {kind} {marker}"` where `marker` = `uuid4().hex[:8]`. Appends are never deleted (no DELETE in `graph_client.py`); assertions are relative to a count taken earlier in the same test.
- `get_table_rows` caches for 30 seconds (`src/services/excel_service.py:81`). Any read that must observe an append uses `force_refresh=True`.
- All intra-project imports are absolute package imports (`from src.services.excel_service import ExcelService`).
- No real personal names, bank names, or viewer usernames in test source. Derive every fixture value from the workbook at runtime.
- Every new function gets a docstring stating its input and output.
- Tests marked `@pytest.mark.write` are the only ones that append. Everything else is read-only against the copy.
- No new `__init__.py` files under `tests/`: pytest is configured with `pythonpath = ["."]` and all test module basenames are unique.

## Deviations from the spec (approved in review, recorded here)

- **Guard logic lives in `tests/workbook_path.py`, not inline in `conftest.py`.** Same behaviour, but the resolver and the production check become testable without credentials and without `pytest.exit` killing the session mid-test. `conftest.py` stays a thin wrapper.
- **Two modules beyond the spec's file list:** `tests/workbook_path.py` (pure guard logic) and `tests/test_harness.py` (no-credential tests for it). The spec's `tests/integration/__init__.py` and `tests/__init__.py` are not created — pytest runs with `pythonpath = ["."]` and all test module basenames are unique.
- **Basename rule added to the production guard.** `clean_onedrive_path` does not strip `Documents/` from non-URL input (verified against `src/core/utils.py:89`), so pure path equality would miss `Expenses.xlsx` versus `/Documents/Expenses.xlsx`. Matching basenames now abort too. Consequence: the copy must not be named the same as the production file.
- **One transfer test covers both same-currency and cross-currency** instead of skipping the cross-currency case, so the write path gets covered whenever the copy has two accounts.

## Review Focus

1. **Test path names the same file as prod through a leading slash, surrounding whitespace, a full OneDrive URL, or a shared filename** (`"/Documents/Expenses.xlsx"`, `"  Expenses.xlsx  "`, `".../personal/x/Documents/Expenses.xlsx"`, `"sub/Expenses.xlsx"`). Expected: every form aborts the session. Tests: `test_guard_blocks_production_path_after_normalization`, `test_guard_blocks_matching_basename`, `test_guard_blocks_onedrive_url_of_production` (Task 2).
2. **Suite reports green while everything skipped.** Expected: the skip reason is a fixed, greppable string and `-ra` prints it. Test: `test_skip_reason_names_the_env_var` (Task 2).
3. **Expired MSAL token in a non-interactive shell.** Expected: skip, not an interactive prompt or a red test. Test: `test_auth_skip_reason_is_actionable` (Task 2) pins the message the fixture uses.
4. **Graph returns an amount cell as a string** (`"1.23"`). Expected: the write assertion coerces numerically instead of failing on type. Test: `test_expense_row_cells` (Task 6) asserts through a coercion helper.
5. **Empty or single-row `Transactions` table.** Expected: series lengths still match and pagination still reports one page. Tests: `test_cashflow_series_lengths_match`, `test_pagination_covers_every_transaction` (Task 5), written to pass on an empty list.

---

### Task 1: Remove the old suite

**Files:**
- Delete: `tests/unit/` (7 files), `tests/integration/test_excel.py`, `tests/integration/test_account_types.py`, `tests/**/__pycache__/`, `tests/integration/__init__.py`, `tests/__init__.py`, `expected_account_types.example.py`
- Modify: `.gitignore`

**Interfaces:**
- Consumes: nothing.
- Produces: an empty `tests/` tree containing only `tests/conftest.py` (rewritten in Task 2) and, later, Task 2-6 modules.

- [ ] **Step 1: Delete the tracked test files**

```bash
git rm -r tests/unit tests/integration/test_excel.py tests/integration/test_account_types.py \
       tests/integration/__init__.py tests/__init__.py expected_account_types.example.py
rm -rf tests/__pycache__ tests/integration/__pycache__
```

- [ ] **Step 2: Verify only deletions are staged**

Run: `git status --short`
Expected: every line starts with `D ` and the only surviving path under `tests/` is `tests/conftest.py` (`git ls-files tests`).

- [ ] **Step 3: Update `.gitignore`**

Remove the `expected_account_types.py` line; add `.env.test` after the `.env` line. Keep `.pytest_cache/`.

- [ ] **Step 4: Verify no source file referenced a deleted path**

Run: `grep -rn "expected_account_types" --exclude-dir=.git --exclude-dir=docs --exclude-dir=.kilo --exclude-dir=graphify-out .`
Expected: no matches (docs and plan archives are allowed to mention it historically).

- [ ] **Step 5: Commit**

```bash
git add -A && git commit -m "chore: remove obsolete unit tests and manual integration scripts"
```

---

### Task 2: Harness plumbing — path resolution, guard, fixtures

**Files:**
- Create: `tests/workbook_path.py`
- Modify: `tests/conftest.py` (full rewrite)
- Create: `tests/test_harness.py`
- Create: `.env.test.example`
- Create: `requirements-dev.txt`
- Modify: `pyproject.toml`

**Interfaces:**
- Consumes: `src.core.config.EXCEL_FILE_PATH`, `src.core.utils.clean_onedrive_path`, `src.services.excel_service.ExcelService`.
- Produces, from `tests/workbook_path.py`:
  - `SKIP_UNSET: str = "set TEST_EXCEL_FILE_PATH in .env.test to run integration tests"`
  - `SKIP_AUTH: str = "Microsoft Graph token expired; run python -m src.bot.main once to refresh"`
  - `def load_test_path(env: Mapping[str, str], dotenv_path: Path) -> Optional[str]` — env var wins, then `dotenv_path` key `TEST_EXCEL_FILE_PATH`; strips whitespace; returns `None` when absent or blank.
  - `class ProductionWorkbookError(RuntimeError)`
  - `def ensure_not_production(test_path: str, production_path: str) -> None` — normalizes both with `clean_onedrive_path`, raises `ProductionWorkbookError` when the normalized paths are equal **or** their basenames are equal.
  - Fixtures produced by `tests/conftest.py`: `workbook_path` (session), `service` (session, `ExcelService`), `marker` (function, `str`).

- [ ] **Step 1: Write the failing harness test**

`tests/test_harness.py` — these run without credentials or a workbook, so they must pass on a bare clone:

```python
from pathlib import Path
import pytest
from tests.workbook_path import (
    SKIP_AUTH, SKIP_UNSET, ProductionWorkbookError,
    ensure_not_production, load_test_path,
)


def test_env_var_wins_over_dotenv_file(tmp_path):
    dotenv = tmp_path / ".env.test"
    dotenv.write_text("TEST_EXCEL_FILE_PATH=from-file.xlsx\n")
    assert load_test_path({"TEST_EXCEL_FILE_PATH": " from-env.xlsx "}, dotenv) == "from-env.xlsx"


def test_dotenv_file_used_when_env_var_absent(tmp_path):
    dotenv = tmp_path / ".env.test"
    dotenv.write_text("TEST_EXCEL_FILE_PATH=from-file.xlsx\n")
    assert load_test_path({}, dotenv) == "from-file.xlsx"


def test_blank_value_is_treated_as_unset(tmp_path):
    assert load_test_path({"TEST_EXCEL_FILE_PATH": "   "}, tmp_path / ".env.test") is None
    assert load_test_path({}, tmp_path / "missing.env.test") is None


def test_skip_reason_names_the_env_var():
    assert SKIP_UNSET == "set TEST_EXCEL_FILE_PATH in .env.test to run integration tests"
    assert "python -m src.bot.main" in SKIP_AUTH


@pytest.mark.parametrize("candidate", [
    "Expenses.xlsx",
    "  Expenses.xlsx  ",
    "/Documents/Expenses.xlsx",
    "Documents/Expenses.xlsx",
])
def test_guard_blocks_production_path_after_normalization(candidate):
    with pytest.raises(ProductionWorkbookError):
        ensure_not_production(candidate, "Documents/Expenses.xlsx")


def test_guard_blocks_matching_basename():
    with pytest.raises(ProductionWorkbookError):
        ensure_not_production("Archive/Expenses.xlsx", "Expenses.xlsx")


def test_guard_blocks_onedrive_url_of_production():
    url = "https://onedrive.live.com/personal/abc/_layouts/15/doc.aspx?resid=1&file=Expenses.xlsx"
    with pytest.raises(ProductionWorkbookError):
        ensure_not_production(url, "Expenses.xlsx")


def test_guard_allows_a_different_workbook():
    ensure_not_production("ExpenseBuddy-test.xlsx", "Documents/Expenses.xlsx")
```

- [ ] **Step 2: Run it to verify it fails**

Run: `.venv/bin/python3 -m pytest tests/test_harness.py -v`
Expected: collection error, `ModuleNotFoundError: No module named 'tests.workbook_path'` (pytest config does not exist yet either).

- [ ] **Step 3: Add dev tooling and pytest config**

```bash
printf 'pytest>=7.0.0\n' > requirements-dev.txt
.venv/bin/pip install -r requirements-dev.txt
```

`pyproject.toml` — append:

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra"
pythonpath = ["."]
markers = ["write: appends rows to the test workbook"]
```

- [ ] **Step 4: Implement `tests/workbook_path.py`**

Signatures exactly as in Interfaces. `load_test_path` docstring: input is a mapping of environment variables plus a dotenv file path; output is the stripped workbook path or `None`. `ensure_not_production` docstring: input is candidate and production paths; output is `None`, or raises `ProductionWorkbookError` naming both normalized paths. Parse `.env.test` by reading lines, skipping `#` and blank lines, splitting on the first `=`, and matching the key exactly — do not import `dotenv` here.

- [ ] **Step 5: Rewrite `tests/conftest.py`**

Provide the three fixtures plus the abort. `marker` fixture:

```python
@pytest.fixture
def marker() -> str:
    """Returns an 8-character token that uniquely labels rows appended by this test run."""
    return uuid4().hex[:8]
```

Session-scoped fixture body:

```python
path = load_test_path(os.environ, REPO_ROOT / ".env.test")
if path is None:
    pytest.skip(SKIP_UNSET)          # collected tests each skip with this reason
ensure_not_production(path, config.EXCEL_FILE_PATH)   # never reached for prod
# wrap ProductionWorkbookError -> pytest.exit(str(e)) so the run aborts loudly
```

`service` fixture: build `ExcelService(file_path=path)`; call `service.get_access_token()` inside `try/except`; on exception `pytest.skip(SKIP_AUTH)`; on success yield the service. Keep the existing `sys.path.insert(0, REPO_ROOT)` block at module top.

- [ ] **Step 6: Add `.env.test.example`**

```
# Copy to .env.test (git-ignored) and point at a throwaway copy of the workbook.
# Create the copy once by duplicating the live .xlsx in OneDrive; keep all tables.
TEST_EXCEL_FILE_PATH=ExpenseBuddy-test.xlsx
```

- [ ] **Step 7: Verify the harness tests pass and collection is clean**

Run: `.venv/bin/python3 -m pytest tests/test_harness.py -v`
Expected: 6 passed.

Run: `.venv/bin/python3 -m pytest --collect-only -q`
Expected: exit code 5 ("no tests collected") is acceptable here — only harness tests exist, and they collect. If it reports a config error, fix it before committing.

- [ ] **Step 8: Verify the guard and skip behaviour end to end**

Run: `.venv/bin/python3 -m pytest tests/test_harness.py -q` with `TEST_EXCEL_FILE_PATH` unset.
Expected: 6 passed, no skips (harness tests need no workbook).

Then verify the abort fires in a real session. Create `tests/integration/test_guard_smoke.py`:

```python
def test_touches_test_workbook(workbook_path):
    assert workbook_path
```

Run, pointing the test path at the production workbook:

```bash
TEST_EXCEL_FILE_PATH="$(grep '^EXCEL_FILE_PATH=' .env | cut -d= -f2-)" .venv/bin/python3 -m pytest tests/integration/test_guard_smoke.py -q
```

Expected: `!!! Interrupted: ...` naming both normalized paths, exit code 2 (interrupted). Delete `tests/integration/test_guard_smoke.py` afterwards.

- [ ] **Step 9: Commit**

```bash
git add -A && git commit -m "test: add pytest harness with production-workbook guard"
```

---

### Task 3: Workbook contract tests

**Files:**
- Create: `tests/integration/test_workbook_contract.py`

**Interfaces:**
- Consumes: `service` fixture (session `ExcelService`), `workbook_path` fixture.
- Produces: helper `def _column_index(columns: list[str], needle: str) -> int` (module-private to this file).

- [ ] **Step 1: Write the failing tests**

```python
REQUIRED_TABLES = ["ExpenseCategory", "IncomeCategory", "TransferCategory", "Accounts", "Transactions", "Viewers"]
CLASSIFICATION_TABLES = ["CurrentTable", "RecievableTable", "PayableTable", "SavingTable"]


def test_authenticated(service):
    assert service.is_authenticated()


def test_workbook_is_reachable_and_is_not_production(service, workbook_path):
    assert service.file_path == clean_onedrive_path(workbook_path)


def test_required_tables_exist(service):
    names = {t.get("name") for t in service.list_tables()}
    assert set(REQUIRED_TABLES) <= names


def test_transactions_columns_keep_their_positions(service):
    cols = service.get_table_columns("Transactions")
    assert len(cols) >= 8
    assert _column_index(cols, "date") == 0
    assert _column_index(cols, "descri") == 1
    assert _column_index(cols, "type") == 2
    assert _column_index(cols, "categor") == 3
    assert _column_index(cols, "from") == 4
    assert _column_index(cols, "to") == 5
    assert _column_index(cols, "amount") == 6
    assert _column_index(cols, "target") == 7


def test_accounts_columns_keep_their_positions(service):
    cols = service.get_table_columns("Accounts")
    assert len(cols) >= 8
    assert _column_index(cols, "account") == 0
    assert _column_index(cols, "currenc") == 1
    assert _column_index(cols, "initial") == 2
    assert _column_index(cols, "in") == 3
    assert _column_index(cols, "out") == 4
    assert _column_index(cols, "balance") == 5
    assert _column_index(cols, "descri") == 6
    assert _column_index(cols, "viewer") == 7


def test_category_tables_are_single_column_and_deduplicated(service):
    for table in ["ExpenseCategory", "IncomeCategory", "TransferCategory"]:
        values = [str(r[0]).strip() for r in service.get_table_rows(table, force_refresh=True) if r and str(r[0]).strip()]
        assert len(service.get_table_columns(table)) == 1
        assert values, f"{table} is empty"
        assert len(values) == len(set(values)), f"{table} has duplicate categories"


def test_viewers_table_has_username_and_password(service):
    viewers = service.get_viewers(force_refresh=True)
    assert viewers, "Viewers table has no rows"
    assert all({"username", "password"} <= set(v) for v in viewers)


def test_exchange_rates_include_euro_as_base(service):
    rates = service.get_exchange_rates(force_refresh=True)
    assert rates.get("EUR") == 1.0
    assert all(isinstance(r, float) and r > 0 for r in rates.values())
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/bin/python3 -m pytest tests/integration/test_workbook_contract.py -v`
Expected: both column tests ERROR with `NameError: name '_column_index' is not defined` (the name resolves at call time, so this is a test error, not a collection error).

- [ ] **Step 3: Add the module header and `_column_index`**

```python
"""Read-only assertions that the workbook still matches the SKILL.md contract."""
from src.core.utils import clean_onedrive_path


def _column_index(columns: list[str], needle: str) -> int:
    """Returns the index of the first column whose name contains needle (case-insensitive)."""
    lowered = [str(c).lower() for c in columns]
    return next(i for i, c in enumerate(lowered) if needle in c)
```

- [ ] **Step 4: Run to verify it passes against the test workbook**

Run: `TEST_EXCEL_FILE_PATH="$(grep '^TEST_EXCEL_FILE_PATH=' .env.test | cut -d= -f2-)" .venv/bin/python3 -m pytest tests/integration/test_workbook_contract.py -v`
Expected: 8 passed. If `TEST_EXCEL_FILE_PATH` is not configured on this machine, expected: 8 skipped with the `SKIP_UNSET` reason — report the skip, never claim a pass.

- [ ] **Step 5: Commit**

```bash
git add tests/integration/test_workbook_contract.py && git commit -m "test: assert live workbook table and column contract"
```

---

### Task 4: Account classification tests

**Files:**
- Create: `tests/integration/test_classification.py`

**Interfaces:**
- Consumes: `service` fixture.
- Produces: helper `def _classified_names(service) -> dict[str, str]` mapping lowercased account → type, read straight from the four classification tables.

- [ ] **Step 1: Write the failing tests**

```python
KNOWN_TYPES = {"current", "recievable", "payable", "saving"}


def test_every_account_is_classified_exactly_once(service):
    tables = _classified_names(service)
    accounts = {str(r[0]).strip().lower() for r in service.get_table_rows("Accounts", force_refresh=True)
                if r and str(r[0]).strip()}
    assert accounts <= set(tables), f"unclassified accounts: {sorted(accounts - set(tables))}"


def test_no_account_appears_in_two_classification_tables(service):
    seen, duplicates = set(), []
    for table in ["CurrentTable", "RecievableTable", "PayableTable", "SavingTable"]:
        for row in service.get_table_rows(table, force_refresh=True):
            name = str(row[0]).strip().lower() if row and str(row[0]).strip() else None
            if name and name in seen:
                duplicates.append(name)
            seen.add(name)
    assert duplicates == []


def test_classification_helper_agrees_with_service(service):
    assert _classified_names(service) == service.get_account_types(force_refresh=True)


def test_service_only_reports_known_types(service):
    assert set(service.get_account_types(force_refresh=True).values()) <= KNOWN_TYPES


def test_admin_sees_every_account_row(service):
    admin_names = {a["name"] for a in service.get_viewer_accounts("admin", force_refresh=True)}
    all_names = {str(r[0]).strip() for r in service.get_table_rows("Accounts", force_refresh=True)
                 if r and str(r[0]).strip()}
    assert admin_names == all_names


def test_viewers_only_see_their_own_accounts(service):
    viewers = [v["username"] for v in service.get_viewers(force_refresh=True) if v["username"].lower() != "admin"]
    for username in viewers:
        for account in service.get_viewer_accounts(username, force_refresh=True):
            assert account["viewer"] == username.strip().lower()


def test_perspective_flags_follow_account_type(service):
    for account in service.get_viewer_accounts("admin", force_refresh=True):
        assert account["is_positive_good"] is True
    for username in [v["username"] for v in service.get_viewers(force_refresh=True) if v["username"].lower() != "admin"]:
        for account in service.get_viewer_accounts(username, force_refresh=True):
            expected = account["account_type"] not in ("recievable", "payable")
            assert account["is_positive_good"] is expected, account["name"]
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/bin/python3 -m pytest tests/integration/test_classification.py -v`
Expected: every test that calls it ERRORs with `NameError: name '_classified_names' is not defined`.

- [ ] **Step 3: Implement `_classified_names`**

Reads the four `*Table` tables in the order `Current`, `Recievable`, `Payable`, `Saving`, lowercases and strips names, maps to `current`/`recievable`/`payable`/`saving`. Docstring: input is the session `ExcelService`; output is a `dict[str, str]` of account name to type.

- [ ] **Step 4: Run to verify it passes**

Run: `.venv/bin/python3 -m pytest tests/integration/test_classification.py -v`
Expected: 7 passed against the test copy (7 skipped if unconfigured — report the skip).

- [ ] **Step 5: Commit**

```bash
git add tests/integration/test_classification.py && git commit -m "test: assert every account is classified exactly once"
```

---

### Task 5: Web-layer reconciliation tests

**Files:**
- Create: `tests/integration/test_web_reads.py`

**Interfaces:**
- Consumes: `service` fixture; `src.web.helpers.compute_currency_totals(accounts: list, is_admin: bool = False) -> dict`, `src.web.helpers.filter_and_paginate_transactions(all_txs, q=None, account=None, direction=None, page=1, per_page=25) -> tuple[list, int, int, int]`; `src.web.analytics_service.compute_budget_overview(transactions, current_date_str=None) -> dict`, `compute_net_worth_series(accounts, transactions, rates) -> dict`, `compute_monthly_cashflow_series(transactions, months_limit=12) -> dict`.
- Produces: helper `def _admin_context(service) -> tuple[list, list, dict]` returning `(accounts, transactions, rates)` exactly as `src/web/routes/analytics.py` builds them.

- [ ] **Step 1: Write the failing tests**

```python
def test_currency_totals_balance_matches_accounts_table(service):
    accounts, _, _ = _admin_context(service)
    totals = compute_currency_totals(accounts, is_admin=True)
    raw = service.get_table_rows("Accounts", force_refresh=True)
    expected = defaultdict(float)
    for row in raw:
        balance = ExcelService._parse_balance(row[5] if len(row) > 5 else None)
        if balance is None:
            continue
        expected[str(row[1]).strip().upper() if row[1] else "EUR"] += balance
    for currency, amount in expected.items():
        assert abs(totals[currency]["balance"] - amount) < 0.01, currency


def test_admin_viewer_net_equals_balance(service):
    accounts, _, _ = _admin_context(service)
    for currency, data in compute_currency_totals(accounts, is_admin=True).items():
        assert data["viewer_net"] == pytest.approx(data["balance"])
        assert data["label"] in ("Settled", "Net Surplus", "Net Deficit")


def test_viewer_net_deducts_receivables_and_payables(service):
    viewers = [v["username"] for v in service.get_viewers(force_refresh=True) if v["username"].lower() != "admin"]
    if not viewers:
        pytest.skip("workbook has no non-admin viewers")
    accounts = service.get_viewer_accounts(viewers[0], force_refresh=True)
    totals = compute_currency_totals(accounts, is_admin=False)
    for currency, data in totals.items():
        due = sum(a["current_balance"] for a in accounts
                  if a["currency"] == currency and a["account_type"] in ("recievable", "payable"))
        assert data["viewer_net"] == pytest.approx(data["balance"] - 2 * due)


def test_net_worth_series_is_well_formed(service):
    accounts, transactions, rates = _admin_context(service)
    data = compute_net_worth_series(accounts, transactions, rates)
    assert len(data["dates"]) == len(data["net_worth"]) == len(data["assets"]) == len(data["liabilities"])
    if data["dates"]:
        assert data["current_net_worth"] == pytest.approx(data["net_worth"][-1])


def test_cashflow_series_lengths_match(service):
    _, transactions, _ = _admin_context(service)
    data = compute_monthly_cashflow_series(transactions, months_limit=12)
    assert len(data["months"]) == len(data["labels"]) == len(data["income"]) == len(data["expense"]) == len(data["net"])
    for income, expense, net in zip(data["income"], data["expense"], data["net"]):
        assert net == pytest.approx(income - expense, abs=0.01)


def test_budget_overview_reports_current_month_shape(service):
    _, transactions, _ = _admin_context(service)
    overview = compute_budget_overview(transactions)
    today = datetime.strptime(get_current_date(), "%Y-%m-%d").date()
    assert overview["days_in_month"] == calendar.monthrange(today.year, today.month)[1]
    assert overview["day_of_month"] == today.day
    assert overview["total_spent_eur"] >= 0


def test_pagination_covers_every_transaction(service):
    _, transactions, _ = _admin_context(service)
    _, total_count, total_pages, _ = filter_and_paginate_transactions(transactions, page=1, per_page=25)
    assert total_count == len(transactions)
    assert total_pages == max(1, (total_count + 24) // 25)
    seen = 0
    for page in range(1, total_pages + 1):
        items, _, _, current = filter_and_paginate_transactions(transactions, page=page, per_page=25)
        assert current == page
        seen += len(items)
    assert seen == total_count


def test_search_filters_without_losing_rows(service):
    _, transactions, _ = _admin_context(service)
    if not transactions:
        pytest.skip("workbook has no transactions")
    term = transactions[0]["description"].split()[0]
    items, total, _, _ = filter_and_paginate_transactions(transactions, q=term, per_page=10_000)
    assert 0 < total <= len(transactions)
    assert all(term.lower() in f"{i['description']} {i['category']} {i['date']} {i['display_account']}".lower()
               for i in items)
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/bin/python3 -m pytest tests/integration/test_web_reads.py -v`
Expected: every test errors with `NameError: name '_admin_context' is not defined`.

- [ ] **Step 3: Add the module header, imports, and `_admin_context`**

```python
"""Reconciles the web layer against the rows the workbook actually contains."""
import calendar
from collections import defaultdict
from datetime import datetime

import pytest

from src.core.utils import get_current_date
from src.services.excel_service import ExcelService
from src.web.analytics_service import (
    compute_budget_overview, compute_monthly_cashflow_series, compute_net_worth_series,
)
from src.web.helpers import compute_currency_totals, filter_and_paginate_transactions



def _admin_context(service) -> tuple[list, list, dict]:
    """Returns (accounts, transactions, rates) exactly as the admin analytics route builds them."""
    accounts = service.get_viewer_accounts("admin", force_refresh=True)
    transactions = service.get_viewer_transactions([a["name"] for a in accounts], is_admin=True, force_refresh=True)
    return accounts, transactions, service.get_exchange_rates(force_refresh=True)
```

Note in the module docstring that reconciliation compares against a fresh `Accounts` read, because balances are Excel formulas and a `force_refresh` read is the only defensible snapshot.

- [ ] **Step 4: Run to verify it passes**

Run: `.venv/bin/python3 -m pytest tests/integration/test_web_reads.py -v`
Expected: 9 passed, or up to 2 skips where the workbook has no viewers/transactions. Every assertion compares two things read from the same workbook, so no hardcoded money values.

- [ ] **Step 5: Commit**

```bash
git add tests/integration/test_web_reads.py && git commit -m "test: reconcile web totals and analytics against live workbook"
```

---

### Task 6: Write-path tests against the workbook copy

**Files:**
- Create: `tests/integration/test_write_paths.py`

**Interfaces:**
- Consumes: `service`, `marker` fixtures; `ExcelService.add_expense_transaction(date_str, description, category, account, amount) -> dict`, `add_income_transaction(date_str, description, category, to_account, amount, from_source="-", target_amount=None) -> dict`, `add_transfer_transaction(date_str, description, category, from_account, to_account, amount, target_amount=None) -> dict`; `src.core.utils.parse_serial_date`, `get_current_date`, `excel_serial_to_date`.
- Produces: helper `def _cell(row: list, index: int) -> float | None`, `def _row_count(service) -> int`.

- [ ] **Step 1: Write the failing tests**

```python
pytestmark = pytest.mark.write


def test_expense_row_cells(service, marker):
    before = _row_count(service)
    category = service.get_categories(force_refresh=True)[0]
    account = service.get_accounts(force_refresh=True)[0]
    description = f"[TEST] expense {marker}"
    service.add_expense_transaction(get_current_date(), description, category, account, 1.23)
    rows = service.get_table_rows("Transactions", force_refresh=True)
    assert len(rows) == before + 1
    added = [r for r in rows if len(r) > 1 and str(r[1]).strip() == description]
    assert len(added) == 1, "appended row not found exactly once"
    row = added[0]
    assert str(row[2]).strip() == "Expense"
    assert str(row[3]).strip() == category
    assert str(row[4]).strip() == account
    assert _cell(row, 6) == pytest.approx(1.23, abs=0.01)


def test_income_row_cells(service, marker):
    before = _row_count(service)
    category = service.get_income_categories(force_refresh=True)[0]
    account = service.get_accounts(force_refresh=True)[0]
    description = f"[TEST] income {marker}"
    service.add_income_transaction(get_current_date(), description, category, account, 2.00)
    rows = service.get_table_rows("Transactions", force_refresh=True)
    assert len(rows) == before + 1
    row = next(r for r in rows if str(r[1]).strip() == description)
    assert str(row[2]).strip() == "Income"
    assert str(row[5]).strip() == account
    assert _cell(row, 6) == pytest.approx(2.00, abs=0.01)


def test_transfer_row_cells(service, marker):
    currencies = service.get_account_currencies(force_refresh=True)
    accounts = service.get_accounts(force_refresh=True)
    if len(accounts) < 2:
        pytest.skip("workbook copy needs at least two accounts for a transfer")
    source, destination = accounts[0], accounts[1]
    category = service.get_transfer_categories(force_refresh=True)[0]
    before = _row_count(service)
    description = f"[TEST] transfer {marker}"
    target = 3.00 if currencies.get(source) != currencies.get(destination) else None
    service.add_transfer_transaction(get_current_date(), description, category, source, destination, 3.00, target_amount=target)
    rows = service.get_table_rows("Transactions", force_refresh=True)
    assert len(rows) == before + 1
    row = next(r for r in rows if str(r[1]).strip() == description)
    assert str(row[2]).strip() == "Transfer"
    assert str(row[4]).strip() == source and str(row[5]).strip() == destination


def test_old_dated_row_is_inserted_chronologically(service, marker):
    rows = service.get_table_rows("Transactions", force_refresh=True)
    newest_serial = max((r[0] for r in rows if isinstance(r[0], (int, float))), default=None)
    if newest_serial is None:
        pytest.skip("workbook copy has no dated transactions")
    account = service.get_accounts(force_refresh=True)[0]
    category = service.get_categories(force_refresh=True)[0]
    description = f"[TEST] old dated {marker}"
    service.add_expense_transaction("2000-01-01", description, category, account, 0.50)
    refreshed = service.get_table_rows("Transactions", force_refresh=True)
    index = next(i for i, r in enumerate(refreshed) if str(r[1]).strip() == description)
    assert index < len(refreshed) - 1, "row was appended instead of placed chronologically"
    assert refreshed[index][0] < newest_serial


def test_appended_rows_carry_the_test_marker(service):
    rows = service.get_table_rows("Transactions", force_refresh=True)
    descriptions = [str(r[1]) for r in rows if len(r) > 1 and str(r[1]).startswith("[TEST]")]
    assert all(d.startswith("[TEST] ") for d in descriptions)
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/bin/python3 -m pytest tests/integration/test_write_paths.py -v`
Expected: every test errors with `NameError: name '_row_count' is not defined`.

- [ ] **Step 3: Add the module header, imports, and the two helpers**

```python
"""Append-and-observe tests for the write paths. Run only against the workbook copy."""
import pytest

from src.core.utils import get_current_date


def _row_count(service) -> int:
    """Returns the current row count of the Transactions table, bypassing the 30-second cache."""
    return len(service.get_table_rows("Transactions", force_refresh=True))


def _cell(row: list, index: int) -> float | None:
    """Returns row[index] as a float, coercing numeric strings and returning None when not numeric."""
    value = row[index] if index < len(row) else None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None
```

- [ ] **Step 4: Run to verify it passes on the copy only**

Run: `.venv/bin/python3 -m pytest tests/integration/test_write_paths.py -v -m write`
Expected: 4-5 passed (transfer skips if the copy has fewer than two accounts). Confirm afterwards that the appended `[TEST]` rows appear only in the test copy, by opening both workbooks' `Transactions` tables — the production sheet must gain nothing.

- [ ] **Step 5: Verify the whole suite and the read-only subset**

Run: `.venv/bin/python3 -m pytest -v`
Expected: all pass, with `-ra` listing any skips and their reasons.

Run: `.venv/bin/python3 -m pytest -m "not write" -q`
Expected: same count minus the write module, no failures.

- [ ] **Step 6: Commit**

```bash
git add tests/integration/test_write_paths.py && git commit -m "test: verify expense, income and transfer append well-formed rows"
```

---

### Task 7: Update docs and the knowledge graph

**Files:**
- Modify: `AGENTS.md:30-37`
- Modify: `README.md:63,163`
- Modify: `.pi/skills/expense-buddy/SKILL.md:62-68,100-113`

**Interfaces:**
- Consumes: the commands established in Tasks 2-6.
- Produces: documentation only.

- [ ] **Step 1: Rewrite the Testing & Validation section in `AGENTS.md`**

Replace the `unittest discover` block and the two `tests/integration/*.py` script commands with:

```bash
.venv/bin/pip install -r requirements-dev.txt
cp .env.test.example .env.test   # then set TEST_EXCEL_FILE_PATH to a throwaway workbook copy
.venv/bin/python3 -m pytest
.venv/bin/python3 -m pytest -m "not write"
```

Keep the "Don't write tests unless specified" rule, and add: integration tests require `TEST_EXCEL_FILE_PATH`; without it the suite skips; the guard aborts the run if the path equals `EXCEL_FILE_PATH`.

- [ ] **Step 2: Update `README.md`**

Line 63 tree entry becomes `└── tests/  # pytest integration suite (live workbook copy)`. Line 163 command becomes `.venv/bin/python3 -m pytest`.

- [ ] **Step 3: Update `.pi/skills/expense-buddy/SKILL.md`**

Replace the tests subtree with the new five modules plus `workbook_path.py`, and replace the unit-test/live-script commands with the pytest commands from Step 1.

- [ ] **Step 4: Verify no stale references remain**

Run: `grep -rn "unittest discover\|test_account_types\|test_excel\.py\|expected_account_types" --exclude-dir=.git --exclude-dir=docs --exclude-dir=.kilo --exclude-dir=graphify-out .`
Expected: no matches.

- [ ] **Step 5: Verify the documented commands actually work**

Run exactly the four commands from Step 1.
Expected: install succeeds, `cp` succeeds after the operator fills `.env.test`, `pytest` passes, `-m "not write"` passes.

- [ ] **Step 6: Refresh the knowledge graph**

Run: `graphify update .`
Expected: graph rebuilt without error.

- [ ] **Step 7: Commit**

```bash
git add -A && git commit -m "docs: document the pytest integration harness"
```

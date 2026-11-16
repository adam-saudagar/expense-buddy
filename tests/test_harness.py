"""Harness tests: path resolution and the production-workbook guard.

These need neither credentials nor a workbook, so they must pass on a bare clone.
"""

import pytest

from tests.workbook_path import (
    SKIP_AUTH,
    SKIP_UNSET,
    ProductionWorkbookError,
    ensure_not_production,
    load_test_path,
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


def test_dotenv_value_may_be_double_quoted(tmp_path):
    dotenv = tmp_path / ".env.test"
    dotenv.write_text('TEST_EXCEL_FILE_PATH="from-file.xlsx"\n')
    assert load_test_path({}, dotenv) == "from-file.xlsx"


def test_dotenv_value_may_be_single_quoted(tmp_path):
    dotenv = tmp_path / ".env.test"
    dotenv.write_text("TEST_EXCEL_FILE_PATH='from-file.xlsx'\n")
    assert load_test_path({}, dotenv) == "from-file.xlsx"


def test_dotenv_value_ignores_trailing_comment(tmp_path):
    dotenv = tmp_path / ".env.test"
    dotenv.write_text("TEST_EXCEL_FILE_PATH=from-file.xlsx  # throwaway copy\n")
    assert load_test_path({}, dotenv) == "from-file.xlsx"


def test_dotenv_export_prefix_is_accepted(tmp_path):
    dotenv = tmp_path / ".env.test"
    dotenv.write_text("export TEST_EXCEL_FILE_PATH=from-file.xlsx\n")
    assert load_test_path({}, dotenv) == "from-file.xlsx"


def test_dotenv_duplicate_keys_use_the_last_value(tmp_path):
    dotenv = tmp_path / ".env.test"
    dotenv.write_text("TEST_EXCEL_FILE_PATH=first.xlsx\nTEST_EXCEL_FILE_PATH=second.xlsx\n")
    assert load_test_path({}, dotenv) == "second.xlsx"


@pytest.mark.parametrize("body", [
    'TEST_EXCEL_FILE_PATH="Expenses.xlsx"\n',
    "TEST_EXCEL_FILE_PATH='Expenses.xlsx'\n",
    "TEST_EXCEL_FILE_PATH=Expenses.xlsx  # same file as production\n",
])
def test_quoted_or_commented_production_path_still_trips_the_guard(tmp_path, body):
    dotenv = tmp_path / ".env.test"
    dotenv.write_text(body)
    path = load_test_path({}, dotenv)
    with pytest.raises(ProductionWorkbookError):
        ensure_not_production(path, "Documents/Expenses.xlsx")


def test_skip_reason_names_the_env_var():
    assert SKIP_UNSET == "set TEST_EXCEL_FILE_PATH in .env.test to run integration tests"
    assert "python -m src.bot.main" in SKIP_AUTH


@pytest.mark.parametrize(
    "candidate",
    [
        "Expenses.xlsx",
        "  Expenses.xlsx  ",
        "/Documents/Expenses.xlsx",
        "Documents/Expenses.xlsx",
    ],
)
def test_guard_blocks_production_path_after_normalization(candidate):
    with pytest.raises(ProductionWorkbookError):
        ensure_not_production(candidate, "Documents/Expenses.xlsx")


def test_guard_blocks_matching_basename():
    with pytest.raises(ProductionWorkbookError):
        ensure_not_production("Archive/Expenses.xlsx", "Expenses.xlsx")


def test_guard_blocks_onedrive_url_of_production():
    url = "https://onedrive.live.com/personal/abc/Documents/Expenses.xlsx"
    with pytest.raises(ProductionWorkbookError):
        ensure_not_production(url, "Expenses.xlsx")


def test_guard_allows_a_different_workbook():
    ensure_not_production("ExpenseBuddy-test.xlsx", "Documents/Expenses.xlsx")

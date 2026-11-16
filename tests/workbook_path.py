"""Test-workbook path resolution and the production-workbook guard.

Kept free of pytest and of Graph imports so it can be exercised without
credentials, and so the guard itself is covered by tests.
"""

from pathlib import Path
from typing import Mapping, Optional

from src.core.utils import clean_onedrive_path

#: Env var (or .env.test key) holding the throwaway workbook path.
TEST_PATH_KEY = "TEST_EXCEL_FILE_PATH"

#: Skip reason used when no test workbook is configured.
SKIP_UNSET = "set TEST_EXCEL_FILE_PATH in .env.test to run integration tests"

#: Skip reason used when the MSAL cache needs an interactive refresh.
SKIP_AUTH = "Microsoft Graph token expired; run python -m src.bot.main once to refresh"


class ProductionWorkbookError(RuntimeError):
    """Raised when the configured test workbook resolves to the production workbook."""


def load_test_path(env: Mapping[str, str], dotenv_path: Path) -> Optional[str]:
    """
    Resolves the test workbook path.

    Input: a mapping of environment variables (the env var wins) and the path
    to a `.env.test` file used as fallback.
    Output: the stripped workbook path, or None when absent or blank.
    """
    raw = env.get(TEST_PATH_KEY)
    if raw is None:
        raw = _read_dotenv_value(dotenv_path, TEST_PATH_KEY)
    if raw is None:
        return None
    cleaned = raw.strip()
    return cleaned or None


def _read_dotenv_value(dotenv_path: Path, key: str) -> Optional[str]:
    """
    Reads a single key from a dotenv-style file.

    Input: the file path and the exact key name to look for.
    Output: the cleaned value (quotes and trailing comments removed), or None when
    the file or key is missing. Accepts a leading `export` and, like python-dotenv,
    lets the last duplicate win. Cleaning matters for safety: an uncleaned quoted
    value would not match the production path and would slip past the guard.
    """
    try:
        lines = dotenv_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    found: Optional[str] = None
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, _, value = stripped.partition("=")
        name = name.strip()
        if name.startswith("export "):
            name = name[len("export "):].strip()
        if name == key:
            found = _clean_dotenv_value(value)
    return found


def _clean_dotenv_value(raw: str) -> str:
    """
    Normalizes a dotenv value.

    Input: the raw text after the first `=`.
    Output: the value with surrounding whitespace, a trailing ` #` comment, and
    matching single or double quotes removed.
    """
    value = raw.strip()
    for marker in (" #", "\t#"):
        index = value.find(marker)
        if index != -1:
            value = value[:index].strip()
            break
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1].strip()
    return value


def ensure_not_production(test_path: str, production_path: str) -> None:
    """
    Refuses test runs that would touch the production workbook.

    Input: the candidate test workbook path and the production workbook path.
    Output: None when they are different files; raises ProductionWorkbookError
    when the normalized paths match or their filenames match. The filename rule
    exists because clean_onedrive_path leaves folder prefixes in place, so
    `Expenses.xlsx` and `/Documents/Expenses.xlsx` would otherwise slip through.
    """
    normalized_test = clean_onedrive_path(test_path)
    normalized_production = clean_onedrive_path(production_path)
    test_name = Path(normalized_test).name.lower()
    production_name = Path(normalized_production).name.lower()
    same_path = normalized_test.lower() == normalized_production.lower()
    same_name = bool(test_name) and test_name == production_name
    if same_path or same_name:
        raise ProductionWorkbookError(
            "refusing to run tests against the production workbook: "
            f"TEST_EXCEL_FILE_PATH={normalized_test!r} resolves to the same file as "
            f"EXCEL_FILE_PATH={normalized_production!r}"
        )

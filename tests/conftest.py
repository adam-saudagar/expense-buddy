"""Shared fixtures for the Expense Buddy integration suite.

The suite runs against a throwaway copy of the workbook. The guard in
`tests.workbook_path` aborts the session when the configured test path
resolves to the production workbook, so no test can append to live data.
"""

import os
import sys
from pathlib import Path
from uuid import uuid4

import pytest

# Ensure the workspace root is importable when a test file is run directly.
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.core import config
from src.services.excel_service import ExcelService
from tests.workbook_path import (
    SKIP_AUTH,
    SKIP_UNSET,
    ProductionWorkbookError,
    ensure_not_production,
    load_test_path,
)


@pytest.fixture(scope="session")
def workbook_path() -> str:
    """
    Returns the path of the workbook copy the suite is allowed to touch.

    Input: environment / `.env.test` configuration.
    Output: the normalized test workbook path; skips when unconfigured and
    aborts the whole session when it resolves to the production workbook.
    """
    path = load_test_path(os.environ, REPO_ROOT / ".env.test")
    if path is None:
        pytest.skip(SKIP_UNSET)
    try:
        ensure_not_production(path, config.EXCEL_FILE_PATH)
    except ProductionWorkbookError as exc:
        pytest.exit(str(exc), returncode=2)
    return path


@pytest.fixture(scope="session")
def service(workbook_path: str) -> ExcelService:
    """
    Returns an ExcelService bound to the test workbook.

    Input: the `workbook_path` fixture.
    Output: a service sharing the existing MSAL token cache; skips when the
    cache needs an interactive login, since the suite never prompts.
    """
    excel = ExcelService(file_path=workbook_path)
    try:
        excel.get_access_token()
    except Exception:
        pytest.skip(SKIP_AUTH)
    return excel


@pytest.fixture
def marker() -> str:
    """Returns an 8-character token that uniquely labels rows appended by this test run."""
    return uuid4().hex[:8]

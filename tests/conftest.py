import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.services.db import create_db_engine
from src.services.orm import Base
from src.services.repository import ExpenseRepository

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def build_fixture_repository(sql_path: Path, db_path: Path) -> ExpenseRepository:
    """
    Input: path of a scenario SQL fixture and the dedicated SQLite file path for this
    test (never production data/expense.db).
    Output: an ExpenseRepository over a fresh database created from the ORM metadata
    and seeded by executing the SQL script.
    """
    engine = create_db_engine(db_path)
    Base.metadata.create_all(engine)
    connection = sqlite3.connect(db_path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(sql_path.read_text(encoding="utf-8"))
        connection.commit()
    finally:
        connection.close()
    return ExpenseRepository(engine=engine)


@pytest.fixture
def analytics_repo(tmp_path) -> ExpenseRepository:
    """
    Input: pytest tmp_path.
    Output: repository over the analytics fixture dataset in its own SQLite file.
    """
    return build_fixture_repository(FIXTURES / "analytics.sql", tmp_path / "analytics.db")


@pytest.fixture
def running_balance_repo(tmp_path) -> ExpenseRepository:
    """
    Input: pytest tmp_path.
    Output: repository over the running-balance fixture dataset in its own SQLite file.
    """
    return build_fixture_repository(
        FIXTURES / "running_balance.sql", tmp_path / "running_balance.db"
    )


@pytest.fixture
def aliases_repo(tmp_path) -> ExpenseRepository:
    """
    Input: pytest tmp_path.
    Output: repository over the aliases fixture dataset in its own SQLite file.
    """
    return build_fixture_repository(FIXTURES / "aliases.sql", tmp_path / "aliases.db")

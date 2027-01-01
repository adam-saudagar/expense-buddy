import csv
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.core.utils import excel_serial_to_date
from src.models.account import AccountKind
from src.models.transaction import TransactionKind
from src.services.db import create_db_engine, session_scope
from src.services.orm import (
    Account,
    Base,
    Budget,
    Category,
    Currency,
    DescriptionAlias,
    Transaction,
)
from src.services.repository import ExpenseRepository

FIXTURES_ROOT = Path(__file__).resolve().parent / "fixtures"
FIXTURES = FIXTURES_ROOT / "analytics"

# Workbook classification sheets land as account kinds; the old RecievableTable name is
# spelled that way on purpose in the fixtures.
_CLASSIFICATION_FILES = {
    "currenttable": AccountKind.CURRENT,
    "recievabletable": AccountKind.RECEIVABLE,
    "receivabletable": AccountKind.RECEIVABLE,
    "payabletable": AccountKind.PAYABLE,
    "savingtable": AccountKind.SAVING,
}


def _read_rows(path: Path) -> List[Dict[str, str]]:
    """
    Input: path of a CSV fixture sheet with a header row.
    Output: one dict per data row keyed by header name.
    """
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _parse_float(value: Any, default: float = 0.0) -> float:
    """
    Input: a raw CSV cell value and the fallback for blanks or non-numbers.
    Output: the cell as a float, or default.
    """
    if value is None or str(value).strip() == "":
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _serial_to_iso(value: str) -> str:
    """
    Input: a fixture date cell, either an Excel serial number or an ISO date string.
    Output: the date as 'YYYY-MM-DD'.
    """
    cleaned = value.strip()
    try:
        return excel_serial_to_date(float(cleaned))
    except ValueError:
        return cleaned


def _classification_map(directory: Path) -> Dict[str, AccountKind]:
    """
    Input: fixture directory that may hold <Kind>Table.csv sheets.
    Output: mapping lowercased account name -> AccountKind for those sheets.
    """
    kinds: Dict[str, AccountKind] = {}
    for path in directory.glob("*Table.csv"):
        kind = _CLASSIFICATION_FILES.get(path.stem.lower())
        if kind is None:
            continue
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.reader(handle)
            next(reader, None)
            for row in reader:
                if row and row[0].strip():
                    kinds[row[0].strip().lower()] = kind
    return kinds


def build_fixture_repository(directory: Path, db_path: Path) -> ExpenseRepository:
    """
    Input: a fixture directory of CSV sheets and the dedicated SQLite file path for
    this fixture (never the production data/expense.db).
    Output: an ExpenseRepository whose database was created from the ORM metadata and
    seeded from the CSVs; the repository and view layers run for real against it.
    """
    engine = create_db_engine(db_path)
    Base.metadata.create_all(engine)
    kinds = _classification_map(directory)

    with session_scope(engine) as session:
        session.add(Currency(code="EUR", rate_to_eur=1.0))

        accounts_by_name: Dict[str, Account] = {}
        openings_by_name: Dict[str, float] = {}
        for row in _read_rows(directory / "accounts.csv"):
            name = (row.get("name") or "").strip()
            if not name:
                continue
            account = Account(
                name=name,
                currency=(row.get("currency") or "EUR").strip() or "EUR",
                kind=kinds.get(name.lower(), AccountKind.CURRENT).value,
                description=(row.get("description") or "").strip(),
                viewer=(row.get("viewer") or "").strip().lower() or None,
            )
            session.add(account)
            accounts_by_name[name.lower()] = account
            openings_by_name[name.lower()] = _parse_float(row.get("opening"))
        session.flush()

        transaction_rows = _read_rows(directory / "transactions.csv")
        dates = [
            _serial_to_iso(row.get("date") or "")
            for row in transaction_rows
            if (row.get("date") or "").strip()
        ]
        opening_date = min(dates) if dates else "1970-01-01"

        categories_by_key: Dict[tuple, Category] = {}

        def category_for(kind_value: str, name: str) -> Category:
            """
            Input: transaction kind value and category name.
            Output: the existing fixture Category row, creating it once if needed.
            """
            key = (kind_value, name.lower())
            if key not in categories_by_key:
                category = Category(kind=kind_value, name=name)
                session.add(category)
                session.flush()
                categories_by_key[key] = category
            return categories_by_key[key]

        # Opening balances are opening transfer rows, matching how the importer seeds
        # them: positive credits the account, negative debits it.
        for name_lower, opening in openings_by_name.items():
            if _parse_float(opening) == 0.0:
                continue
            account = accounts_by_name[name_lower]
            opening_category = category_for("transfer", "Initial")
            amount = abs(opening)
            session.add(
                Transaction(
                    date=opening_date,
                    description="Opening Balance",
                    kind="transfer",
                    category_id=opening_category.id,
                    from_account_id=account.id if opening < 0 else None,
                    to_account_id=account.id if opening > 0 else None,
                    amount=amount,
                    target_amount=amount,
                )
            )

        budgets: Dict[str, float] = {}
        for row in transaction_rows:
            kind = TransactionKind((row.get("kind") or "expense").strip().lower())
            date_iso = _serial_to_iso(row.get("date") or "")
            category_name = (row.get("category") or "").strip() or "General"
            category = category_for(kind.value, category_name)

            from_name = (row.get("from_account") or "").strip()
            to_name = (row.get("to_account") or "").strip()
            from_account = (
                accounts_by_name.get(from_name.lower())
                if from_name and from_name != "-"
                else None
            )
            to_account = (
                accounts_by_name.get(to_name.lower())
                if to_name and to_name != "-"
                else None
            )
            amount = _parse_float(row.get("amount"))
            target_amount = _parse_float(row.get("target_amount"), amount)
            session.add(
                Transaction(
                    date=date_iso,
                    description=(row.get("description") or category_name).strip(),
                    kind=kind.value,
                    category_id=category.id,
                    from_account_id=from_account.id if from_account else None,
                    to_account_id=to_account.id if to_account else None,
                    amount=amount,
                    target_amount=target_amount,
                )
            )

            allowance = _parse_float(row.get("allowance"))
            if allowance > 0:
                month = date_iso[:7]
                budgets[month] = budgets.get(month, 0.0) + allowance

        for month, allowance in budgets.items():
            session.add(Budget(month=month, allowance=allowance))

        aliases_path = directory / "DescriptionAliases.csv"
        if aliases_path.exists():
            seen = set()
            for row in _read_rows(aliases_path):
                description = (row.get("description") or "").strip()
                group = (row.get("group") or "").strip()
                if description and group and description not in seen:
                    seen.add(description)
                    session.add(
                        DescriptionAlias(description=description, group_name=group)
                    )

    return ExpenseRepository(engine=engine)


@pytest.fixture
def analytics_repo(tmp_path) -> ExpenseRepository:
    """
    Input: pytest tmp_path.
    Output: repository over the analytics fixture dataset in its own SQLite file.
    """
    return build_fixture_repository(FIXTURES, tmp_path / "analytics.db")


@pytest.fixture
def running_balance_repo(tmp_path) -> ExpenseRepository:
    """
    Input: pytest tmp_path.
    Output: repository over the running-balance fixture dataset (one receivable
    account in RecievableTable.csv plus its transactions) in its own SQLite file.
    """
    return build_fixture_repository(FIXTURES_ROOT / "running_balance", tmp_path / "running_balance.db")


@pytest.fixture
def aliases_repo(tmp_path) -> ExpenseRepository:
    """
    Input: pytest tmp_path.
    Output: repository over the aliases fixture dataset (one account, three
    transactions and a DescriptionAliases sheet) in its own SQLite file.
    """
    return build_fixture_repository(FIXTURES_ROOT / "aliases", tmp_path / "aliases.db")

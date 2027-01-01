import argparse
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import delete, func, inspect, select

from src.core import config
from src.core.utils import excel_serial_to_date, get_current_date
from src.models.account import AccountKind
from src.models.transaction import TransactionKind
from src.services.db import create_db_engine, session_scope
from src.services.excel_service import ExcelService
from src.services.ledger import to_eur
from src.services.orm import (
    Account,
    Budget,
    Category,
    Currency,
    DescriptionAlias,
    Transaction,
    Viewer,
)
from src.services.passwords import hash_password, verify_password
from src.services.repository import ExpenseRepository

_REQUIRED_TABLES = {
    "accounts",
    "categories",
    "transactions",
    "budgets",
    "currencies",
    "viewers",
    "description_aliases",
}


def _text(value: Any) -> str:
    """
    Input: a raw workbook cell value.
    Output: the cell as stripped text, or an empty string for None.
    """
    if value is None:
        return ""
    return str(value).strip()


def _number(value: Any) -> Optional[float]:
    """
    Input: a raw workbook cell value.
    Output: the cell as a float, or None when the cell is blank or not numeric.
    """
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    cleaned = _text(value).replace(",", "")
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _iso_date(value: Any) -> Optional[str]:
    """
    Input: a raw workbook date cell (Excel serial number or date text).
    Output: the date as 'YYYY-MM-DD', or None when it cannot be read as a date.
    """
    if isinstance(value, (int, float)):
        return excel_serial_to_date(float(value))
    cleaned = _text(value)
    if not cleaned:
        return None
    try:
        return excel_serial_to_date(float(cleaned))
    except ValueError:
        pass
    try:
        return datetime.strptime(cleaned, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        return None


def _ensure_category(
    category_names: Dict[Tuple[str, str], str],
    added_categories: List[Tuple[str, str]],
    kind_value: str,
    name: str,
) -> str:
    """
    Input: the category map keyed by (kind, lowercased name), the report list of newly
    added categories, a transaction kind value and the category name to resolve.
    Output: the canonical category name, recording a new entry when the name is not in
    the workbook's category lists yet.
    """
    clean = (name or "").strip() or "General"
    key = (kind_value, clean.lower())
    if key not in category_names:
        category_names[key] = clean
        added_categories.append((kind_value, clean))
    return category_names[key]


def import_workbook(
    excel_service: Optional[ExcelService] = None,
    db_path: Optional[Path] = None,
    replace: bool = False,
) -> Dict[str, Any]:
    """
    Input: an optional authenticated ExcelService (a fresh one is built when omitted),
    the SQLite file to fill (defaults to config.DB_PATH) whose schema was already
    created by Alembic, and whether existing rows may be wiped first.
    Output: a verification report of row counts, derived account balances versus the
    workbook's Current Balance, expense/category totals in EUR, month budgets and auth
    hash checks. Raises RuntimeError on an unmigrated or non-empty database and
    ValueError on malformed workbook rows.
    """
    target_path = Path(db_path or config.DB_PATH)
    engine = create_db_engine(target_path)
    tables = set(inspect(engine).get_table_names())
    missing = _REQUIRED_TABLES - tables
    if missing:
        raise RuntimeError(
            f"Database schema is missing tables {sorted(missing)}; run 'alembic upgrade head' first."
        )

    excel = excel_service or ExcelService()
    if not excel.is_authenticated():
        raise RuntimeError("Microsoft 365 is not connected; cannot read the workbook.")

    account_rows = excel.get_table_rows("Accounts", force_refresh=True)
    transaction_rows = excel.get_table_rows("Transactions", force_refresh=True)
    account_types = excel.get_account_types(force_refresh=True)
    category_lists = {
        kind: excel.get_categories(kind, force_refresh=True)
        for kind in TransactionKind
    }
    currency_rows = excel.get_table_rows("Currency", force_refresh=True)
    viewer_rows = excel.get_viewers(force_refresh=True)
    aliases = excel.get_description_aliases(force_refresh=True)

    accounts: List[Dict[str, Any]] = []
    accounts_by_key: Dict[str, Dict[str, Any]] = {}
    for index, row in enumerate(account_rows):
        row = list(row) + [None] * (8 - len(row))
        name = _text(row[0])
        if not name:
            continue
        key = name.lower()
        if key in accounts_by_key:
            raise ValueError(f"Duplicate account name in workbook (row {index})")
        try:
            kind = AccountKind(account_types.get(key, AccountKind.CURRENT.value)).value
        except ValueError:
            raise ValueError(f"Unknown account kind for workbook row {index}")
        opening = _number(row[2]) or 0.0
        workbook_balance = _number(row[5]) or 0.0
        entry = {
            "key": key,
            "name": name,
            "currency": _text(row[1]) or "EUR",
            "kind": kind,
            "opening": opening,
            "description": _text(row[6]),
            "viewer": _text(row[7]).lower() or None,
            "workbook_balance": workbook_balance,
        }
        accounts.append(entry)
        accounts_by_key[key] = entry

    currencies: Dict[str, float] = {}
    for row in currency_rows:
        row = list(row) + [None] * (2 - len(row))
        code = _text(row[0]).upper()
        rate = _number(row[1])
        if code and rate is not None and rate > 0:
            currencies[code] = rate
    currencies.setdefault("EUR", 1.0)

    viewers: List[Tuple[str, str]] = []
    seen_viewers = set()
    for viewer in viewer_rows:
        username = (viewer.get("username") or "").strip()
        if not username or username.lower() in seen_viewers:
            continue
        seen_viewers.add(username.lower())
        viewers.append((username, viewer.get("password") or ""))

    category_names: Dict[Tuple[str, str], str] = {}
    for kind in TransactionKind:
        for name in category_lists.get(kind, []):
            clean = _text(name)
            if clean:
                category_names.setdefault((kind.value, clean.lower()), clean)
    added_categories: List[Tuple[str, str]] = []

    parsed_transactions: List[Dict[str, Any]] = []
    budgets_by_month: Dict[str, float] = {}
    skipped_blank = 0
    skipped_zero_amount = 0
    dropped_secondary = 0
    budget_row_count = 0

    for index, row in enumerate(transaction_rows):
        row = list(row) + [None] * (22 - len(row))
        raw_date = row[0]
        description = _text(row[1])
        kind_text = _text(row[2]).lower()
        category_text = _text(row[3])
        from_name = _text(row[4])
        to_name = _text(row[5])
        amount = _number(row[6])
        target = _number(row[7])

        if not _text(raw_date) and not description and not kind_text and not category_text:
            skipped_blank += 1
            continue
        date_iso = _iso_date(raw_date)
        if date_iso is None:
            raise ValueError(f"Transactions row {index} has an unreadable date")
        if kind_text not in ("expense", "income", "transfer"):
            raise ValueError(f"Transactions row {index} has unsupported kind {kind_text!r}")
        if amount is None:
            raise ValueError(f"Transactions row {index} has an invalid amount")
        if amount <= 0:
            if abs(amount) < 0.005:
                skipped_zero_amount += 1
                continue
            raise ValueError(f"Transactions row {index} has a negative amount")
        category_name = _ensure_category(
            category_names, added_categories, kind_text, category_text or "General"
        )

        if category_text.strip().lower() == "budget":
            budget_row_count += 1
            month = date_iso[:7]
            budgets_by_month[month] = round(
                budgets_by_month.get(month, 0.0) + amount, 2
            )

        from_key: Optional[str] = None
        to_key: Optional[str] = None
        if kind_text == "expense":
            if not from_name or from_name == "-" or from_name.lower() not in accounts_by_key:
                raise ValueError(
                    f"Transactions row {index} has an unknown source account"
                )
            from_key = from_name.lower()
            if to_name and to_name != "-":
                dropped_secondary += 1
        elif kind_text == "income":
            if not to_name or to_name == "-" or to_name.lower() not in accounts_by_key:
                raise ValueError(
                    f"Transactions row {index} has an unknown destination account"
                )
            to_key = to_name.lower()
            if from_name and from_name != "-":
                dropped_secondary += 1
        else:
            if (
                not from_name
                or not to_name
                or from_name == "-"
                or to_name == "-"
                or from_name.lower() not in accounts_by_key
                or to_name.lower() not in accounts_by_key
            ):
                raise ValueError(
                    f"Transactions row {index} is a transfer with an unknown account"
                )
            from_key = from_name.lower()
            to_key = to_name.lower()

        target_value: Optional[float] = None
        if kind_text == "transfer":
            from_currency = accounts_by_key[from_key]["currency"].upper()
            to_currency = accounts_by_key[to_key]["currency"].upper()
            if from_currency != to_currency:
                if target is None or target <= 0:
                    raise ValueError(
                        f"Transactions row {index} is a cross-currency transfer without a target amount"
                    )
                target_value = target
        parsed_transactions.append(
            {
                "date": date_iso,
                "description": description or category_name,
                "kind": kind_text,
                "category_key": (kind_text, category_name.lower()),
                "from_key": from_key,
                "to_key": to_key,
                "amount": amount,
                "target_amount": target_value,
            }
        )

    dates = sorted({entry["date"] for entry in parsed_transactions})
    opening_date = dates[0] if dates else get_current_date()
    opening_entries: List[Dict[str, Any]] = []
    for account in accounts:
        opening = account["opening"]
        if abs(opening) < 0.005:
            continue
        category_name = _ensure_category(
            category_names, added_categories, "transfer", "Initial"
        )
        amount = round(abs(opening), 2)
        opening_entries.append(
            {
                "date": opening_date,
                "description": "Opening Balance",
                "kind": "transfer",
                "category_key": ("transfer", category_name.lower()),
                "from_key": account["key"] if opening < 0 else None,
                "to_key": account["key"] if opening > 0 else None,
                "amount": amount,
                "target_amount": None,
            }
        )

    with session_scope(engine) as session:
        existing = session.scalar(select(func.count(Account.id)))
        if existing and not replace:
            raise RuntimeError(
                "Database already contains accounts; rerun with --replace to wipe and import again."
            )
        if replace:
            session.execute(delete(Transaction))
            session.execute(delete(Budget))
            session.execute(delete(DescriptionAlias))
            session.execute(delete(Category))
            session.execute(delete(Currency))
            session.execute(delete(Viewer))
            session.execute(delete(Account))

        for code, rate in currencies.items():
            session.add(Currency(code=code, rate_to_eur=rate))
        for username, password in viewers:
            session.add(
                Viewer(username=username, password_hash=hash_password(password))
            )

        account_rows_by_key: Dict[str, Account] = {}
        for account in accounts:
            row = Account(
                name=account["name"],
                currency=account["currency"],
                kind=account["kind"],
                description=account["description"],
                viewer=account["viewer"],
            )
            session.add(row)
            account_rows_by_key[account["key"]] = row

        category_rows_by_key: Dict[Tuple[str, str], Category] = {}
        for (kind_value, name_lower), name in category_names.items():
            row = Category(kind=kind_value, name=name)
            session.add(row)
            category_rows_by_key[(kind_value, name_lower)] = row
        session.flush()

        transaction_count = 0
        for entry in opening_entries + parsed_transactions:
            category_row = category_rows_by_key[entry["category_key"]]
            from_row = (
                account_rows_by_key[entry["from_key"]]
                if entry["from_key"] is not None
                else None
            )
            to_row = (
                account_rows_by_key[entry["to_key"]]
                if entry["to_key"] is not None
                else None
            )
            session.add(
                Transaction(
                    date=entry["date"],
                    description=entry["description"],
                    kind=entry["kind"],
                    category_id=category_row.id,
                    from_account_id=from_row.id if from_row else None,
                    to_account_id=to_row.id if to_row else None,
                    amount=entry["amount"],
                    target_amount=entry["target_amount"],
                )
            )
            transaction_count += 1

        for month, allowance in sorted(budgets_by_month.items()):
            session.add(Budget(month=month, allowance=round(allowance, 2)))
        for description, group in aliases:
            session.add(
                DescriptionAlias(description=description, group_name=group)
            )

    repository = ExpenseRepository(engine=engine)
    imported_accounts = {
        account.name.lower(): account
        for account in repository.get_viewer_accounts("admin")
    }

    balance_diffs: List[float] = []
    exact_matches = 0
    workbook_net_worth = 0.0
    derived_net_worth = 0.0
    for account in accounts:
        rate = currencies.get(account["currency"].upper(), 1.0) or 1.0
        workbook_net_worth += account["workbook_balance"] / rate
        imported = imported_accounts.get(account["key"])
        derived_balance = imported.current_balance if imported else 0.0
        derived_net_worth += derived_balance / rate
        delta = round(derived_balance - account["workbook_balance"], 2)
        if abs(delta) > 0.01:
            balance_diffs.append(delta)
        else:
            exact_matches += 1

    account_currency = {
        account["key"]: account["currency"] for account in accounts
    }
    workbook_expense_categories: Dict[str, float] = {}
    workbook_expense_total = 0.0
    for entry in parsed_transactions:
        if entry["kind"] != "expense":
            continue
        currency = account_currency.get(entry["from_key"], "EUR")
        amount_eur = to_eur(entry["amount"], currency, currencies)
        workbook_expense_total = round(workbook_expense_total + amount_eur, 2)
        category = category_names[entry["category_key"]]
        workbook_expense_categories[category] = round(
            workbook_expense_categories.get(category, 0.0) + amount_eur, 2
        )

    db_views = repository.get_viewer_transactions(
        [account.name for account in imported_accounts.values()], is_admin=True
    )
    db_expense_total = 0.0
    db_expense_categories: Dict[str, float] = {}
    for view in db_views:
        if view.kind is not TransactionKind.EXPENSE:
            continue
        db_expense_total = round(db_expense_total + view.amount_eur, 2)
        db_expense_categories[view.category] = round(
            db_expense_categories.get(view.category, 0.0) + view.amount_eur, 2
        )

    budgets_match = all(
        repository.get_budget(month) is not None
        and abs(repository.get_budget(month) - round(allowance, 2)) <= 0.01
        for month, allowance in budgets_by_month.items()
    )

    password_checks = sum(
        1
        for username, password in viewers
        if repository.authenticate_viewer(username, password) == username
    )

    latest_month = max(budgets_by_month) if budgets_by_month else None
    budget_status = (
        repository.get_budget_status(latest_month) if latest_month else None
    )

    return {
        "accounts": len(accounts),
        "categories": len(category_names),
        "categories_added": added_categories,
        "currencies": len(currencies),
        "viewers": len(viewers),
        "viewer_passwords_verified": password_checks,
        "aliases": len(aliases),
        "transactions_imported": transaction_count,
        "workbook_transaction_rows": len(parsed_transactions),
        "opening_transactions_added": len(opening_entries),
        "budget_rows_in_workbook": budget_row_count,
        "budget_months": len(budgets_by_month),
        "budgets_match": budgets_match,
        "skipped_blank_rows": skipped_blank,
        "skipped_zero_amount_rows": skipped_zero_amount,
        "dropped_secondary_account_sides": dropped_secondary,
        "balance_exact_matches": exact_matches,
        "balance_diffs": sorted(balance_diffs),
        "workbook_net_worth_eur": round(workbook_net_worth, 2),
        "derived_net_worth_eur": round(derived_net_worth, 2),
        "expense_total_eur_workbook": workbook_expense_total,
        "expense_total_eur_db": db_expense_total,
        "expense_categories_match": workbook_expense_categories
        == db_expense_categories,
        "latest_budget_month": latest_month,
        "latest_budget_status": budget_status,
    }


def main(argv: Optional[List[str]] = None) -> None:
    """
    Input: optional CLI argument list (defaults to sys.argv).
    Output: none; runs the one-time workbook import and prints the verification report.
    """
    parser = argparse.ArgumentParser(
        description="Import the Expense Buddy workbook into SQLite."
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=config.DB_PATH,
        help="SQLite database file (must already be migrated with alembic upgrade head)",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Wipe existing rows before importing",
    )
    args = parser.parse_args(argv)
    report = import_workbook(db_path=args.db_path, replace=args.replace)
    for key, value in report.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()

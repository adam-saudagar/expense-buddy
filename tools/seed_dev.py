import argparse
import random
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.core import config
from src.core.utils import get_current_date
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
    Viewer,
)
from src.services.passwords import hash_password

DEV_VIEWERS = [("admin", "admin"), ("alice", "alice"), ("bob", "bob")]

CURRENCIES = {"EUR": 1.0, "INR": 100.0, "USD": 1.08}

ACCOUNT_SPECS = [
    ("Bank Alpha", "EUR", AccountKind.CURRENT, "Main bank account", "alice", 2500.0),
    ("Cash Wallet", "EUR", AccountKind.CURRENT, "Everyday cash", "alice", 200.0),
    ("Savings Account", "EUR", AccountKind.SAVING, "Emergency fund", "alice", 5000.0),
    ("Credit Card", "EUR", AccountKind.CURRENT, "Monthly card spending", "alice", 500.0),
    ("Loan to Bob", "EUR", AccountKind.RECEIVABLE, "IOU from Bob", "alice", 400.0),
    ("Bank Beta", "USD", AccountKind.CURRENT, "Dollar account", "bob", 3000.0),
    ("Cash INR", "INR", AccountKind.CURRENT, "Everyday INR cash", "bob", 5000.0),
    ("Rent Owed", "EUR", AccountKind.PAYABLE, "Owed to landlord", "bob", 0.0),
]

CATEGORY_SPECS = {
    TransactionKind.EXPENSE: [
        "Groceries",
        "Restaurants",
        "Rent",
        "Utilities",
        "Transport",
        "Entertainment",
        "Healthcare",
        "Shopping",
        "Coffee",
    ],
    TransactionKind.INCOME: ["Salary", "Freelance", "Interest", "Refund", "Rent"],
    TransactionKind.TRANSFER: ["Savings", "Investment", "Self Transfer", "Loan", "Initial"],
}

ALIAS_SPECS = [
    ("Corner Coffee 1234", "Coffee"),
    ("Corner Coffee 5678", "Coffee"),
    ("Metro Mart 001", "Groceries"),
]

EXPENSE_TEMPLATES = [
    ("Coffee", ["Corner Coffee 1234", "Corner Coffee 5678"], 2.5, 7.5, ["Cash Wallet", "Bank Alpha", "Credit Card"]),
    ("Groceries", ["Metro Mart 001", "Fresh Market"], 18.0, 85.0, ["Bank Alpha", "Credit Card", "Cash Wallet"]),
    ("Restaurants", ["Bistro Lunch", "Street Food"], 10.0, 45.0, ["Bank Alpha", "Cash Wallet"]),
    ("Transport", ["Metro Ticket", "Fuel Stop"], 2.0, 35.0, ["Bank Alpha", "Cash Wallet"]),
    ("Entertainment", ["Cinema", "Streaming"], 8.0, 30.0, ["Bank Alpha", "Credit Card"]),
    ("Shopping", ["Clothing Store", "Bookshop"], 12.0, 110.0, ["Bank Alpha", "Credit Card"]),
    ("Healthcare", ["Pharmacy"], 6.0, 40.0, ["Bank Alpha", "Cash Wallet"]),
]

LOCAL_EXPENSE_TEMPLATES = [
    ("Cash INR", [("Groceries", "Local Market", 100.0, 1200.0), ("Transport", "Auto Rickshaw", 20.0, 300.0), ("Restaurants", "Chai Stall", 30.0, 250.0)]),
    ("Bank Beta", [("Shopping", "Online Store", 5.0, 45.0), ("Entertainment", "App Store", 2.0, 20.0)]),
]


def _month_starts(today: date, count: int) -> List[date]:
    """
    Input: reference date and number of months.
    Output: first day of each of the last `count` months, oldest first, ending with
    today's month.
    """
    starts: List[date] = []
    year, month = today.year, today.month
    for _ in range(count):
        starts.append(date(year, month, 1))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    return list(reversed(starts))


def _on_day(month_start: date, day: int, today: date) -> Optional[date]:
    """
    Input: month start, day of month and latest allowed date.
    Output: the date clamped to that month's length when it is not after today,
    otherwise None (so the current month never gets future rows).
    """
    if month_start.month == 12:
        next_month = date(month_start.year + 1, 1, 1)
    else:
        next_month = date(month_start.year, month_start.month + 1, 1)
    last_day = (next_month - timedelta(days=1)).day
    candidate = date(month_start.year, month_start.month, min(day, last_day))
    return candidate if candidate <= today else None


def seed_dev_database(db_path: Path, replace: bool = False) -> Dict[str, Any]:
    """
    Input: target SQLite file path (must not be the production DB) and whether to
    overwrite an existing file.
    Output: a summary dict of seeded row counts, month range and dev credentials.
    """
    target_path = Path(db_path)
    if target_path.resolve() == Path(config.DB_PATH).resolve():
        raise RuntimeError(
            "Refusing to overwrite the production database; use a dev path such as data/expense.dev.db"
        )
    if target_path.exists():
        if not replace:
            raise RuntimeError(
                f"{target_path} already exists; run with --replace to recreate it"
            )
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(str(target_path) + suffix)
            if candidate.exists():
                candidate.unlink()

    engine = create_db_engine(target_path)
    Base.metadata.create_all(engine)

    today = date.fromisoformat(get_current_date())
    rng = random.Random(42)
    month_starts = _month_starts(today, 6)
    start_date = month_starts[0]

    with session_scope(engine) as session:
        for code, rate in CURRENCIES.items():
            session.add(Currency(code=code, rate_to_eur=rate))
        for username, password in DEV_VIEWERS:
            session.add(Viewer(username=username, password_hash=hash_password(password)))

        accounts_by_name: Dict[str, Account] = {}
        openings: List[Tuple[str, float]] = []
        for name, currency, kind, description, viewer, opening in ACCOUNT_SPECS:
            row = Account(
                name=name,
                currency=currency,
                kind=kind.value,
                description=description,
                viewer=viewer,
            )
            session.add(row)
            accounts_by_name[name] = row
            if abs(opening) >= 0.005:
                openings.append((name, opening))

        category_rows: Dict[Tuple[str, str], Category] = {}
        for kind, names in CATEGORY_SPECS.items():
            for name in names:
                row = Category(kind=kind.value, name=name)
                session.add(row)
                category_rows[(kind.value, name)] = row
        session.flush()

        kind_counts: Counter = Counter()
        opening_category = category_rows[("transfer", "Initial")]
        for account_name, opening in openings:
            account = accounts_by_name[account_name]
            amount = round(abs(opening), 2)
            session.add(
                Transaction(
                    date=start_date.isoformat(),
                    description="Opening Balance",
                    kind="transfer",
                    category_id=opening_category.id,
                    from_account_id=account.id if opening < 0 else None,
                    to_account_id=account.id if opening > 0 else None,
                    amount=amount,
                    target_amount=None,
                )
            )
            kind_counts["transfer"] += 1

        for description, group in ALIAS_SPECS:
            session.add(DescriptionAlias(description=description, group_name=group))

        def add_tx(
            value_date: date,
            description: str,
            kind: TransactionKind,
            category_name: str,
            from_name: Optional[str],
            to_name: Optional[str],
            amount: float,
            target_amount: Optional[float] = None,
        ) -> None:
            """
            Input: date, description, transaction kind, category, account names and
            amounts (target only for cross-currency transfers).
            Output: none; queues one Transaction row in the current session.
            """
            category = category_rows[(kind.value, category_name)]
            from_row = accounts_by_name[from_name] if from_name else None
            to_row = accounts_by_name[to_name] if to_name else None
            session.add(
                Transaction(
                    date=value_date.isoformat(),
                    description=description,
                    kind=kind.value,
                    category_id=category.id,
                    from_account_id=from_row.id if from_row else None,
                    to_account_id=to_row.id if to_row else None,
                    amount=round(amount, 2),
                    target_amount=target_amount,
                )
            )
            kind_counts[kind.value] += 1

        recurring = [
            (1, "Corner Coffee 1234", TransactionKind.EXPENSE, "Coffee", "Cash Wallet", None, 3.8, None),
            (1, "Metro Mart 001", TransactionKind.EXPENSE, "Groceries", "Bank Alpha", None, 42.5, None),
            (1, "Monthly salary", TransactionKind.INCOME, "Salary", None, "Bank Alpha", 3200.0, None),
            (1, "Monthly salary", TransactionKind.INCOME, "Salary", None, "Bank Beta", 2500.0, None),
            (3, "Monthly rent", TransactionKind.EXPENSE, "Rent", "Bank Alpha", None, 900.0, None),
            (4, "Savings transfer", TransactionKind.TRANSFER, "Savings", "Bank Alpha", "Savings Account", 400.0, None),
            (5, "Utilities bill", TransactionKind.EXPENSE, "Utilities", "Bank Alpha", None, 120.0, None),
            (7, "Credit card payment", TransactionKind.TRANSFER, "Self Transfer", "Bank Alpha", "Credit Card", 250.0, None),
            (9, "Loan to Bob", TransactionKind.TRANSFER, "Loan", "Bank Alpha", "Loan to Bob", 100.0, None),
            (12, "FX transfer", TransactionKind.TRANSFER, "Self Transfer", "Bank Beta", "Cash INR", 200.0, 16000.0),
            (15, "Freelance project", TransactionKind.INCOME, "Freelance", None, "Bank Alpha", 300.0, None),
            (18, "Rent owed charge", TransactionKind.INCOME, "Rent", None, "Rent Owed", 750.0, None),
            (20, "Rent part payment", TransactionKind.EXPENSE, "Rent", "Rent Owed", None, 700.0, None),
            (22, "FX top-up", TransactionKind.TRANSFER, "Self Transfer", "Bank Alpha", "Cash INR", 50.0, 4500.0),
        ]
        for month_start in month_starts:
            for day, description, kind, category, from_name, to_name, amount, target in recurring:
                value_date = _on_day(month_start, day, today)
                if value_date is not None:
                    add_tx(
                        value_date,
                        description,
                        kind,
                        category,
                        from_name,
                        to_name,
                        amount,
                        target,
                    )

        day = start_date
        while day <= today:
            if rng.random() < 0.7:
                category, descriptions, low, high, accounts = rng.choice(EXPENSE_TEMPLATES)
                add_tx(
                    day,
                    rng.choice(descriptions),
                    TransactionKind.EXPENSE,
                    category,
                    rng.choice(accounts),
                    None,
                    rng.uniform(low, high),
                )
            if rng.random() < 0.25:
                account, options = rng.choice(LOCAL_EXPENSE_TEMPLATES)
                category, description, low, high = rng.choice(options)
                add_tx(
                    day,
                    description,
                    TransactionKind.EXPENSE,
                    category,
                    account,
                    None,
                    rng.uniform(low, high),
                )
            day += timedelta(days=1)

        budget_values = [2800.0, 3000.0, 3200.0]
        for month_start, allowance in zip(month_starts[-3:], budget_values):
            session.add(
                Budget(month=month_start.strftime("%Y-%m"), allowance=allowance)
            )

    return {
        "db_path": str(target_path),
        "accounts": len(ACCOUNT_SPECS),
        "categories": sum(len(names) for names in CATEGORY_SPECS.values()),
        "currencies": list(CURRENCIES),
        "viewers": len(DEV_VIEWERS),
        "aliases": len(ALIAS_SPECS),
        "opening_transactions": len(openings),
        "budget_months": sorted(m.strftime("%Y-%m") for m in month_starts[-3:]),
        "transactions": sum(kind_counts.values()),
        "transactions_by_kind": dict(kind_counts),
        "months": f"{month_starts[0]:%Y-%m}..{today:%Y-%m}",
        "credentials": [f"{user}/{password}" for user, password in DEV_VIEWERS],
    }


def main(argv: Optional[List[str]] = None) -> None:
    """
    Input: optional CLI argument list (defaults to sys.argv).
    Output: none; seeds the dev database and prints its summary.
    """
    parser = argparse.ArgumentParser(
        description="Seed a deterministic mock expense database for local development."
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=config.DATA_DIR / "expense.dev.db",
        help="SQLite file to create (default: data/expense.dev.db)",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Overwrite the dev database if it already exists",
    )
    args = parser.parse_args(argv)
    report = seed_dev_database(args.db_path, replace=args.replace)
    for key, value in report.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()

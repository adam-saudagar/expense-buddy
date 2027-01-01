import math
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from rapidfuzz import fuzz
from sqlalchemy import Engine, func, literal_column, or_, select
from sqlalchemy.orm import selectinload

from src.core import config
from src.core.utils import parse_date_input
from src.models.account import AccountKind
from src.models.analytics import BudgetStatus
from src.models.perspective import AccountView, Perspective, TransactionView
from src.models.transaction import TransactionKind
from src.services.db import create_db_engine, session_scope
from src.services.errors import ConflictError, NotFoundError, ValidationError
from src.services.ledger import derive_balance, incoming_amount, outgoing_amount, to_eur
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

# A past description suggests a category once WRatio clears this score. Below it the
# pairs are visibly unrelated ("uber" vs "supermarket" = 67.5, "cash" vs "car wash" = 77).
_DESCRIPTION_MATCH_THRESHOLD = 85

# Three letters are not specific enough to separate "car" from "carpet" (WRatio 90).
_MIN_SUGGESTION_LENGTH = 4


def _as_transaction_kind(kind) -> TransactionKind:
    """
    Input: a TransactionKind member or its string value.
    Output: the matching TransactionKind member; raises ValidationError when the
    value is not one of expense/income/transfer.
    """
    try:
        return TransactionKind(kind)
    except ValueError:
        raise ValidationError(f"Unknown transaction kind: {kind!r}")


def _as_float(value, label: str) -> float:
    """
    Input: a raw numeric value and the user-facing field label it came from.
    Output: the value as a finite float; raises ValidationError when it cannot be
    parsed as a number or is NaN/infinite.
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{label} must be a number")
    if math.isnan(number) or math.isinf(number):
        raise ValidationError(f"{label} must be a finite number")
    return number


def _validate_month(month: str) -> None:
    """
    Input: a candidate budget month string.
    Output: none; raises RepositoryError unless month is a valid 'YYYY-MM' value.
    """
    try:
        parsed = datetime.strptime(month, "%Y-%m")
    except (TypeError, ValueError):
        raise ValidationError("Month must be formatted as YYYY-MM")
    if parsed.strftime("%Y-%m") != month:
        raise ValidationError("Month must be formatted as YYYY-MM")


class ExpenseRepository:
    """SQLite-backed read access and view assembly for the ledger."""

    def __init__(
        self,
        db_path: Optional[Path] = None,
        engine: Optional[Engine] = None,
    ):
        """
        Input: an optional SQLite file path, or an already-built SQLAlchemy engine
        (tests pass one); defaults to config.DB_PATH.
        Output: a repository whose every method opens its own session/connection.
        """
        if engine is not None:
            self.engine = engine
        else:
            self.engine = create_db_engine(db_path or config.DB_PATH)

    def _rates(self, session) -> Dict[str, float]:
        """
        Input: an open SQLAlchemy session.
        Output: exchange rates keyed by uppercased currency code, read from currencies.
        """
        rows = session.execute(select(Currency.code, Currency.rate_to_eur)).all()
        return {str(code).strip().upper(): float(rate) for code, rate in rows}

    def _account_totals(self, session) -> Dict[int, Tuple[float, float]]:
        """
        Input: an open SQLAlchemy session.
        Output: mapping account id -> (total_in, total_out), derived from every
        transaction: the receiving side adds its target amount, the sending side
        subtracts its amount.
        """
        totals: Dict[int, List[float]] = {}
        rows = session.execute(
            select(
                Transaction.from_account_id,
                Transaction.to_account_id,
                Transaction.amount,
                Transaction.target_amount,
            )
        )
        for from_id, to_id, amount, target in rows:
            if from_id is not None:
                totals.setdefault(from_id, [0.0, 0.0])[1] += outgoing_amount(amount)
            if to_id is not None:
                totals.setdefault(to_id, [0.0, 0.0])[0] += incoming_amount(amount, target)
        return {account_id: (values[0], values[1]) for account_id, values in totals.items()}

    def get_categories(self, kind: TransactionKind) -> List[str]:
        """
        Input: the transaction kind whose category list is needed.
        Output: category names for that kind in insertion order.
        """
        with session_scope(self.engine) as session:
            rows = session.scalars(
                select(Category.name)
                .where(Category.kind == kind.value)
                .order_by(Category.id)
            )
            return list(rows)

    def get_accounts(self) -> List[str]:
        """
        Input: none.
        Output: every account name in insertion order.
        """
        with session_scope(self.engine) as session:
            return list(session.scalars(select(Account.name).order_by(Account.id)))

    def get_account_currencies(self) -> Dict[str, str]:
        """
        Input: none.
        Output: mapping account name -> currency code.
        """
        with session_scope(self.engine) as session:
            rows = session.execute(select(Account.name, Account.currency)).all()
            return {name: (currency or "EUR") for name, currency in rows}

    def get_exchange_rates(self) -> Dict[str, float]:
        """
        Input: none.
        Output: exchange rates keyed by uppercased currency code (rate to EUR).
        """
        with session_scope(self.engine) as session:
            return self._rates(session)

    def get_description_aliases(self) -> List[Tuple[str, str]]:
        """
        Input: none.
        Output: (description, group) pairs in insertion order, so the first row for a
        repeated description is the one the drill-down reads.
        """
        with session_scope(self.engine) as session:
            rows = session.execute(
                select(DescriptionAlias.description, DescriptionAlias.group_name)
                .order_by(literal_column("rowid"))
            ).all()
            return [(description, group_name) for description, group_name in rows]

    def get_budget(self, month: str) -> Optional[float]:
        """
        Input: a 'YYYY-MM' month string.
        Output: that month's overall budget allowance, or None when the month has no
        budget row.
        """
        with session_scope(self.engine) as session:
            row = session.get(Budget, month)
            return float(row.allowance) if row is not None else None

    def _month_expense_eur(self, session, month: str) -> float:
        """
        Input: an open SQLAlchemy session and a 'YYYY-MM' month string.
        Output: the month's expense spend in EUR, summed from stored expense rows using
        each row's source-account currency and the exchange rates.
        """
        rates = self._rates(session)
        statement = (
            select(Transaction)
            .options(selectinload(Transaction.from_account))
            .where(Transaction.kind == TransactionKind.EXPENSE.value)
            .where(Transaction.date.startswith(month))
        )
        total = 0.0
        for tx in session.scalars(statement):
            currency = (
                tx.from_account.currency if tx.from_account else "EUR"
            ) or "EUR"
            total += to_eur(tx.amount, currency, rates)
        return round(total, 2)

    def get_month_expense_eur(self, month: str) -> float:
        """
        Input: a 'YYYY-MM' month string.
        Output: the month's total expense spend in EUR, summed from the stored expense
        rows using each row's account currency and the exchange rates.
        """
        with session_scope(self.engine) as session:
            return self._month_expense_eur(session, month)

    def set_budget(self, month: str, allowance: float) -> None:
        """
        Input: a 'YYYY-MM' month string and its overall allowance (>= 0).
        Output: none; inserts or updates that month's budgets row.
        """
        _validate_month(month)
        value = _as_float(allowance, "Budget allowance")
        if value < 0:
            raise ValidationError("Budget allowance cannot be negative")
        with session_scope(self.engine) as session:
            row = session.get(Budget, month)
            if row is None:
                session.add(Budget(month=month, allowance=value))
            else:
                row.allowance = value

    def get_budget_status(self, month: str) -> BudgetStatus:
        """
        Input: a 'YYYY-MM' month string.
        Output: BudgetStatus with the month's allowance (None when no budget row is
        set), its expense spend in EUR and the left amount (None when no allowance).
        """
        _validate_month(month)
        with session_scope(self.engine) as session:
            row = session.get(Budget, month)
            allowance = float(row.allowance) if row is not None else None
            spent = self._month_expense_eur(session, month)
        left = round(allowance - spent, 2) if allowance is not None else None
        return BudgetStatus(
            month=month, allowance=allowance, spent_eur=spent, left_eur=left
        )

    def get_recent_accounts(
        self,
        limit: int = 10,
        transaction_type: Optional[str] = None,
    ) -> List[str]:
        """
        Input: maximum number of accounts, and an optional transaction type such as
        "Expense", "Income" or "Transfer".
        Output: the most recently used account names (newest transactions first,
        duplicates removed), preserving the canonical account names; for an Expense only
        the source account counts, for Income only the destination, for Transfer both.
        """
        clean_type = transaction_type.strip().lower() if transaction_type else None
        with session_scope(self.engine) as session:
            names = {a.id: a.name for a in session.scalars(select(Account)).all()}
            statement = select(
                Transaction.kind,
                Transaction.from_account_id,
                Transaction.to_account_id,
            ).order_by(Transaction.date.desc(), Transaction.id.desc())
            recent: List[str] = []
            seen: set = set()
            for kind, from_id, to_id in session.execute(statement):
                if clean_type and kind != clean_type:
                    continue
                if clean_type == "expense":
                    candidates = [from_id]
                elif clean_type == "income":
                    candidates = [to_id]
                else:
                    candidates = [from_id, to_id]
                for account_id in candidates:
                    if account_id is None or account_id not in names:
                        continue
                    name = names[account_id]
                    if name not in seen:
                        seen.add(name)
                        recent.append(name)
                        if len(recent) >= limit:
                            return recent
            return recent

    def get_suggested_category(
        self,
        description: str,
        kind: TransactionKind,
    ) -> Optional[str]:
        """
        Input: the description the user just typed and the kind being logged.
        Output: the category of the closest past row of that kind whose description
        scores at least the match threshold on rapidfuzz WRatio, the newest row winning
        an equal score; None when the description is too short or nothing comes close.
        """
        typed = " ".join(description.lower().split())
        if len(typed) < _MIN_SUGGESTION_LENGTH:
            return None

        with session_scope(self.engine) as session:
            statement = (
                select(Transaction.description, Category.name)
                .join(Transaction.category)
                .where(Transaction.kind == kind.value)
                .order_by(Transaction.date.desc(), Transaction.id.desc())
            )
            best_score = 0.0
            best_category: Optional[str] = None
            seen: set = set()
            for past_description, category_name in session.execute(statement):
                candidate = " ".join((past_description or "").lower().split())
                if not candidate or candidate in seen:
                    continue
                seen.add(candidate)
                score = fuzz.WRatio(typed, candidate)
                if score >= _DESCRIPTION_MATCH_THRESHOLD and score > best_score:
                    best_score = score
                    best_category = category_name or "General"
            return best_category

    def get_viewer_accounts(self, viewer: str) -> List[AccountView]:
        """
        Input: the session username (the admin sees every account; any other viewer
        only accounts whose viewer column matches them, case-insensitively).
        Output: AccountView cards in insertion order, with balances derived from the
        transaction totals and formatted for that perspective.
        """
        clean_user = (viewer or "").strip().lower()
        perspective = Perspective.of(clean_user)
        with session_scope(self.engine) as session:
            accounts = session.scalars(select(Account).order_by(Account.id)).all()
            totals = self._account_totals(session)
            views: List[AccountView] = []
            for account in accounts:
                account_viewer = (account.viewer or "").strip().lower()
                if perspective is not Perspective.ADMIN and account_viewer != clean_user:
                    continue
                total_in, total_out = totals.get(account.id, (0.0, 0.0))
                balance = derive_balance(total_in, total_out)
                views.append(
                    perspective.account_view(
                        account_id=account.id,
                        name=account.name,
                        currency=account.currency or "EUR",
                        kind=AccountKind(account.kind),
                        total_in=total_in,
                        total_out=total_out,
                        description=account.description or "",
                        viewer=account_viewer,
                        balance=balance,
                    )
                )
            return views

    def _account_by_name(self, session, name: str) -> Account:
        """
        Input: an open SQLAlchemy session and an account name.
        Output: the matching Account row (case-insensitive); raises RepositoryError when
        no account matches.
        """
        account = session.scalar(
            select(Account).where(func.lower(Account.name) == name.strip().lower())
        )
        if account is None:
            raise ValidationError(f"Unknown account: {name!r}")
        return account

    def _category_by_name(
        self, session, kind: TransactionKind, name: str
    ) -> Category:
        """
        Input: an open SQLAlchemy session, a transaction kind and a category name.
        Output: the matching Category row (case-insensitive within that kind); raises
        RepositoryError when no category matches.
        """
        category = session.scalar(
            select(Category).where(
                Category.kind == kind.value,
                func.lower(Category.name) == name.strip().lower(),
            )
        )
        if category is None:
            raise ValidationError(f"Unknown {kind.value} category: {name!r}")
        return category

    def _viewer_by_username(self, session, username: str) -> Viewer:
        """
        Input: an open SQLAlchemy session and a viewer username.
        Output: the matching Viewer row (case-insensitive); raises RepositoryError when no
        viewer matches.
        """
        viewer = session.scalar(
            select(Viewer).where(
                func.lower(Viewer.username) == username.strip().lower()
            )
        )
        if viewer is None:
            raise NotFoundError(f"Unknown viewer: {username!r}")
        return viewer

    def add_transaction(
        self,
        kind: TransactionKind,
        date_str: str,
        description: str,
        category: str,
        from_account: Optional[str],
        to_account: Optional[str],
        amount: float,
        target_amount: Optional[float] = None,
    ) -> int:
        """
        Input: transaction kind, date (human-friendly date string normalised to
        YYYY-MM-DD), description, category, account names ('-' or None for an absent
        side), amount and an optional target amount (only valid for a transfer between
        accounts in different currencies; ignored/nullable otherwise).
        Output: the new transaction id. Raises RepositoryError for an invalid date, amount,
        category, missing/forbidden account side, or unknown account/category.
        """
        kind = _as_transaction_kind(kind)
        iso_date = parse_date_input(date_str)
        if not iso_date:
            raise ValidationError(f"Invalid date: {date_str!r}")
        value = _as_float(amount, "Amount")
        if value <= 0:
            raise ValidationError("Amount must be greater than 0")
        provided_target = (
            None
            if target_amount is None
            else _as_float(target_amount, "Target amount")
        )
        if provided_target is not None and provided_target <= 0:
            raise ValidationError("Target amount must be greater than 0")
        category_name = (category or "").strip()
        if not category_name:
            raise ValidationError("Category is required")
        clean_description = (description or "").strip() or category_name

        from_name = (from_account or "").strip()
        from_name = from_name if from_name not in ("", "-") else None
        to_name = (to_account or "").strip()
        to_name = to_name if to_name not in ("", "-") else None
        if kind is TransactionKind.EXPENSE:
            if from_name is None:
                raise ValidationError("An expense needs a source account")
            if to_name is not None:
                raise ValidationError("An expense must not have a destination account")
        elif kind is TransactionKind.INCOME:
            if to_name is None:
                raise ValidationError("An income needs a destination account")
            if from_name is not None:
                raise ValidationError("An income must not have a source account")
        elif from_name is None or to_name is None:
            raise ValidationError("A transfer needs both a source and a destination account")

        with session_scope(self.engine) as session:
            category_row = self._category_by_name(session, kind, category_name)
            from_row = self._account_by_name(session, from_name) if from_name else None
            to_row = self._account_by_name(session, to_name) if to_name else None
            stored_target: Optional[float] = None
            if kind is TransactionKind.TRANSFER:
                from_currency = (from_row.currency or "EUR").upper()
                to_currency = (to_row.currency or "EUR").upper()
                if from_currency != to_currency:
                    if provided_target is None:
                        raise ValidationError(
                            "A cross-currency transfer needs a target amount"
                        )
                    stored_target = provided_target
            elif provided_target is not None:
                raise ValidationError("Target amount is only valid for transfers")
            row = Transaction(
                date=iso_date,
                description=clean_description,
                kind=kind.value,
                category_id=category_row.id,
                from_account_id=from_row.id if from_row else None,
                to_account_id=to_row.id if to_row else None,
                amount=value,
                target_amount=stored_target,
            )
            session.add(row)
            session.flush()
            return row.id

    def add_account(
        self,
        name: str,
        currency: str,
        kind: AccountKind,
        description: str = "",
        viewer: Optional[str] = None,
    ) -> int:
        """
        Input: account fields (kind must be an AccountKind value; viewer is the assigned
        username or None).
        Output: the new account id. Raises RepositoryError for a blank name, an unknown
        kind or a name already in use (case-insensitive).
        """
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValidationError("Account name is required")
        try:
            account_kind = AccountKind(kind)
        except ValueError:
            raise ValidationError(f"Unknown account kind: {kind!r}")
        clean_currency = (currency or "EUR").strip().upper() or "EUR"
        clean_viewer = (viewer or "").strip().lower() or None
        with session_scope(self.engine) as session:
            existing = session.scalar(
                select(Account.id).where(
                    func.lower(Account.name) == clean_name.lower()
                )
            )
            if existing is not None:
                raise ConflictError(f"Account {clean_name!r} already exists")
            row = Account(
                name=clean_name,
                currency=clean_currency,
                kind=account_kind.value,
                description=(description or "").strip(),
                viewer=clean_viewer,
            )
            session.add(row)
            session.flush()
            return row.id

    def update_account(
        self,
        account_id: int,
        *,
        name: str,
        currency: str,
        kind: AccountKind,
        description: str = "",
        viewer: Optional[str] = None,
    ) -> None:
        """
        Input: the account id plus the replacement fields.
        Output: none; updates the row in place so existing transactions keep pointing
        at it. Raises RepositoryError for an unknown id, invalid fields or a duplicate name.
        """
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValidationError("Account name is required")
        try:
            account_kind = AccountKind(kind)
        except ValueError:
            raise ValidationError(f"Unknown account kind: {kind!r}")
        clean_currency = (currency or "EUR").strip().upper() or "EUR"
        clean_viewer = (viewer or "").strip().lower() or None
        with session_scope(self.engine) as session:
            row = session.get(Account, account_id)
            if row is None:
                raise NotFoundError(f"Unknown account id: {account_id}")
            duplicate = session.scalar(
                select(Account.id).where(
                    func.lower(Account.name) == clean_name.lower(),
                    Account.id != account_id,
                )
            )
            if duplicate is not None:
                raise ConflictError(f"Account {clean_name!r} already exists")
            row.name = clean_name
            row.currency = clean_currency
            row.kind = account_kind.value
            row.description = (description or "").strip()
            row.viewer = clean_viewer

    def delete_account(self, account_id: int) -> None:
        """
        Input: account id.
        Output: none; deletes an unused account. Raises RepositoryError when the account is
        unknown or still referenced by a transaction.
        """
        with session_scope(self.engine) as session:
            row = session.get(Account, account_id)
            if row is None:
                raise NotFoundError(f"Unknown account id: {account_id}")
            used = session.scalar(
                select(Transaction.id)
                .where(
                    or_(
                        Transaction.from_account_id == account_id,
                        Transaction.to_account_id == account_id,
                    )
                )
                .limit(1)
            )
            if used is not None:
                raise ConflictError(
                    "Account is used by transactions and cannot be deleted"
                )
            session.delete(row)

    def list_categories(self, kind: TransactionKind) -> List[Tuple[int, str]]:
        """
        Input: transaction kind.
        Output: (category id, name) pairs for that kind ordered by id.
        """
        kind = _as_transaction_kind(kind)
        with session_scope(self.engine) as session:
            rows = session.execute(
                select(Category.id, Category.name)
                .where(Category.kind == kind.value)
                .order_by(Category.id)
            ).all()
            return [(int(category_id), str(name)) for category_id, name in rows]

    def add_category(self, kind: TransactionKind, name: str) -> int:
        """
        Input: transaction kind and category name.
        Output: the new category id. Raises RepositoryError for a blank or duplicate name
        (same kind, case-insensitive).
        """
        kind = _as_transaction_kind(kind)
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValidationError("Category name is required")
        with session_scope(self.engine) as session:
            existing = session.scalar(
                select(Category.id).where(
                    Category.kind == kind.value,
                    func.lower(Category.name) == clean_name.lower(),
                )
            )
            if existing is not None:
                raise ConflictError(
                    f"{kind.value.capitalize()} category {clean_name!r} already exists"
                )
            row = Category(kind=kind.value, name=clean_name)
            session.add(row)
            session.flush()
            return row.id

    def rename_category(self, category_id: int, name: str) -> None:
        """
        Input: category id and its new name.
        Output: none; updates the row in place. Raises RepositoryError for an unknown id, a
        blank name or a duplicate within the same kind.
        """
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValidationError("Category name is required")
        with session_scope(self.engine) as session:
            row = session.get(Category, category_id)
            if row is None:
                raise NotFoundError(f"Unknown category id: {category_id}")
            duplicate = session.scalar(
                select(Category.id).where(
                    Category.kind == row.kind,
                    func.lower(Category.name) == clean_name.lower(),
                    Category.id != category_id,
                )
            )
            if duplicate is not None:
                raise ConflictError(f"Category {clean_name!r} already exists")
            row.name = clean_name

    def delete_category(self, category_id: int) -> None:
        """
        Input: category id.
        Output: none; deletes an unused category. Raises RepositoryError when the category
        is unknown or still referenced by a transaction.
        """
        with session_scope(self.engine) as session:
            row = session.get(Category, category_id)
            if row is None:
                raise NotFoundError(f"Unknown category id: {category_id}")
            used = session.scalar(
                select(Transaction.id)
                .where(Transaction.category_id == category_id)
                .limit(1)
            )
            if used is not None:
                raise ConflictError(
                    "Category is used by transactions and cannot be deleted"
                )
            session.delete(row)

    def list_currencies(self) -> List[Tuple[str, float]]:
        """
        Input: none.
        Output: (code, rate_to_eur) pairs ordered by code.
        """
        with session_scope(self.engine) as session:
            rows = session.execute(
                select(Currency.code, Currency.rate_to_eur).order_by(Currency.code)
            ).all()
            return [(str(code), float(rate)) for code, rate in rows]

    def set_currency_rate(self, code: str, rate_to_eur: float) -> None:
        """
        Input: currency code and its rate to EUR (greater than 0).
        Output: none; inserts or updates the currencies row. Raises RepositoryError for an
        empty code, non-positive rate, or a non-1.0 rate for the EUR base.
        """
        clean_code = (code or "").strip().upper()
        if not clean_code:
            raise ValidationError("Currency code is required")
        rate = _as_float(rate_to_eur, "Exchange rate")
        if rate <= 0:
            raise ValidationError("Exchange rate must be greater than 0")
        if clean_code == "EUR" and rate != 1.0:
            raise ConflictError("Base currency EUR must have rate 1.0")
        with session_scope(self.engine) as session:
            row = session.get(Currency, clean_code)
            if row is None:
                session.add(Currency(code=clean_code, rate_to_eur=rate))
            else:
                row.rate_to_eur = rate

    def delete_currency(self, code: str) -> None:
        """
        Input: currency code.
        Output: none; deletes an unused currency. Raises RepositoryError for the EUR base,
        an unknown code, or a currency still used by an account.
        """
        clean_code = (code or "").strip().upper()
        if clean_code == "EUR":
            raise ConflictError("Base currency EUR cannot be deleted")
        with session_scope(self.engine) as session:
            row = session.get(Currency, clean_code)
            if row is None:
                raise NotFoundError(f"Unknown currency: {clean_code!r}")
            used = session.scalar(
                select(Account.id)
                .where(func.upper(Account.currency) == clean_code)
                .limit(1)
            )
            if used is not None:
                raise ConflictError("Currency is still used by an account")
            session.delete(row)

    def list_viewers(self) -> List[str]:
        """
        Input: none.
        Output: viewer usernames in insertion order.
        """
        with session_scope(self.engine) as session:
            return list(session.scalars(select(Viewer.username).order_by(Viewer.id)))

    def add_viewer(self, username: str, password: str) -> int:
        """
        Input: a viewer username and plaintext password.
        Output: the new viewer id, storing only the password hash. Raises RepositoryError
        for a blank username/password or an existing username (case-insensitive).
        """
        clean_username = (username or "").strip()
        if not clean_username:
            raise ValidationError("Username cannot be empty")
        if not password:
            raise ValidationError("Password cannot be empty")
        with session_scope(self.engine) as session:
            existing = session.scalar(
                select(Viewer.id).where(
                    func.lower(Viewer.username) == clean_username.lower()
                )
            )
            if existing is not None:
                raise ConflictError(f"Viewer {clean_username!r} already exists")
            row = Viewer(
                username=clean_username, password_hash=hash_password(password)
            )
            session.add(row)
            session.flush()
            return row.id

    def set_viewer_password(self, username: str, password: str) -> None:
        """
        Input: an existing viewer username and a new plaintext password.
        Output: none; stores the new password hash. Raises RepositoryError when the viewer
        is unknown or the password is empty.
        """
        if not password:
            raise ValidationError("Password cannot be empty")
        with session_scope(self.engine) as session:
            row = self._viewer_by_username(session, username)
            row.password_hash = hash_password(password)

    def delete_viewer(self, username: str) -> None:
        """
        Input: viewer username.
        Output: none; deletes the viewer and clears it from accounts. Raises RepositoryError
        for the protected admin viewer or an unknown username.
        """
        clean_username = (username or "").strip().lower()
        if clean_username == "admin":
            raise ConflictError("The admin viewer cannot be deleted")
        with session_scope(self.engine) as session:
            row = self._viewer_by_username(session, username)
            for account in session.scalars(select(Account)).all():
                if (account.viewer or "").strip().lower() == clean_username:
                    account.viewer = None
            session.delete(row)

    def authenticate_viewer(
        self, username: str, password: str
    ) -> Optional[str]:
        """
        Input: a username and plaintext password from the web login form.
        Output: the stored username when the password verifies, otherwise None.
        """
        clean_user = (username or "").strip().lower()
        if not clean_user or not password:
            return None
        with session_scope(self.engine) as session:
            viewer = session.scalar(
                select(Viewer).where(func.lower(Viewer.username) == clean_user)
            )
            if viewer is None or not verify_password(password, viewer.password_hash):
                return None
            return viewer.username

    def set_alias(self, description: str, group_name: str) -> None:
        """
        Input: a description variant and its drill-down group label.
        Output: none; inserts or updates the alias row.
        """
        clean_description = (description or "").strip()
        clean_group = (group_name or "").strip()
        if not clean_description or not clean_group:
            raise ValidationError("Description and group are required")
        with session_scope(self.engine) as session:
            row = session.get(DescriptionAlias, clean_description)
            if row is None:
                session.add(
                    DescriptionAlias(
                        description=clean_description, group_name=clean_group
                    )
                )
            else:
                row.group_name = clean_group

    def delete_alias(self, description: str) -> None:
        """
        Input: a description variant.
        Output: none; removes the alias row when present.
        """
        clean_description = (description or "").strip()
        with session_scope(self.engine) as session:
            row = session.get(DescriptionAlias, clean_description)
            if row is not None:
                session.delete(row)

    def get_viewer_transactions(
        self,
        account_names: List[str],
        is_admin: bool = False,
    ) -> List[TransactionView]:
        """
        Input: the account names this viewer may see and whether they are the admin.
        Output: TransactionView rows for transactions touching any of those accounts,
        newest first, with hidden sides masked, direction and label resolved for this
        perspective and amounts converted to EUR.
        """
        allowed = {name.strip().lower() for name in account_names}
        perspective = Perspective.ADMIN if is_admin else Perspective.VIEWER

        with session_scope(self.engine) as session:
            accounts = session.scalars(select(Account)).all()
            currency_by_name = {
                a.name.strip().lower(): (a.currency or "EUR") for a in accounts
            }
            kinds = {
                a.name.strip().lower(): AccountKind(a.kind) for a in accounts
            }
            rates = self._rates(session)
            statement = (
                select(Transaction)
                .options(
                    selectinload(Transaction.category),
                    selectinload(Transaction.from_account),
                    selectinload(Transaction.to_account),
                )
                .order_by(Transaction.date.desc(), Transaction.id.desc())
            )
            views: List[TransactionView] = []
            for tx in session.scalars(statement):
                from_name = tx.from_account.name if tx.from_account else "-"
                to_name = tx.to_account.name if tx.to_account else "-"
                is_from = from_name.strip().lower() in allowed
                is_to = to_name.strip().lower() in allowed
                if not (is_from or is_to):
                    continue
                currency_account = (
                    to_name if (is_to and not is_from) else from_name
                )
                currency = currency_by_name.get(
                    currency_account.strip().lower(), "EUR"
                )
                category_name = tx.category.name if tx.category else "General"
                views.append(
                    perspective.view(
                        transaction_id=tx.id,
                        date=tx.date,
                        description=tx.description or category_name,
                        category=category_name,
                        kind=TransactionKind(tx.kind),
                        from_account=from_name,
                        to_account=to_name,
                        amount=float(tx.amount),
                        target_amount=(
                            float(tx.target_amount)
                            if tx.target_amount is not None
                            else None
                        ),
                        is_from=is_from,
                        is_to=is_to,
                        currency=currency,
                        rates=rates,
                        kinds=kinds,
                    )
                )
            return views

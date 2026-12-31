from pathlib import Path
from typing import Dict, List, Optional, Tuple

from rapidfuzz import fuzz
from sqlalchemy import Engine, literal_column, select
from sqlalchemy.orm import selectinload

from src.core import config
from src.models.account import AccountKind
from src.models.perspective import AccountView, Perspective, TransactionView
from src.models.transaction import TransactionKind
from src.services.db import create_db_engine, session_scope
from src.services.ledger import derive_balance, incoming_amount, outgoing_amount, to_eur
from src.services.orm import (
    Account,
    Budget,
    Category,
    Currency,
    DescriptionAlias,
    Transaction,
)

# A past description suggests a category once WRatio clears this score. Below it the
# pairs are visibly unrelated ("uber" vs "supermarket" = 67.5, "cash" vs "car wash" = 77).
_DESCRIPTION_MATCH_THRESHOLD = 85

# Three letters are not specific enough to separate "car" from "carpet" (WRatio 90).
_MIN_SUGGESTION_LENGTH = 4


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

    def get_month_expense_eur(self, month: str) -> float:
        """
        Input: a 'YYYY-MM' month string.
        Output: the month's total expense spend in EUR, summed from the stored expense
        rows using each row's account currency and the exchange rates.
        """
        with session_scope(self.engine) as session:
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
        opening balance plus transaction totals and formatted for that perspective.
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
                balance = derive_balance(
                    float(account.opening_balance), total_in, total_out
                )
                views.append(
                    perspective.account_view(
                        name=account.name,
                        currency=account.currency or "EUR",
                        kind=AccountKind(account.kind),
                        opening=float(account.opening_balance),
                        total_in=total_in,
                        total_out=total_out,
                        description=account.description or "",
                        viewer=account_viewer,
                        balance=balance,
                    )
                )
            return views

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
                        target_amount=float(tx.target_amount),
                        is_from=is_from,
                        is_to=is_to,
                        currency=currency,
                        rates=rates,
                        kinds=kinds,
                    )
                )
            return views

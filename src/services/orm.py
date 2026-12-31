from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Declarative base shared by every ORM table."""


class Account(Base):
    """One row of the accounts table."""

    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('current', 'receivable', 'payable', 'saving')",
            name="ck_accounts_kind",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    currency: Mapped[str] = mapped_column(String, nullable=False, default="EUR")
    kind: Mapped[str] = mapped_column(String, nullable=False, default="current")
    opening_balance: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    viewer: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class Category(Base):
    """One row of the per-kind category lists."""

    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("kind", "name", name="uq_categories_kind_name"),
        CheckConstraint(
            "kind IN ('expense', 'income', 'transfer')",
            name="ck_categories_kind",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)


class Transaction(Base):
    """One row of the transactions ledger."""

    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('expense', 'income', 'transfer')",
            name="ck_transactions_kind",
        ),
        CheckConstraint("amount > 0", name="ck_transactions_amount_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[str] = mapped_column(String(10), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id"), nullable=False
    )
    from_account_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("accounts.id"), nullable=True
    )
    to_account_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("accounts.id"), nullable=True
    )
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    target_amount: Mapped[float] = mapped_column(Float, nullable=False)

    category: Mapped["Category"] = relationship("Category")
    from_account: Mapped[Optional["Account"]] = relationship(
        "Account", foreign_keys=[from_account_id]
    )
    to_account: Mapped[Optional["Account"]] = relationship(
        "Account", foreign_keys=[to_account_id]
    )


class Budget(Base):
    """One row of the monthly overall budget allowances."""

    __tablename__ = "budgets"
    __table_args__ = (
        CheckConstraint("allowance >= 0", name="ck_budgets_allowance"),
    )

    month: Mapped[str] = mapped_column(String(7), primary_key=True)
    allowance: Mapped[float] = mapped_column(Float, nullable=False)


class Currency(Base):
    """One row of the currency exchange-rate table (rates are to EUR)."""

    __tablename__ = "currencies"
    __table_args__ = (
        CheckConstraint("rate_to_eur > 0", name="ck_currencies_rate_positive"),
    )

    code: Mapped[str] = mapped_column(String, primary_key=True)
    rate_to_eur: Mapped[float] = mapped_column(Float, nullable=False)


class Viewer(Base):
    """One row of the web portal login accounts."""

    __tablename__ = "viewers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)


class DescriptionAlias(Base):
    """One row mapping a description variant to its drill-down group label."""

    __tablename__ = "description_aliases"

    description: Mapped[str] = mapped_column(String, primary_key=True)
    group_name: Mapped[str] = mapped_column(String, nullable=False)

"""SQLAlchemy ORM models (PostgreSQL schema).

Schema changes go through Alembic (``backend/migrations``), never ``create_all()``.
Money and quantity columns are ``Numeric(..., asdecimal=False)``: PostgreSQL stores exact
decimals while Python code keeps working with floats.

Relationships::

    Portfolio 1 ──< Transaction >── 1 Assets
    Portfolio 1 ──< Positions   >── 1 Assets    (table kept, not used by the API)
"""

import datetime
import enum
from typing import ClassVar

from sqlalchemy import (
    CheckConstraint,
    Date,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Declarative base: ``Base.metadata`` is the target of Alembic autogenerate."""


class TransactionSide(str, enum.Enum):
    """Direction of a transaction (PostgreSQL enum ``transaction_side``)."""

    BUY = "BUY"
    SELL = "SELL"


class Portfolio(Base):
    """A portfolio: a named container of transactions over a date range (table ``portfolio``)."""

    __tablename__ = "portfolio"
    __table_args__ = (
        CheckConstraint("end_date IS NULL OR end_date >= start_date", name="ck_portfolio_end_after_start"),
    )

    #: Surrogate primary key.
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    #: Unique display name.
    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    #: Inception date.
    start_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    #: Closing date, ``None`` while the portfolio is live.
    end_date: Mapped[datetime.date | None] = mapped_column(Date, nullable=True)
    #: Free text.
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Optional manager.
    manager_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    #: Optimistic-locking counter, incremented by SQLAlchemy on every ORM update.
    #: Clients send back the version they read; a mismatch means a concurrent change (409).
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")

    __mapper_args__: ClassVar[dict] = {"version_id_col": version}

    # Children are deleted by PostgreSQL (ON DELETE CASCADE): passive_deletes stops the ORM
    # from loading them all to delete them one by one when a portfolio is deleted.

    #: Static positions (unused by the API); deleted with the portfolio.
    positions: Mapped[list["Positions"]] = relationship(
        "Positions",
        back_populates="portfolio",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    #: Transactions in chronological order (same-day ones by id); deleted with the portfolio.
    transactions: Mapped[list["Transaction"]] = relationship(
        "Transaction",
        back_populates="portfolio",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="(Transaction.date, Transaction.id)",
    )


class Assets(Base):
    """Reference data of a listed instrument (ETF or stock), keyed by its Yahoo ticker (table ``assets``).

    Rows are upserted from an Excel file by
    :func:`backend.api.referential.upload_referential_excel`.
    """

    __tablename__ = "assets"

    #: Yahoo Finance ticker (primary key), e.g. ``CW8.PA``.
    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    #: 12-character ISIN.
    isin: Mapped[str] = mapped_column(String(12), nullable=False)
    #: Instrument name (also used to detect leveraged / inverse ETFs).
    name: Mapped[str] = mapped_column(String, nullable=False)
    #: Trading currency (ISO code).
    currency: Mapped[str] = mapped_column(String, nullable=False)
    #: Total expense ratio as a decimal (``0.0038`` = 0.38 % per year).
    fees: Mapped[float | None] = mapped_column(Numeric(8, 6, asdecimal=False), nullable=True)
    #: Asset class, e.g. Equity, Fixed Income.
    asset_class: Mapped[str | None] = mapped_column(String)
    #: Geographic focus.
    geo_focus: Mapped[str | None] = mapped_column(String)
    #: Category taxonomy, level 1 (broadest).
    asset_category_lv1: Mapped[str | None] = mapped_column(String)
    #: Category taxonomy, level 2.
    asset_category_lv2: Mapped[str | None] = mapped_column(String)
    #: Category taxonomy, level 3.
    asset_category_lv3: Mapped[str | None] = mapped_column(String)
    #: Category taxonomy, level 4 (finest).
    asset_category_lv4: Mapped[str | None] = mapped_column(String)


class Positions(Base):
    """Static link between a portfolio and an asset, unique per (portfolio, symbol) (table ``positions``).

    Kept in the schema but currently unused by the API: positions are computed from
    transactions by :func:`backend.api.transactions.get_positions_view`.
    """

    __tablename__ = "positions"
    __table_args__ = (
        UniqueConstraint("portfolio_id", "symbol", name="uq_positions_portfolio_symbol"),
    )

    #: Surrogate primary key.
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    #: Owning portfolio (``ON DELETE CASCADE``). Indexed by the unique (portfolio_id, symbol).
    portfolio_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("portfolio.id", ondelete="CASCADE"), nullable=False
    )
    #: Held asset.
    symbol: Mapped[str] = mapped_column(
        String(50), ForeignKey("assets.symbol"), nullable=False, index=True
    )

    #: Owning portfolio.
    portfolio: Mapped["Portfolio"] = relationship(
        "Portfolio",
        back_populates="positions",
    )

    #: Asset reference data.
    product: Mapped["Assets"] = relationship("Assets")


class Transaction(Base):
    """A BUY or SELL of an asset in a portfolio (table ``transactions``).

    ``quantity`` is always positive; the direction is given by ``side``. Indexed on
    (portfolio_id, symbol, date), the access path of the positions view.
    """

    __tablename__ = "transactions"
    __table_args__ = (
        Index("ix_transactions_portfolio_symbol_date", "portfolio_id", "symbol", "date"),
        CheckConstraint("quantity > 0", name="ck_transactions_quantity_positive"),
        CheckConstraint("price >= 0", name="ck_transactions_price_non_negative"),
    )

    #: Surrogate primary key.
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    #: Owning portfolio (``ON DELETE CASCADE``). Indexed by ``ix_transactions_portfolio_symbol_date``.
    portfolio_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("portfolio.id", ondelete="CASCADE"), nullable=False
    )
    #: Traded asset (must exist in ``assets``).
    symbol: Mapped[str] = mapped_column(
        String(50), ForeignKey("assets.symbol"), nullable=False, index=True
    )

    #: Trade date.
    date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    #: BUY or SELL.
    side: Mapped[TransactionSide] = mapped_column(
        Enum(TransactionSide, name="transaction_side"), nullable=False
    )
    #: Number of units, always positive.
    quantity: Mapped[float] = mapped_column(Numeric(20, 8, asdecimal=False), nullable=False)
    #: Unit price, in ``currency``.
    price: Mapped[float] = mapped_column(Numeric(20, 8, asdecimal=False), nullable=False)
    #: Fee paid on the trade (added to the cost basis of a BUY, deducted from the realised P&L of a SELL).
    transaction_fee: Mapped[float] = mapped_column(
        Numeric(20, 6, asdecimal=False), nullable=False, default=0.0, server_default="0"
    )
    #: Gross amount; ``quantity * price`` when not supplied.
    amount: Mapped[float | None] = mapped_column(Numeric(20, 6, asdecimal=False), nullable=True)
    #: Trade currency; defaults to the asset currency.
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)

    #: Owning portfolio.
    portfolio: Mapped["Portfolio"] = relationship(
        "Portfolio",
        back_populates="transactions",
    )

    #: Asset reference data. Loaded on access: use ``joinedload`` when reading many transactions.
    asset: Mapped["Assets"] = relationship("Assets")


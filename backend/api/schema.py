"""Pydantic request / response schemas of the portfolio and transaction endpoints.

The analytics endpoints have their own schemas in :mod:`backend.api.analytics.schemas`.
"""

from datetime import date
from enum import Enum

from pydantic import BaseModel, Field, model_validator


class TransactionSide(str, Enum):
    """Direction of a transaction, as exchanged with the API."""

    BUY = "BUY"
    SELL = "SELL"


class Portfolio(BaseModel):
    """Portfolio payload of ``POST`` / ``PUT /admin/portfolio``."""

    name: str
    start_date: date
    end_date: date | None = None
    description: str | None = None
    manager_name: str | None = None

    @model_validator(mode="after")
    def check_dates(self):
        """Reject an ``end_date`` earlier than ``start_date`` (422)."""
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


class PortfolioUpdate(Portfolio):
    """Payload of ``PUT /admin/portfolio/{id}``: the new fields plus the version they replace."""

    #: Version returned when the portfolio was read; 409 if it has changed since.
    version: int


class PortfolioRead(Portfolio):
    """A stored portfolio, as returned by the API."""

    id: int
    #: Optimistic-locking version, to send back with ``PUT`` (and optionally ``DELETE``).
    version: int

    model_config = {
        "from_attributes": True
    }


class TransactionCreate(BaseModel):
    """Payload of ``POST /portfolios/{portfolio_id}/transactions``.

    ``amount`` defaults to ``quantity * price`` and ``currency`` to the asset currency.
    """

    symbol: str
    date: date
    side: TransactionSide
    quantity: float = Field(gt=0, description="Positive quantity; direction is given by `side`")
    price: float = Field(ge=0)
    transaction_fee: float | None = 0.0
    amount: float | None = None
    currency: str | None = None


class TransactionRead(BaseModel):
    """A stored transaction, as returned by the API."""

    id: int
    portfolio_id: int
    symbol: str
    date: date
    side: TransactionSide
    quantity: float
    price: float
    transaction_fee: float | None
    amount: float | None
    currency: str | None

    model_config = {"from_attributes": True}


class PositionViewRow(BaseModel):
    """One line of the positions view: the holding in one asset, computed from its transactions.

    Amounts are in the asset currency (no FX conversion). Market-dependent fields are
    ``None`` when no price could be fetched (``price_error`` then says why) or when the
    position is closed.
    """

    symbol: str
    name: str | None
    currency: str | None
    #: Units held (negative if more was sold than bought).
    current_qty: float
    #: Weighted-average cost per unit, fees included; ``None`` if the position is closed.
    avg_cost: float | None
    #: Cost of the units still held (``current_qty * avg_cost``).
    cost_basis: float
    #: Last close from Yahoo Finance.
    market_price: float | None
    #: ``current_qty * market_price``.
    market_value: float | None
    #: Share of the portfolio market value.
    weight: float | None
    #: P&L locked in by sales, net of their fees.
    realized_pnl: float
    #: ``market_value - cost_basis``.
    unrealized_pnl: float | None
    #: Realised + unrealised P&L.
    total_pnl: float | None
    #: Sum of the transaction fees.
    total_fees: float
    #: ``market_value * fees``: yearly cost of the fund expense ratio.
    estimated_ter_cost_annual: float | None
    #: Share of the portfolio total P&L.
    contribution_to_portfolio_pnl: float | None
    num_transactions: int
    #: Why no market price is available, if so.
    price_error: str | None = None


class PositionViewResponse(BaseModel):
    """Positions view of a portfolio: one row per traded asset plus portfolio totals.

    Totals simply add the rows, regardless of their currencies.
    """

    portfolio_id: int
    portfolio_name: str
    #: Date of the most recent close used, ``None`` without prices.
    asof_used: date | None
    total_market_value: float
    total_cost_basis: float
    total_realized_pnl: float
    total_unrealized_pnl: float
    total_pnl: float
    total_fees: float
    estimated_ter_cost_annual: float
    rows: list[PositionViewRow]

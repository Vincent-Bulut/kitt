"""Align the schema with the cleaned-up models: invariants, fees and indexes.

* CHECK constraints for the invariants Pydantic already enforces at the API
  (quantity > 0, price >= 0, end_date >= start_date), so that writes bypassing the API
  (SQL, pgAdmin) cannot break them either. They are added ``NOT VALID``: enforced for every
  new or updated row, without failing the migration on rows written before. Once
  ``SELECT`` queries confirm there are none, ``ALTER TABLE ... VALIDATE CONSTRAINT``
  checks the old rows too.
* ``transactions.transaction_fee`` becomes NOT NULL with a default of 0: NULL already
  meant "no fee" in the positions view.
* Drops redundant indexes: those on primary keys (already indexed by the key) and those on
  ``portfolio_id`` (covered by ``ix_transactions_portfolio_symbol_date`` and by the unique
  ``(portfolio_id, symbol)`` of positions).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (table, name, condition)
CHECKS = [
    ("portfolio", "ck_portfolio_end_after_start", "end_date IS NULL OR end_date >= start_date"),
    ("transactions", "ck_transactions_quantity_positive", "quantity > 0"),
    ("transactions", "ck_transactions_price_non_negative", "price >= 0"),
]

# (name, table, columns) of the indexes created by 0001 / 0002 that are now redundant
REDUNDANT_INDEXES = [
    ("ix_portfolio_id", "portfolio", ["id"]),
    ("ix_positions_id", "positions", ["id"]),
    ("ix_transactions_id", "transactions", ["id"]),
    ("ix_transactions_portfolio_id", "transactions", ["portfolio_id"]),
    ("ix_positions_portfolio_id", "positions", ["portfolio_id"]),
]

FEE_TYPE = sa.Numeric(20, 6)


def upgrade() -> None:
    for table, name, condition in CHECKS:
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({condition}) NOT VALID")

    op.execute("UPDATE transactions SET transaction_fee = 0 WHERE transaction_fee IS NULL")
    op.alter_column(
        "transactions", "transaction_fee", existing_type=FEE_TYPE, nullable=False, server_default="0"
    )

    for name, table, _ in REDUNDANT_INDEXES:
        op.drop_index(name, table_name=table)


def downgrade() -> None:
    for name, table, columns in reversed(REDUNDANT_INDEXES):
        op.create_index(name, table, columns)

    op.alter_column(
        "transactions", "transaction_fee", existing_type=FEE_TYPE, nullable=True, server_default=None
    )

    for table, name, _ in reversed(CHECKS):
        op.drop_constraint(name, table, type_="check")

"""Add an optimistic-locking version to portfolios.

SQLAlchemy increments ``portfolio.version`` on every ORM update (``version_id_col``) and
adds it to the ``WHERE`` clause, so a write based on a stale read fails instead of
silently overwriting a concurrent change. Existing rows start at 1.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("portfolio", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))


def downgrade() -> None:
    op.drop_column("portfolio", "version")

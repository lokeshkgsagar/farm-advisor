"""add composite index on market_price_history (state, commodity, source, arrival_date)

Revision ID: o1e2f3a4b5c6
Revises: n0d1e2f3a4b5
Create Date: 2026-12-29 21:42:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "o1e2f3a4b5c6"
down_revision: Union[str, Sequence[str], None] = "n0d1e2f3a4b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE_NAME = "market_price_history"
INDEX_NAME = "ix_market_price_history_state_comm_src_date"
INDEX_COLUMNS = ("state", "commodity", "source", "arrival_date")


def upgrade() -> None:
    """Idempotently add composite index if an equivalent index does not already exist."""
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if TABLE_NAME not in set(inspector.get_table_names()):
        return

    existing_indexes = inspector.get_indexes(TABLE_NAME)
    has_equivalent = any(
        idx.get("name") == INDEX_NAME
        or tuple(idx.get("column_names") or ()) == INDEX_COLUMNS
        for idx in existing_indexes
    )
    if not has_equivalent:
        op.create_index(INDEX_NAME, TABLE_NAME, list(INDEX_COLUMNS), unique=False)


def downgrade() -> None:
    """Idempotently drop composite index if present."""
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if TABLE_NAME not in set(inspector.get_table_names()):
        return

    existing_names = {idx.get("name") for idx in inspector.get_indexes(TABLE_NAME)}
    if INDEX_NAME in existing_names:
        op.drop_index(INDEX_NAME, table_name=TABLE_NAME)

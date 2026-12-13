"""sprint3a idempotency keys for offline queue replay

Revision ID: m9c0d1e2f3a4
Revises: l8b9c0d1e2f3
Create Date: 2026-12-13 13:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "m9c0d1e2f3a4"
down_revision: Union[str, Sequence[str], None] = "l8b9c0d1e2f3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _add_client_mutation_id(table_name: str, index_name: str) -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if table_name not in set(inspector.get_table_names()):
        return

    existing_cols = {c["name"] for c in inspector.get_columns(table_name)}
    if "client_mutation_id" not in existing_cols:
        with op.batch_alter_table(table_name, schema=None) as batch_op:
            batch_op.add_column(
                sa.Column("client_mutation_id", sa.String(length=100), nullable=True)
            )

    inspector = sa.inspect(conn)
    existing_indexes = {idx["name"] for idx in inspector.get_indexes(table_name)}
    if index_name not in existing_indexes:
        op.create_index(
            index_name,
            table_name,
            ["client_mutation_id"],
            unique=True,
        )


def _drop_client_mutation_id(table_name: str, index_name: str) -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if table_name not in set(inspector.get_table_names()):
        return

    existing_indexes = {idx["name"] for idx in inspector.get_indexes(table_name)}
    if index_name in existing_indexes:
        op.drop_index(index_name, table_name=table_name)

    existing_cols = {c["name"] for c in inspector.get_columns(table_name)}
    if "client_mutation_id" in existing_cols:
        with op.batch_alter_table(table_name, schema=None) as batch_op:
            batch_op.drop_column("client_mutation_id")


def upgrade() -> None:
    """Idempotently add nullable unique client_mutation_id to dairy pours and finance ledger."""
    _add_client_mutation_id(
        "dairy_collection_logs",
        "ix_dairy_collection_logs_client_mutation_id",
    )
    _add_client_mutation_id(
        "farm_ledger_entries",
        "ix_farm_ledger_entries_client_mutation_id",
    )


def downgrade() -> None:
    """Idempotently drop client_mutation_id indexes and columns."""
    _drop_client_mutation_id(
        "farm_ledger_entries",
        "ix_farm_ledger_entries_client_mutation_id",
    )
    _drop_client_mutation_id(
        "dairy_collection_logs",
        "ix_dairy_collection_logs_client_mutation_id",
    )

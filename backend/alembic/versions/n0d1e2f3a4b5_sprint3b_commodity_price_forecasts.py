"""sprint3b commodity price forecasts table

Revision ID: n0d1e2f3a4b5
Revises: m9c0d1e2f3a4
Create Date: 2026-12-13 13:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "n0d1e2f3a4b5"
down_revision: Union[str, Sequence[str], None] = "m9c0d1e2f3a4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE_NAME = "commodity_price_forecasts"
UNIQUE_NAME = "uq_commodity_price_forecasts_key"
LOOKUP_INDEX = "ix_commodity_price_forecasts_lookup"


def upgrade() -> None:
    """Idempotently create commodity_price_forecasts table and ensure expected columns/indexes exist."""
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = set(inspector.get_table_names())

    if TABLE_NAME not in existing_tables:
        op.create_table(
            TABLE_NAME,
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("commodity", sa.String(length=150), nullable=False),
            sa.Column("state", sa.String(length=150), nullable=False, server_default="Karnataka"),
            sa.Column("market", sa.String(length=150), nullable=False, server_default=""),
            sa.Column("variety", sa.String(length=100), nullable=False, server_default=""),
            sa.Column("horizon_days", sa.Integer(), nullable=False),
            sa.Column("p10", sa.Float(), nullable=False),
            sa.Column("p50", sa.Float(), nullable=False),
            sa.Column("p90", sa.Float(), nullable=False),
            sa.Column("mape", sa.Float(), nullable=True),
            sa.Column("interval_coverage", sa.Float(), nullable=True),
            sa.Column("model_type", sa.String(length=50), nullable=False, server_default="ridge_seasonal"),
            sa.Column("observations_count", sa.Integer(), nullable=True),
            sa.Column("anchor_price", sa.Float(), nullable=True),
            sa.Column("trained_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("commodity", "market", "variety", "horizon_days", name=UNIQUE_NAME),
        )
    else:
        existing_cols = {c["name"] for c in inspector.get_columns(TABLE_NAME)}
        extra_cols = [
            ("p10", sa.Float(), True, None),
            ("p50", sa.Float(), True, None),
            ("p90", sa.Float(), True, None),
            ("mape", sa.Float(), True, None),
            ("interval_coverage", sa.Float(), True, None),
            ("model_type", sa.String(length=50), False, "ridge_seasonal"),
            ("observations_count", sa.Integer(), True, None),
            ("anchor_price", sa.Float(), True, None),
            ("trained_at", sa.DateTime(), True, None),
            ("updated_at", sa.DateTime(), True, None),
        ]
        with op.batch_alter_table(TABLE_NAME, schema=None) as batch_op:
            for col_name, col_type, nullable, default_val in extra_cols:
                if col_name not in existing_cols:
                    kwargs = {"nullable": nullable}
                    if default_val is not None:
                        kwargs["server_default"] = default_val
                    batch_op.add_column(sa.Column(col_name, col_type, **kwargs))

    inspector = sa.inspect(conn)
    existing_indexes = {idx["name"] for idx in inspector.get_indexes(TABLE_NAME)}
    if LOOKUP_INDEX not in existing_indexes:
        op.create_index(LOOKUP_INDEX, TABLE_NAME, ["commodity", "market", "variety"], unique=False)
    for col in ("commodity", "state", "market", "variety"):
        idx_name = f"ix_{TABLE_NAME}_{col}"
        if idx_name not in existing_indexes:
            op.create_index(idx_name, TABLE_NAME, [col], unique=False)


def downgrade() -> None:
    """Idempotently drop commodity_price_forecasts table."""
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if TABLE_NAME not in set(inspector.get_table_names()):
        return

    existing_indexes = {idx["name"] for idx in inspector.get_indexes(TABLE_NAME)}
    for idx_name in (
        LOOKUP_INDEX,
        f"ix_{TABLE_NAME}_variety",
        f"ix_{TABLE_NAME}_market",
        f"ix_{TABLE_NAME}_state",
        f"ix_{TABLE_NAME}_commodity",
    ):
        if idx_name in existing_indexes:
            op.drop_index(idx_name, table_name=TABLE_NAME)

    op.drop_table(TABLE_NAME)

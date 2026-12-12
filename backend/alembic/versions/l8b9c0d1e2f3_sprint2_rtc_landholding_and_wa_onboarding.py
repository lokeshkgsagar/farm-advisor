"""sprint2 rtc landholding fields and whatsapp onboarding state machine

Revision ID: l8b9c0d1e2f3
Revises: k7a8b9c0d1e2
Create Date: 2026-12-13 04:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "l8b9c0d1e2f3"
down_revision: Union[str, Sequence[str], None] = "k7a8b9c0d1e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _add_columns_idempotently(
    table_name: str,
    columns: list[sa.Column],
) -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if table_name not in set(inspector.get_table_names()):
        return

    existing_cols = {c["name"] for c in inspector.get_columns(table_name)}
    missing = [col for col in columns if col.name not in existing_cols]
    if not missing:
        return

    with op.batch_alter_table(table_name, schema=None) as batch_op:
        for col in missing:
            batch_op.add_column(col)


def _drop_columns_idempotently(table_name: str, column_names: list[str]) -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if table_name not in set(inspector.get_table_names()):
        return

    existing_cols = {c["name"] for c in inspector.get_columns(table_name)}
    present = [name for name in column_names if name in existing_cols]
    if not present:
        return

    with op.batch_alter_table(table_name, schema=None) as batch_op:
        for name in present:
            batch_op.drop_column(name)


def upgrade() -> None:
    """Idempotently add Sprint 2 Karnataka RTC fields and WhatsApp 3-step onboarding columns."""
    _add_columns_idempotently(
        "user_locations",
        [
            sa.Column("taluk", sa.String(length=150), nullable=True),
            sa.Column("hobli", sa.String(length=150), nullable=True),
            sa.Column("village", sa.String(length=150), nullable=True),
            sa.Column("survey_number", sa.String(length=100), nullable=True),
            sa.Column("hissa_number", sa.String(length=50), nullable=True),
            sa.Column("irrigation_type", sa.String(length=100), nullable=True),
            sa.Column("soil_type", sa.String(length=100), nullable=True),
            sa.Column("fruits_fid", sa.String(length=100), nullable=True),
            sa.Column("primary_crops", sa.JSON(), nullable=True),
        ],
    )

    _add_columns_idempotently(
        "whatsapp_user_sessions",
        [
            sa.Column("village", sa.String(length=150), nullable=True),
            sa.Column(
                "onboarding_state",
                sa.String(length=32),
                nullable=False,
                server_default="IDLE",
            ),
            sa.Column("total_acres", sa.Float(), nullable=True),
            sa.Column("ownership_type", sa.String(length=50), nullable=True),
            sa.Column("primary_crops", sa.JSON(), nullable=True),
        ],
    )


def downgrade() -> None:
    """Idempotently remove Sprint 2 RTC and WhatsApp onboarding columns."""
    _drop_columns_idempotently(
        "whatsapp_user_sessions",
        ["primary_crops", "ownership_type", "total_acres", "onboarding_state", "village"],
    )
    _drop_columns_idempotently(
        "user_locations",
        [
            "primary_crops",
            "fruits_fid",
            "soil_type",
            "irrigation_type",
            "hissa_number",
            "survey_number",
            "village",
            "hobli",
            "taluk",
        ],
    )

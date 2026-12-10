"""add multi-product photo and voice expense fields to farm_ledger_entries

Revision ID: j6f7a8b9c0d1
Revises: i5e6f7a8b9c0
Create Date: 2026-12-10 12:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "j6f7a8b9c0d1"
down_revision: Union[str, Sequence[str], None] = "i5e6f7a8b9c0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add detected_products, unreadable_count, entry_source, and district to farm_ledger_entries."""
    with op.batch_alter_table("farm_ledger_entries", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "detected_products",
                sa.JSON(),
                nullable=True,
                server_default=sa.text("'[]'"),
            )
        )
        batch_op.add_column(
            sa.Column(
                "unreadable_count",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("0"),
            )
        )
        batch_op.add_column(
            sa.Column(
                "entry_source",
                sa.String(length=50),
                nullable=False,
                server_default="manual",
            )
        )
        batch_op.add_column(
            sa.Column("district", sa.String(length=150), nullable=True)
        )
        batch_op.create_index(
            batch_op.f("ix_farm_ledger_entries_district"),
            ["district"],
            unique=False,
        )


def downgrade() -> None:
    """Remove detected_products, unreadable_count, entry_source, and district from farm_ledger_entries."""
    with op.batch_alter_table("farm_ledger_entries", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_farm_ledger_entries_district"))
        batch_op.drop_column("district")
        batch_op.drop_column("entry_source")
        batch_op.drop_column("unreadable_count")
        batch_op.drop_column("detected_products")

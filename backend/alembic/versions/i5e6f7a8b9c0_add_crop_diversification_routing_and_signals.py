"""add crop diversification agronomist specialization and signals table

Revision ID: i5e6f7a8b9c0
Revises: h4d5e6f7a8b9
Create Date: 2026-12-10 02:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "i5e6f7a8b9c0"
down_revision: Union[str, Sequence[str], None] = "h4d5e6f7a8b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add crop specialization columns to service_contacts and create diversification_signals."""
    with op.batch_alter_table("service_contacts", schema=None) as batch_op:
        batch_op.add_column(sa.Column("crop_domains", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("specific_crops", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("whatsapp_number", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("languages", sa.JSON(), nullable=True))
        batch_op.add_column(
            sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.true())
        )

    op.create_table(
        "diversification_signals",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("farmer_hash", sa.String(length=128), nullable=True),
        sa.Column("district", sa.String(length=150), nullable=False),
        sa.Column("taluk", sa.String(length=150), nullable=True),
        sa.Column("soil_type", sa.String(length=120), nullable=True),
        sa.Column("current_crops", sa.JSON(), nullable=True),
        sa.Column("target_crop", sa.String(length=150), nullable=False),
        sa.Column("crop_category", sa.String(length=100), nullable=True),
        sa.Column("water_requirement", sa.String(length=100), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("intent_score", sa.Integer(), nullable=False),
        sa.Column("agronomist_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("diversification_signals", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_diversification_signals_created_at"),
            ["created_at"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_diversification_signals_district"),
            ["district"],
            unique=False,
        )
        batch_op.create_index(
            "ix_diversification_signals_district_crop_created",
            ["district", "target_crop", "created_at"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_diversification_signals_id"),
            ["id"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_diversification_signals_target_crop"),
            ["target_crop"],
            unique=False,
        )


def downgrade() -> None:
    """Drop diversification_signals and remove service_contacts crop specialization columns."""
    with op.batch_alter_table("diversification_signals", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_diversification_signals_target_crop"))
        batch_op.drop_index(batch_op.f("ix_diversification_signals_id"))
        batch_op.drop_index("ix_diversification_signals_district_crop_created")
        batch_op.drop_index(batch_op.f("ix_diversification_signals_district"))
        batch_op.drop_index(batch_op.f("ix_diversification_signals_created_at"))

    op.drop_table("diversification_signals")

    with op.batch_alter_table("service_contacts", schema=None) as batch_op:
        batch_op.drop_column("is_verified")
        batch_op.drop_column("languages")
        batch_op.drop_column("whatsapp_number")
        batch_op.drop_column("specific_crops")
        batch_op.drop_column("crop_domains")

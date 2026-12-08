"""add agri_demand_signals table for anonymized demand intelligence

Revision ID: h4d5e6f7a8b9
Revises: g3c4d5e6f7a8
Create Date: 2026-12-08 21:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'h4d5e6f7a8b9'
down_revision: Union[str, Sequence[str], None] = 'g3c4d5e6f7a8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create anonymized agri_demand_signals table and composite indexes."""
    op.create_table(
        'agri_demand_signals',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('signal_source', sa.String(length=64), nullable=False),
        sa.Column('crop_name', sa.String(length=150), nullable=True),
        sa.Column('detected_issue_or_topic', sa.String(length=200), nullable=True),
        sa.Column('input_category', sa.String(length=64), nullable=True),
        sa.Column('recommended_molecule_or_product', sa.String(length=250), nullable=True),
        sa.Column('district', sa.String(length=150), nullable=True),
        sa.Column('taluk', sa.String(length=150), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('agri_demand_signals', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_agri_demand_signals_created_at'), ['created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_agri_demand_signals_crop_name'), ['crop_name'], unique=False)
        batch_op.create_index(batch_op.f('ix_agri_demand_signals_detected_issue_or_topic'), ['detected_issue_or_topic'], unique=False)
        batch_op.create_index(batch_op.f('ix_agri_demand_signals_district'), ['district'], unique=False)
        batch_op.create_index('ix_agri_demand_signals_district_created', ['district', 'created_at'], unique=False)
        batch_op.create_index('ix_agri_demand_signals_district_crop_created', ['district', 'crop_name', 'created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_agri_demand_signals_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_agri_demand_signals_input_category'), ['input_category'], unique=False)
        batch_op.create_index(batch_op.f('ix_agri_demand_signals_signal_source'), ['signal_source'], unique=False)
        batch_op.create_index(batch_op.f('ix_agri_demand_signals_taluk'), ['taluk'], unique=False)


def downgrade() -> None:
    """Drop agri_demand_signals table and indexes."""
    with op.batch_alter_table('agri_demand_signals', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_agri_demand_signals_taluk'))
        batch_op.drop_index(batch_op.f('ix_agri_demand_signals_signal_source'))
        batch_op.drop_index(batch_op.f('ix_agri_demand_signals_input_category'))
        batch_op.drop_index(batch_op.f('ix_agri_demand_signals_id'))
        batch_op.drop_index('ix_agri_demand_signals_district_crop_created')
        batch_op.drop_index('ix_agri_demand_signals_district_created')
        batch_op.drop_index(batch_op.f('ix_agri_demand_signals_district'))
        batch_op.drop_index(batch_op.f('ix_agri_demand_signals_detected_issue_or_topic'))
        batch_op.drop_index(batch_op.f('ix_agri_demand_signals_crop_name'))
        batch_op.drop_index(batch_op.f('ix_agri_demand_signals_created_at'))

    op.drop_table('agri_demand_signals')

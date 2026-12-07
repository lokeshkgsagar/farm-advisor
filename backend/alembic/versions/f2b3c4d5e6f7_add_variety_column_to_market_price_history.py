"""add variety column to market_price_history

Revision ID: f2b3c4d5e6f7
Revises: e1a2b3c4d5e6
Create Date: 2026-12-07 19:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f2b3c4d5e6f7'
down_revision: Union[str, Sequence[str], None] = 'e1a2b3c4d5e6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add nullable variety column and index to market_price_history."""
    with op.batch_alter_table('market_price_history', schema=None) as batch_op:
        batch_op.add_column(sa.Column('variety', sa.String(length=100), nullable=True))
        batch_op.create_index(
            batch_op.f('ix_market_price_history_variety'),
            ['variety'],
            unique=False,
        )


def downgrade() -> None:
    """Remove variety column and index from market_price_history."""
    with op.batch_alter_table('market_price_history', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_market_price_history_variety'))
        batch_op.drop_column('variety')

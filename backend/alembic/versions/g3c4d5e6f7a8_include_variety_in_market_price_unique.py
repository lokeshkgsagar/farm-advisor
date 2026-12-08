"""include variety in market_price_history unique constraint

Revision ID: g3c4d5e6f7a8
Revises: f2b3c4d5e6f7
Create Date: 2026-12-08 01:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'g3c4d5e6f7a8'
down_revision: Union[str, Sequence[str], None] = 'f2b3c4d5e6f7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Make variety non-null (default '') and include it in MarketPriceHistory unique constraint."""
    conn = op.get_bind()
    conn.execute(sa.text("UPDATE market_price_history SET variety = '' WHERE variety IS NULL"))

    with op.batch_alter_table('market_price_history', schema=None) as batch_op:
        batch_op.alter_column(
            'variety',
            existing_type=sa.String(length=100),
            nullable=False,
            server_default='',
        )
        batch_op.drop_constraint('uq_market_price_history_comm_state_mkt_date', type_='unique')
        batch_op.create_unique_constraint(
            'uq_market_price_history_comm_state_mkt_date_var',
            ['commodity', 'state', 'market_name', 'arrival_date', 'variety'],
        )


def downgrade() -> None:
    """Revert unique constraint back to (commodity, state, market_name, arrival_date)."""
    with op.batch_alter_table('market_price_history', schema=None) as batch_op:
        batch_op.drop_constraint('uq_market_price_history_comm_state_mkt_date_var', type_='unique')
        batch_op.create_unique_constraint(
            'uq_market_price_history_comm_state_mkt_date',
            ['commodity', 'state', 'market_name', 'arrival_date'],
        )
        batch_op.alter_column(
            'variety',
            existing_type=sa.String(length=100),
            nullable=True,
            server_default=None,
        )

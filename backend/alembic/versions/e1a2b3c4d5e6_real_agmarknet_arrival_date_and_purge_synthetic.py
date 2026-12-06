"""add arrival_date to market_price_history and purge synthetic rows

Revision ID: e1a2b3c4d5e6
Revises: cd239c5bf149
Create Date: 2026-12-07 02:30:00.000000

"""
from datetime import date, datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e1a2b3c4d5e6'
down_revision: Union[str, Sequence[str], None] = 'cd239c5bf149'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema: purge synthetic price rows and key market_price_history by arrival_date."""
    conn = op.get_bind()

    # 1. Clean out any synthetic/seeded price rows across market history tables
    conn.execute(
        sa.text(
            "DELETE FROM market_price_history "
            "WHERE source NOT IN ('agmarknet_live', 'agmarknet_official_csv')"
        )
    )
    conn.execute(sa.text("DELETE FROM two_week_history"))
    conn.execute(sa.text("DELETE FROM seasonal_historical_prices"))

    # 2. Add arrival_date column initially nullable, backfill real rows in Python, then enforce NOT NULL
    with op.batch_alter_table('market_price_history', schema=None) as batch_op:
        batch_op.add_column(sa.Column('arrival_date', sa.Date(), nullable=True))

    rows = conn.execute(
        sa.text("SELECT id, recorded_at, year, month FROM market_price_history")
    ).fetchall()
    for row in rows:
        row_id, rec_at, yr, mo = row[0], row[1], row[2], row[3]
        resolved_date = None
        if isinstance(rec_at, datetime):
            resolved_date = rec_at.date()
        elif isinstance(rec_at, date):
            resolved_date = rec_at
        elif isinstance(rec_at, str) and len(rec_at) >= 10:
            try:
                resolved_date = date.fromisoformat(rec_at[:10])
            except ValueError:
                resolved_date = None
        if resolved_date is None:
            try:
                resolved_date = date(int(yr), int(mo), 15)
            except Exception:
                resolved_date = date.today()
        conn.execute(
            sa.text("UPDATE market_price_history SET arrival_date = :d WHERE id = :id"),
            {"d": resolved_date, "id": row_id},
        )

    with op.batch_alter_table('market_price_history', schema=None) as batch_op:
        batch_op.alter_column('arrival_date', existing_type=sa.Date(), nullable=False)
        batch_op.drop_constraint('uq_market_price_history_comm_state_mkt_ym', type_='unique')
        batch_op.drop_index('ix_market_price_history_comm_ym')
        batch_op.create_unique_constraint(
            'uq_market_price_history_comm_state_mkt_date',
            ['commodity', 'state', 'market_name', 'arrival_date'],
        )
        batch_op.create_index(
            'ix_market_price_history_comm_date',
            ['commodity', 'arrival_date'],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f('ix_market_price_history_arrival_date'),
            ['arrival_date'],
            unique=False,
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('market_price_history', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_market_price_history_arrival_date'))
        batch_op.drop_index('ix_market_price_history_comm_date')
        batch_op.drop_constraint('uq_market_price_history_comm_state_mkt_date', type_='unique')
        batch_op.create_index('ix_market_price_history_comm_ym', ['commodity', 'year', 'month'], unique=False)
        batch_op.create_unique_constraint(
            'uq_market_price_history_comm_state_mkt_ym',
            ['commodity', 'state', 'market_name', 'year', 'month'],
        )
        batch_op.drop_column('arrival_date')

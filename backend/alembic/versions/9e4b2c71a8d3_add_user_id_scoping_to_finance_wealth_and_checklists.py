"""add user_id scoping to finance, wealth, and checklist tables

Revision ID: 9e4b2c71a8d3
Revises: dc7e75f6a575
Create Date: 2026-12-05 15:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9e4b2c71a8d3'
down_revision: Union[str, Sequence[str], None] = 'dc7e75f6a575'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('farm_ledger_entries', schema=None) as batch_op:
        batch_op.add_column(sa.Column('user_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_farm_ledger_entries_user_id'), ['user_id'], unique=False)
        batch_op.create_foreign_key('fk_farm_ledger_entries_user_id_users', 'users', ['user_id'], ['id'])

    with op.batch_alter_table('notification_checklist_progress', schema=None) as batch_op:
        batch_op.add_column(sa.Column('user_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_notification_checklist_progress_user_id'), ['user_id'], unique=False)
        batch_op.create_foreign_key('fk_notification_checklist_progress_user_id_users', 'users', ['user_id'], ['id'])

    with op.batch_alter_table('user_loans', schema=None) as batch_op:
        batch_op.add_column(sa.Column('user_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_user_loans_user_id'), ['user_id'], unique=False)
        batch_op.create_foreign_key('fk_user_loans_user_id_users', 'users', ['user_id'], ['id'])

    with op.batch_alter_table('wealth_plan_profiles', schema=None) as batch_op:
        batch_op.add_column(sa.Column('user_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_wealth_plan_profiles_user_id'), ['user_id'], unique=False)
        batch_op.create_foreign_key('fk_wealth_plan_profiles_user_id_users', 'users', ['user_id'], ['id'])


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('wealth_plan_profiles', schema=None) as batch_op:
        batch_op.drop_constraint('fk_wealth_plan_profiles_user_id_users', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_wealth_plan_profiles_user_id'))
        batch_op.drop_column('user_id')

    with op.batch_alter_table('user_loans', schema=None) as batch_op:
        batch_op.drop_constraint('fk_user_loans_user_id_users', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_user_loans_user_id'))
        batch_op.drop_column('user_id')

    with op.batch_alter_table('notification_checklist_progress', schema=None) as batch_op:
        batch_op.drop_constraint('fk_notification_checklist_progress_user_id_users', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_notification_checklist_progress_user_id'))
        batch_op.drop_column('user_id')

    with op.batch_alter_table('farm_ledger_entries', schema=None) as batch_op:
        batch_op.drop_constraint('fk_farm_ledger_entries_user_id_users', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_farm_ledger_entries_user_id'))
        batch_op.drop_column('user_id')

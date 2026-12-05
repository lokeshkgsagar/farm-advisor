"""add vet doctor verification fields

Revision ID: bb2885202133
Revises: 9e4b2c71a8d3
Create Date: 2026-12-06 00:43:53.721419

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'bb2885202133'
down_revision: Union[str, Sequence[str], None] = '9e4b2c71a8d3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('vet_doctors', schema=None) as batch_op:
        batch_op.add_column(sa.Column('verification_status', sa.String(length=50), nullable=False, server_default='approved'))
        batch_op.add_column(sa.Column('registration_number', sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column('submitted_by_user_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('verified_by_admin', sa.String(length=150), nullable=True))
        batch_op.create_index(batch_op.f('ix_vet_doctors_verification_status'), ['verification_status'], unique=False)
        batch_op.create_foreign_key('fk_vet_doctors_submitted_by_user_id_users', 'users', ['submitted_by_user_id'], ['id'])


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('vet_doctors', schema=None) as batch_op:
        batch_op.drop_constraint('fk_vet_doctors_submitted_by_user_id_users', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_vet_doctors_verification_status'))
        batch_op.drop_column('verified_by_admin')
        batch_op.drop_column('submitted_by_user_id')
        batch_op.drop_column('registration_number')
        batch_op.drop_column('verification_status')

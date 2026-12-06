"""add agronomist verification to service contacts

Revision ID: 960eada8d480
Revises: 5a270d84bb08
Create Date: 2026-12-06 12:19:40.919127

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '960eada8d480'
down_revision: Union[str, Sequence[str], None] = '5a270d84bb08'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('service_contacts', schema=None) as batch_op:
        batch_op.add_column(sa.Column('verification_status', sa.String(length=50), nullable=False, server_default='approved'))
        batch_op.add_column(sa.Column('specialization', sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column('qualification_or_reg', sa.String(length=150), nullable=True))
        batch_op.add_column(sa.Column('submitted_by_user_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('verified_by_admin', sa.String(length=150), nullable=True))
        batch_op.create_index(batch_op.f('ix_service_contacts_verification_status'), ['verification_status'], unique=False)
        batch_op.create_foreign_key('fk_service_contacts_submitted_by_user_id_users', 'users', ['submitted_by_user_id'], ['id'])


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('service_contacts', schema=None) as batch_op:
        batch_op.drop_constraint('fk_service_contacts_submitted_by_user_id_users', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_service_contacts_verification_status'))
        batch_op.drop_column('verified_by_admin')
        batch_op.drop_column('submitted_by_user_id')
        batch_op.drop_column('qualification_or_reg')
        batch_op.drop_column('specialization')
        batch_op.drop_column('verification_status')

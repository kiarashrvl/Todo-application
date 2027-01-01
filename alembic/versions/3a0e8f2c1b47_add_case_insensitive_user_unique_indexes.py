"""add case-insensitive user unique indexes

Revision ID: 3a0e8f2c1b47
Revises: 4fd8e2a1c9b7
Create Date: 2027-01-01 14:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '3a0e8f2c1b47'
down_revision: Union[str, Sequence[str], None] = '4fd8e2a1c9b7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        'uq_users_email_lower',
        'users',
        [sa.text('lower(email)')],
        unique=True,
    )
    op.create_index(
        'uq_users_username_lower',
        'users',
        [sa.text('lower(username)')],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index('uq_users_username_lower', table_name='users')
    op.drop_index('uq_users_email_lower', table_name='users')

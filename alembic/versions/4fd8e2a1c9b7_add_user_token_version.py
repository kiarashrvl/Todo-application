"""add user token version

Revision ID: 4fd8e2a1c9b7
Revises: c4657ba13b79
Create Date: 2026-12-29 01:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '4fd8e2a1c9b7'
down_revision: Union[str, Sequence[str], None] = 'c4657ba13b79'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'users',
        sa.Column(
            'token_version',
            sa.Integer(),
            server_default=sa.text('1'),
            nullable=False,
        ),
    )
def downgrade() -> None:
    op.drop_column('users', 'token_version')

"""welcome tokens on wallets (spent per AI reply)

Revision ID: 0014
Revises: 0013
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0014'
down_revision: Union[str, Sequence[str], None] = '0013'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('wallets', sa.Column('tokens', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('wallet_transactions', sa.Column('tokens_delta', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('wallet_transactions', sa.Column('tokens_after', sa.Integer(), nullable=False, server_default='0'))


def downgrade() -> None:
    op.drop_column('wallet_transactions', 'tokens_after')
    op.drop_column('wallet_transactions', 'tokens_delta')
    op.drop_column('wallets', 'tokens')

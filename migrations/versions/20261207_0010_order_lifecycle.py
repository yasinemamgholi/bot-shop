"""order lifecycle columns (paid/shipped/delivered timestamps, tracking code)

Revision ID: 0010
Revises: 0009
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0010'
down_revision: Union[str, None] = '0009'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for col in ('paid_at', 'shipped_at', 'delivered_at'):
        op.add_column('orders', sa.Column(col, sa.DateTime(timezone=True), nullable=True))
    op.add_column('orders', sa.Column('tracking_code', sa.String(64), nullable=True))
    op.create_index('ix_orders_awaiting_review', 'orders', ['created_at'],
                    postgresql_where=sa.text("status = 'awaiting_review'"))


def downgrade() -> None:
    op.drop_index('ix_orders_awaiting_review', table_name='orders')
    op.drop_column('orders', 'tracking_code')
    for col in ('delivered_at', 'shipped_at', 'paid_at'):
        op.drop_column('orders', col)

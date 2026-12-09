"""receipt anti-reuse index covers only live receipts (submitted/approved)

Revision ID: 0009
Revises: 0008
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0009'
down_revision: Union[str, None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index('uq_payments_receipt_unique', table_name='payments',
                  postgresql_where=sa.text('receipt_file_unique_id IS NOT NULL'))
    op.create_index('uq_payments_receipt_unique', 'payments', ['receipt_file_unique_id'], unique=True,
                    postgresql_where=sa.text("receipt_file_unique_id IS NOT NULL AND status IN ('submitted', 'approved')"))


def downgrade() -> None:
    op.drop_index('uq_payments_receipt_unique', table_name='payments',
                  postgresql_where=sa.text("receipt_file_unique_id IS NOT NULL AND status IN ('submitted', 'approved')"))
    op.create_index('uq_payments_receipt_unique', 'payments', ['receipt_file_unique_id'], unique=True,
                    postgresql_where=sa.text('receipt_file_unique_id IS NOT NULL'))

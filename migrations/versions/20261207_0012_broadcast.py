"""broadcasts, recipients, user opt-out

Revision ID: 0012
Revises: 0011
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0012'
down_revision: Union[str, None] = '0011'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('broadcast_opt_out', sa.Boolean(), server_default='false', nullable=False))
    op.create_table(
        'broadcasts',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('created_by', sa.BigInteger(), nullable=False),
        sa.Column('audience', sa.String(10), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('photo_file_id', sa.String(255)),
        sa.Column('status', sa.String(10), server_default='sending', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('sending', 'done', 'cancelled')", name=op.f('ck_broadcasts_status_valid')),
        sa.CheckConstraint("audience IN ('all', 'buyers')", name=op.f('ck_broadcasts_audience_valid')),
    )
    op.create_index('uq_broadcasts_one_running', 'broadcasts', ['status'], unique=True,
                    postgresql_where=sa.text("status = 'sending'"))
    op.create_table(
        'broadcast_recipients',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('broadcast_id', sa.Integer(), sa.ForeignKey('broadcasts.id', ondelete='CASCADE'), nullable=False),
        sa.Column('telegram_id', sa.BigInteger(), nullable=False),
        sa.Column('status', sa.String(10), server_default='pending', nullable=False),
        sa.Column('attempts', sa.Integer(), server_default='0', nullable=False),
        sa.Column('claimed_at', sa.DateTime(timezone=True)),
        sa.Column('error', sa.String(120)),
        sa.CheckConstraint("status IN ('pending', 'sending', 'sent', 'blocked', 'failed', 'skipped')",
                           name=op.f('ck_broadcast_recipients_status_valid')),
    )
    op.create_index('uq_broadcast_recipient', 'broadcast_recipients', ['broadcast_id', 'telegram_id'], unique=True)
    op.create_index('ix_broadcast_recipients_pending', 'broadcast_recipients', ['broadcast_id', 'id'],
                    postgresql_where=sa.text("status = 'pending'"))


def downgrade() -> None:
    op.drop_index('ix_broadcast_recipients_pending', table_name='broadcast_recipients')
    op.drop_index('uq_broadcast_recipient', table_name='broadcast_recipients')
    op.drop_table('broadcast_recipients')
    op.drop_index('uq_broadcasts_one_running', table_name='broadcasts')
    op.drop_table('broadcasts')
    op.drop_column('users', 'broadcast_opt_out')

"""coupons, coupon redemptions, order discount snapshot

Revision ID: 0011
Revises: 0010
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0011'
down_revision: Union[str, None] = '0010'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'coupons',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('code', sa.String(20), nullable=False),
        sa.Column('kind', sa.String(10), nullable=False),
        sa.Column('value', sa.BigInteger(), nullable=False),
        sa.Column('max_discount', sa.BigInteger()),
        sa.Column('min_subtotal', sa.BigInteger(), server_default='0', nullable=False),
        sa.Column('usage_limit', sa.Integer()),
        sa.Column('per_user_limit', sa.Integer(), server_default='1', nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True)),
        sa.Column('is_active', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("kind IN ('percent', 'fixed')", name=op.f('ck_coupons_kind_valid')),
        sa.CheckConstraint("value > 0 AND (kind <> 'percent' OR value <= 100)", name=op.f('ck_coupons_value_valid')),
        sa.CheckConstraint('max_discount IS NULL OR max_discount > 0', name=op.f('ck_coupons_max_discount_positive')),
        sa.CheckConstraint('min_subtotal >= 0', name=op.f('ck_coupons_min_subtotal_non_negative')),
        sa.CheckConstraint('usage_limit IS NULL OR usage_limit > 0', name=op.f('ck_coupons_usage_limit_positive')),
        sa.CheckConstraint('per_user_limit > 0', name=op.f('ck_coupons_per_user_limit_positive')),
        sa.CheckConstraint("code ~ '^[A-Z0-9_-]{3,20}$'", name=op.f('ck_coupons_code_format')),
    )
    op.create_index('uq_coupons_code', 'coupons', ['code'], unique=True)
    op.create_table(
        'coupon_redemptions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('coupon_id', sa.Integer(), sa.ForeignKey('coupons.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('order_id', sa.Integer(), sa.ForeignKey('orders.id', ondelete='CASCADE'), nullable=False),
        sa.Column('amount', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('released_at', sa.DateTime(timezone=True)),
        sa.CheckConstraint('amount > 0', name=op.f('ck_coupon_redemptions_amount_positive')),
    )
    op.create_index('uq_coupon_redemptions_order', 'coupon_redemptions', ['order_id'], unique=True)
    op.create_index('ix_coupon_redemptions_coupon_user', 'coupon_redemptions', ['coupon_id', 'user_id'],
                    postgresql_where=sa.text('released_at IS NULL'))

    op.add_column('orders', sa.Column('coupon_id', sa.Integer(), sa.ForeignKey('coupons.id', ondelete='SET NULL')))
    op.add_column('orders', sa.Column('coupon_code', sa.String(20)))
    op.add_column('orders', sa.Column('discount', sa.BigInteger(), server_default='0', nullable=False))
    op.drop_constraint(op.f('ck_orders_totals_consistent'), 'orders', type_='check')
    op.create_check_constraint(
        op.f('ck_orders_totals_consistent'), 'orders',
        'subtotal > 0 AND shipping_fee >= 0 AND discount >= 0 AND discount < subtotal '
        'AND total = subtotal + shipping_fee - discount')


def downgrade() -> None:
    op.drop_constraint(op.f('ck_orders_totals_consistent'), 'orders', type_='check')
    op.create_check_constraint(
        op.f('ck_orders_totals_consistent'), 'orders',
        'subtotal > 0 AND shipping_fee >= 0 AND total = subtotal + shipping_fee')
    op.drop_column('orders', 'discount')
    op.drop_column('orders', 'coupon_code')
    op.drop_column('orders', 'coupon_id')
    op.drop_index('ix_coupon_redemptions_coupon_user', table_name='coupon_redemptions')
    op.drop_index('uq_coupon_redemptions_order', table_name='coupon_redemptions')
    op.drop_table('coupon_redemptions')
    op.drop_index('uq_coupons_code', table_name='coupons')
    op.drop_table('coupons')

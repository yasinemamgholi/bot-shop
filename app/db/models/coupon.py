from datetime import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class Coupon(TimestampMixin, Base):
    """A discount code. `kind` is 'percent' (value 1..100, optional cap `max_discount`) or 'fixed'
    (value in toman). The discount always applies to the goods subtotal, never to shipping, and
    can never make the order free (see orders.discount < subtotal)."""

    __tablename__ = "coupons"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), nullable=False)  # stored upper-case
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    value: Mapped[int] = mapped_column(BigInteger, nullable=False)
    max_discount: Mapped[int | None] = mapped_column(BigInteger)
    min_subtotal: Mapped[int] = mapped_column(BigInteger, server_default="0", nullable=False)
    usage_limit: Mapped[int | None] = mapped_column(Integer)  # total uses across customers; NULL = unlimited
    per_user_limit: Mapped[int] = mapped_column(Integer, server_default="1", nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true", nullable=False)
    created_by: Mapped[int] = mapped_column(BigInteger, nullable=False)

    __table_args__ = (
        CheckConstraint("kind IN ('percent', 'fixed')", name="kind_valid"),
        CheckConstraint("value > 0 AND (kind <> 'percent' OR value <= 100)", name="value_valid"),
        CheckConstraint("max_discount IS NULL OR max_discount > 0", name="max_discount_positive"),
        CheckConstraint("min_subtotal >= 0", name="min_subtotal_non_negative"),
        CheckConstraint("usage_limit IS NULL OR usage_limit > 0", name="usage_limit_positive"),
        CheckConstraint("per_user_limit > 0", name="per_user_limit_positive"),
        CheckConstraint("code ~ '^[A-Z0-9_-]{3,20}$'", name="code_format"),
        Index("uq_coupons_code", "code", unique=True),
    )


class CouponRedemption(Base):
    """One use of a coupon, tied to exactly one order. Released (released_at set) when the order is
    cancelled or expires, so the use goes back to the pool."""

    __tablename__ = "coupon_redemptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    coupon_id: Mapped[int] = mapped_column(ForeignKey("coupons.id", ondelete="RESTRICT"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        Index("uq_coupon_redemptions_order", "order_id", unique=True),
        Index("ix_coupon_redemptions_coupon_user", "coupon_id", "user_id", postgresql_where=text("released_at IS NULL")),
    )

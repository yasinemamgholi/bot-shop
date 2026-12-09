from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Sequence,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class OrderStatus(StrEnum):
    PENDING_PAYMENT = "pending_payment"  # stock reserved, waiting for the customer's receipt
    AWAITING_REVIEW = "awaiting_review"  # receipt uploaded; an admin must verify it
    PAID = "paid"  # an admin approved the payment (Phase 8)
    PROCESSING = "processing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    EXPIRED = "expired"  # payment window passed without a receipt


# Statuses in which the order still HOLDS reserved stock.
RESERVING = (OrderStatus.PENDING_PAYMENT, OrderStatus.AWAITING_REVIEW, OrderStatus.PAID, OrderStatus.PROCESSING)

# The ONLY legal status moves; every service transition goes through this table.
TRANSITIONS: dict[str, frozenset[str]] = {
    "pending_payment": frozenset({"awaiting_review", "cancelled", "expired"}),
    "awaiting_review": frozenset({"paid", "pending_payment", "cancelled"}),
    "paid": frozenset({"processing", "cancelled"}),
    "processing": frozenset({"shipped", "cancelled"}),
    "shipped": frozenset({"delivered"}),
    "delivered": frozenset(),
    "cancelled": frozenset(),
    "expired": frozenset(),
}


class PaymentStatus(StrEnum):
    PENDING = "pending"  # instructions shown, nothing received
    SUBMITTED = "submitted"  # receipt received, not yet verified (NEVER means "paid")
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"  # the order was cancelled/expired while this attempt was open


def _in(column: str, enum: type[StrEnum]) -> str:
    return f"{column} IN ({', '.join(repr(m.value) for m in enum)})"


class PaymentAccount(TimestampMixin, Base):
    """A bank card the owner receives card-to-card payments on. Managed in the admin panel."""

    __tablename__ = "payment_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    bank_name: Mapped[str] = mapped_column(String(60), nullable=False)
    holder_name: Mapped[str] = mapped_column(String(100), nullable=False)
    card_number: Mapped[str] = mapped_column(String(16), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)

    __table_args__ = (
        CheckConstraint("card_number ~ '^[0-9]{16}$'", name="card_number_format"),
        Index("uq_payment_accounts_card_number", "card_number", unique=True),
    )


order_number_seq = Sequence("order_number_seq", start=100001, metadata=Base.metadata)


class Order(TimestampMixin, Base):
    """Everything a customer bought, with SNAPSHOTS of prices, shipping and address: later edits
    of products, shipping methods or addresses never alter an existing order."""

    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Human-facing number (#100001...). Sequence gaps are normal (rollbacks).
    number: Mapped[int] = mapped_column(
        BigInteger, order_number_seq, server_default=order_number_seq.next_value(), nullable=False
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), server_default="pending_payment", nullable=False)
    # f"{cart_revision}": one confirmed cart state can create at most one order per user.
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)

    subtotal: Mapped[int] = mapped_column(BigInteger, nullable=False)
    shipping_fee: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # Coupon snapshot: the discount is fixed at order time (code kept even if the coupon is deleted).
    discount: Mapped[int] = mapped_column(BigInteger, server_default="0", nullable=False)
    coupon_id: Mapped[int | None] = mapped_column(ForeignKey("coupons.id", ondelete="SET NULL"))
    coupon_code: Mapped[str | None] = mapped_column(String(20))

    shipping_method_id: Mapped[int | None] = mapped_column(
        ForeignKey("shipping_methods.id", ondelete="SET NULL")
    )
    shipping_name: Mapped[str] = mapped_column(String(60), nullable=False)
    shipping_icon: Mapped[str] = mapped_column(String(8), nullable=False)
    # Address snapshot (all NULL for in-store pickup).
    recipient_name: Mapped[str | None] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(15))
    province: Mapped[str | None] = mapped_column(String(50))
    city: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(Text)
    postal_code: Mapped[str | None] = mapped_column(String(10))

    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(String(200))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    tracking_code: Mapped[str | None] = mapped_column(String(64))

    __table_args__ = (
        CheckConstraint(_in("status", OrderStatus), name="status_valid"),
        CheckConstraint(
            "subtotal > 0 AND shipping_fee >= 0 AND discount >= 0 AND discount < subtotal "
            "AND total = subtotal + shipping_fee - discount", name="totals_consistent"),
        UniqueConstraint("user_id", "idempotency_key", name="uq_orders_user_idempotency"),
        Index("uq_orders_number", "number", unique=True),
        Index("ix_orders_user_id_created_at", "user_id", "created_at"),
        # The expiry worker scans only orders that are still waiting for money.
        Index("ix_orders_pending_expiry", "expires_at", postgresql_where=text("status = 'pending_payment'")),
        Index("ix_orders_status_created_at", "status", "created_at"),
        Index("ix_orders_awaiting_review", "created_at", postgresql_where=text("status = 'awaiting_review'")),
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), nullable=False)
    # SET NULL: the line keeps its snapshot even if a variant is ever physically removed.
    variant_id: Mapped[int | None] = mapped_column(ForeignKey("product_variants.id", ondelete="SET NULL"))
    product_name: Mapped[str] = mapped_column(String(200), nullable=False)
    variant_title: Mapped[str | None] = mapped_column(String(100))
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    unit_price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price > 0", name="unit_price_positive"),
        Index("ix_order_items_order_id", "order_id"),
        Index("ix_order_items_variant_id", "variant_id"),
    )


class Payment(TimestampMixin, Base):
    """One payment attempt for an order. Provider-agnostic: `method` today is 'card_to_card';
    an online gateway later adds rows with another method and its own reference."""

    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), nullable=False)
    method: Mapped[str] = mapped_column(String(30), server_default="card_to_card", nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(12), server_default="pending", nullable=False)
    # Snapshot of the cards shown to the customer: [{"bank":..., "holder":..., "card":...}]
    instructions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]", nullable=False)
    receipt_file_id: Mapped[str | None] = mapped_column(String(255))
    receipt_file_unique_id: Mapped[str | None] = mapped_column(String(64))
    receipt_kind: Mapped[str | None] = mapped_column(String(10))  # photo | document
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[int | None] = mapped_column(BigInteger)  # admin telegram id (Phase 8)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reject_reason: Mapped[str | None] = mapped_column(String(300))

    __table_args__ = (
        CheckConstraint(_in("status", PaymentStatus), name="status_valid"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("status <> 'pending' OR receipt_file_unique_id IS NULL", name="pending_has_no_receipt"),
        CheckConstraint(
            "status NOT IN ('submitted', 'approved') OR receipt_file_unique_id IS NOT NULL",
            name="submitted_has_receipt",
        ),
        # A receipt image cannot back two LIVE payments (anti-reuse); a rejected/cancelled one may be resent.
        Index(
            "uq_payments_receipt_unique",
            "receipt_file_unique_id",
            unique=True,
            postgresql_where=text("receipt_file_unique_id IS NOT NULL AND status IN ('submitted', 'approved')"),
        ),
        # At most one OPEN attempt per order, enforced by the database.
        Index(
            "uq_payments_one_open_per_order",
            "order_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'submitted')"),
        ),
        Index("ix_payments_status_submitted_at", "status", "submitted_at"),
    )


class OrderEvent(Base):
    """Append-only status history of an order (who, when, from -> to)."""

    __tablename__ = "order_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_telegram_id: Mapped[int | None] = mapped_column(BigInteger)  # NULL = system
    note: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (Index("ix_order_events_order_id", "order_id", "id"),)

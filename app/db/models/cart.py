from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin

# Hard ceiling enforced by the database. The *business* limits (lines per cart, units per
# line) are `CartPolicy` in the service and may be lowered/raised without a migration.
DB_MAX_QUANTITY = 1000


class Cart(TimestampMixin, Base):
    """One persistent cart per user. The cart never reserves stock; reservation happens when
    an order is created (see docs/CART.md for the order-creation protocol)."""

    __tablename__ = "carts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    # Bumped by every mutation. Checkout remembers the revision the customer confirmed and
    # refuses to create the order if the cart changed in between (compare-and-swap).
    revision: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)

    __table_args__ = (CheckConstraint("revision >= 0", name="revision_non_negative"),)


class CartItem(Base):
    __tablename__ = "cart_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    cart_id: Mapped[int] = mapped_column(
        ForeignKey("carts.id", ondelete="CASCADE"), nullable=False
    )
    # CASCADE: a variant that is physically removed simply disappears from carts. (Admins
    # archive/deactivate instead, so this only matters for maintenance scripts.)
    variant_id: Mapped[int] = mapped_column(
        ForeignKey("product_variants.id", ondelete="CASCADE"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    # The unit price the customer last SAW and accepted (whole tomans). The cart always shows
    # the live price; a difference is surfaced as "price changed" until acknowledged.
    unit_price_seen: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("cart_id", "variant_id", name="uq_cart_items_cart_variant"),
        CheckConstraint(f"quantity >= 1 AND quantity <= {DB_MAX_QUANTITY}", name="quantity_range"),
        CheckConstraint("unit_price_seen > 0", name="unit_price_seen_positive"),
        # variant -> "who has this in a cart" (stock/price notifications, admin diagnostics)
        Index("ix_cart_items_variant_id", "variant_id"),
    )

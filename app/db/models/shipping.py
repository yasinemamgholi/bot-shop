from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin

MAX_ADDRESSES_PER_USER = 5


class ShippingMethod(TimestampMixin, Base):
    """A way to deliver an order. Fully managed by the store owner (post, tipax, mahex, pickup...).

    Orders will COPY name and fee (snapshot), so editing or deleting a method never changes
    history."""

    __tablename__ = "shipping_methods"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    icon: Mapped[str] = mapped_column(String(8), server_default="📦", nullable=False)
    description: Mapped[str | None] = mapped_column(String(300))
    # Whole tomans. 0 = free.
    fee: Mapped[int] = mapped_column(BigInteger, server_default="0", nullable=False)
    # Orders with a subtotal at or above this ship free (NULL = never).
    free_above: Mapped[int | None] = mapped_column(BigInteger)
    # False for in-store pickup: the checkout then skips the address step.
    requires_address: Mapped[bool] = mapped_column(Boolean, server_default="true", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)

    __table_args__ = (
        CheckConstraint("fee >= 0", name="fee_non_negative"),
        CheckConstraint("free_above IS NULL OR free_above > 0", name="free_above_positive"),
        # Case-insensitive unique name, so two "تیپاکس" cannot coexist.
        Index("uq_shipping_methods_name_lower", func.lower(name), unique=True),
        Index("ix_shipping_methods_active_sort", "is_active", "sort_order"),
    )


class UserAddress(TimestampMixin, Base):
    """A saved delivery address. Orders copy the address text (snapshot), so deleting or editing
    an address never alters an existing order."""

    __tablename__ = "user_addresses"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    recipient_name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone: Mapped[str] = mapped_column(String(15), nullable=False)  # canonical 09xxxxxxxxx
    province: Mapped[str] = mapped_column(String(50), nullable=False)
    city: Mapped[str] = mapped_column(String(50), nullable=False)
    address: Mapped[str] = mapped_column(Text, nullable=False)
    postal_code: Mapped[str] = mapped_column(String(10), nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)

    __table_args__ = (
        CheckConstraint("phone ~ '^09[0-9]{9}$'", name="phone_format"),
        CheckConstraint("postal_code ~ '^[0-9]{10}$'", name="postal_code_format"),
        Index("ix_user_addresses_user_id", "user_id"),
        # At most one default address per user, enforced by the database.
        Index(
            "uq_user_addresses_one_default",
            "user_id",
            unique=True,
            postgresql_where=text("is_default"),
        ),
    )

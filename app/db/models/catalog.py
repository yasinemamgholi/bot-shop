from typing import Any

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
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from datetime import datetime

from app.db.base import Base, TimestampMixin

# Categories form a tree at most this deep (root = depth 1). Enforced by the admin service.
MAX_CATEGORY_DEPTH = 3


class Category(TimestampMixin, Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    # RESTRICT: a category with children cannot be deleted by accident (archive instead).
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT")
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    icon: Mapped[str] = mapped_column(String(8), server_default="📁", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true", nullable=False)

    __table_args__ = (
        CheckConstraint("parent_id <> id", name="not_own_parent"),
        Index("ix_categories_parent_id_sort_order", "parent_id", "sort_order"),
        # Same name (case-insensitive) cannot repeat under one parent. Roots use COALESCE
        # because NULL parents are never equal in a plain unique index.
        Index("uq_categories_parent_name_lower", func.coalesce(parent_id, 0), func.lower(name), unique=True),
    )


class Product(TimestampMixin, Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    # Whole tomans. Variants may override it.
    base_price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true", nullable=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    is_bestseller: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    # Archived products are hidden from customers but kept for order history.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("base_price > 0", name="base_price_positive"),
        Index("ix_products_category_id_is_active", "category_id", "is_active"),
    )


class ProductVariant(TimestampMixin, Base):
    """Every product has at least one variant (a default one when it has no options), so
    stock, cart and order lines always reference a variant."""

    __tablename__ = "product_variants"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    sku: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    # e.g. "قرمز / L". NULL for the default variant of a product without options.
    title: Mapped[str | None] = mapped_column(String(100))
    attributes: Mapped[dict[str, Any]] = mapped_column(
        JSONB, server_default="{}", nullable=False
    )
    price_override: Mapped[int | None] = mapped_column(BigInteger)
    stock: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    # Units held by unpaid orders. Available = stock - reserved.
    reserved: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    low_stock_threshold: Mapped[int] = mapped_column(Integer, server_default="3", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true", nullable=False)

    __table_args__ = (
        CheckConstraint("stock >= 0", name="stock_non_negative"),
        CheckConstraint("reserved >= 0", name="reserved_non_negative"),
        CheckConstraint("reserved <= stock", name="reserved_within_stock"),
        CheckConstraint(
            "price_override IS NULL OR price_override > 0", name="price_override_positive"
        ),
        CheckConstraint("low_stock_threshold >= 0", name="low_stock_threshold_non_negative"),
        Index("ix_product_variants_product_id", "product_id"),
    )


class ProductImage(Base):
    __tablename__ = "product_images"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    # Telegram file_id of the stored photo (the upload happens in the admin wizard).
    file_id: Mapped[str] = mapped_column(String(255), nullable=False)
    file_unique_id: Mapped[str] = mapped_column(String(64), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)

    __table_args__ = (
        Index("ix_product_images_product_id_sort_order", "product_id", "sort_order"),
        # The same Telegram photo cannot be attached twice to one product.
        Index("uq_product_images_product_unique", "product_id", "file_unique_id", unique=True),
    )

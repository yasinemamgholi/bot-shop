"""Read-only catalog queries for the customer-facing shop.

Visibility rule (single source of truth): a product is visible when it is active, not
archived, has at least one active variant, and its category AND all ancestor categories
are active. Hiding a parent category therefore hides everything below it.
"""
import math
from dataclasses import dataclass, field
from enum import StrEnum

from sqlalchemy import and_, distinct, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql import ColumnElement

from app.db.models import Category, Product, ProductImage, ProductVariant
from app.db.models.catalog import MAX_CATEGORY_DEPTH
from app.utils.formatters import NORMALIZE_FROM, NORMALIZE_TO, ZWNJ, normalize_text

PAGE_SIZE = 5
SEARCH_MIN_LEN = 2
SEARCH_MAX_LEN = 50
SEARCH_MAX_TOKENS = 5


class Scope(StrEnum):
    CATEGORY = "c"
    FEATURED = "f"
    BESTSELLER = "b"
    SEARCH = "s"


@dataclass(frozen=True, slots=True)
class CategoryView:
    id: int
    name: str
    icon: str
    parent_id: int | None


@dataclass(frozen=True, slots=True)
class ProductCard:
    id: int
    name: str
    min_price: int
    max_price: int
    available: int
    is_featured: bool
    is_bestseller: bool


@dataclass(frozen=True, slots=True)
class VariantView:
    id: int
    title: str | None
    price: int
    available: int
    low_stock_threshold: int


@dataclass(frozen=True, slots=True)
class ProductDetail:
    id: int
    name: str
    description: str | None
    is_featured: bool
    is_bestseller: bool
    category_path: list[CategoryView]
    variants: list[VariantView]
    images: list[str] = field(default_factory=list)  # Telegram file_ids, in display order


@dataclass(frozen=True, slots=True)
class Page:
    items: list[ProductCard]
    page: int
    pages: int
    total: int


def _norm(column: ColumnElement) -> ColumnElement:
    """SQL twin of `normalize_text`, so both sides of a comparison are canonical."""
    return func.translate(func.replace(func.lower(column), ZWNJ, ""), NORMALIZE_FROM, NORMALIZE_TO)


def clean_search_query(raw: str) -> str | None:
    q = normalize_text(raw)
    return q if SEARCH_MIN_LEN <= len(q) <= SEARCH_MAX_LEN else None


def category_chain() -> tuple[type[Category], type[Category], type[Category]]:
    """Aliases for a product's category and its two possible ancestors (max depth 3)."""
    return aliased(Category), aliased(Category), aliased(Category)


def join_category_chain(stmt, c1, c2, c3):
    return (
        stmt.join(c1, c1.id == Product.category_id)
        .outerjoin(c2, c2.id == c1.parent_id)
        .outerjoin(c3, c3.id == c2.parent_id)
    )


def visibility_condition(c1, c2, c3) -> ColumnElement[bool]:
    """THE rule for "a customer may see / buy this variant". Used by browsing and by the cart
    so the two can never disagree. Needs Product, ProductVariant and the category chain joined."""
    return and_(
        Product.is_active.is_(True),
        Product.archived_at.is_(None),
        ProductVariant.is_active.is_(True),
        c1.is_active.is_(True),
        or_(c2.id.is_(None), c2.is_active.is_(True)),
        or_(c3.id.is_(None), c3.is_active.is_(True)),
    )


class CatalogService:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    # ---------- categories ----------

    async def child_categories(self, parent_id: int | None) -> list[CategoryView]:
        stmt = select(Category).where(Category.is_active.is_(True)).order_by(
            Category.sort_order, Category.id
        )
        stmt = stmt.where(
            Category.parent_id.is_(None) if parent_id is None else Category.parent_id == parent_id
        )
        return [self._cat(c) for c in (await self._s.scalars(stmt)).all()]

    async def category_path(self, category_id: int) -> list[CategoryView] | None:
        """Root -> ... -> category. None if it does not exist or any ancestor is inactive."""
        path: list[CategoryView] = []
        current: int | None = category_id
        for _ in range(MAX_CATEGORY_DEPTH + 1):
            if current is None:
                return list(reversed(path))
            cat = await self._s.get(Category, current)
            if cat is None or not cat.is_active:
                return None
            path.append(self._cat(cat))
            current = cat.parent_id
        return None  # deeper than allowed: treat as corrupt/invisible

    # ---------- product lists ----------

    async def list_products(self, scope: Scope, scope_id: int = 0, page: int = 1) -> Page:
        extra: list[ColumnElement[bool]] = []
        if scope is Scope.CATEGORY:
            extra.append(Product.category_id == scope_id)
        elif scope is Scope.FEATURED:
            extra.append(Product.is_featured.is_(True))
        elif scope is Scope.BESTSELLER:
            extra.append(Product.is_bestseller.is_(True))
        else:
            raise ValueError("use search() for Scope.SEARCH")
        return await self._page(extra, page)

    async def search(self, query: str, page: int = 1) -> Page:
        q = clean_search_query(query)
        if q is None:
            return Page([], 1, 1, 0)
        conditions: list[ColumnElement[bool]] = []
        for token in q.split(" ")[:SEARCH_MAX_TOKENS]:
            sku_match = (
                select(ProductVariant.id)
                .select_from(ProductVariant)
                .where(
                    ProductVariant.product_id == Product.id,
                    ProductVariant.is_active.is_(True),
                    func.lower(ProductVariant.sku).contains(token, autoescape=True),
                )
                .correlate(Product)
                .exists()
            )
            conditions.append(
                or_(
                    _norm(Product.name).contains(token, autoescape=True),
                    _norm(func.coalesce(Product.description, "")).contains(token, autoescape=True),
                    sku_match,
                )
            )
        return await self._page(conditions, page)

    async def _page(self, extra: list[ColumnElement[bool]], page: int) -> Page:
        c1, c2, c3 = category_chain()
        joins = lambda s: join_category_chain(s, c1, c2, c3).join(  # noqa: E731
            ProductVariant, ProductVariant.product_id == Product.id
        )
        visible = and_(visibility_condition(c1, c2, c3), *extra)

        total = await self._s.scalar(joins(select(func.count(distinct(Product.id)))).where(visible)) or 0
        pages = max(1, math.ceil(total / PAGE_SIZE))
        page = min(max(page, 1), pages)

        price = func.coalesce(ProductVariant.price_override, Product.base_price)
        available = func.greatest(ProductVariant.stock - ProductVariant.reserved, 0)
        stmt = (
            joins(
                select(
                    Product.id,
                    Product.name,
                    Product.is_featured,
                    Product.is_bestseller,
                    func.min(price),
                    func.max(price),
                    func.sum(available),
                )
            )
            .where(visible)
            .group_by(Product.id)
            .order_by(Product.is_featured.desc(), Product.id.desc())
            .limit(PAGE_SIZE)
            .offset((page - 1) * PAGE_SIZE)
        )
        rows = (await self._s.execute(stmt)).all()
        items = [
            ProductCard(r[0], r[1], int(r[4]), int(r[5]), int(r[6] or 0), r[2], r[3]) for r in rows
        ]
        return Page(items, page, pages, total)

    # ---------- product detail ----------

    async def product_detail(self, product_id: int) -> ProductDetail | None:
        product = await self._s.get(Product, product_id)
        if product is None:
            return None
        c1, c2, c3 = category_chain()
        # Same rule as browsing and the cart: ONE function decides what a customer may see.
        variants = (
            await self._s.scalars(
                join_category_chain(
                    select(ProductVariant).join(Product, Product.id == ProductVariant.product_id), c1, c2, c3
                )
                .where(ProductVariant.product_id == product_id, visibility_condition(c1, c2, c3))
                .order_by(ProductVariant.id)
            )
        ).all()
        if not variants:
            return None
        path = await self.category_path(product.category_id)
        if path is None:
            return None
        images = (
            await self._s.scalars(
                select(ProductImage.file_id)
                .where(ProductImage.product_id == product_id)
                .order_by(ProductImage.sort_order, ProductImage.id)
            )
        ).all()
        return ProductDetail(
            id=product.id,
            name=product.name,
            description=product.description,
            is_featured=product.is_featured,
            is_bestseller=product.is_bestseller,
            category_path=path,
            variants=[
                VariantView(
                    id=v.id,
                    title=v.title,
                    price=v.price_override or product.base_price,
                    available=max(v.stock - v.reserved, 0),
                    low_stock_threshold=v.low_stock_threshold,
                )
                for v in variants
            ],
            images=list(images),
        )

    @staticmethod
    def _cat(c: Category) -> CategoryView:
        return CategoryView(id=c.id, name=c.name, icon=c.icon, parent_id=c.parent_id)

"""Admin catalog management: categories, products, variants, images, prices, inventory.

Every public method
  1. checks the actor's permission against the database (never trusts the UI),
  2. validates input again (handlers validate early for UX; this is the real gate),
  3. writes the change and its audit row in the caller's single transaction.

Money is integer toman. Stock changes are atomic UPDATEs guarded by CHECK constraints.
"""
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, InvalidInput, NotFound, PermissionDenied
from app.core.permissions import Permission
from app.db.models import Category, Product, ProductImage, ProductVariant
from app.db.models.catalog import MAX_CATEGORY_DEPTH
from app.services import audit
from app.services.admin import validation as val
from app.services.rbac import RbacService

logger = logging.getLogger(__name__)

PAGE_SIZE = 6


@dataclass(frozen=True, slots=True)
class AdminProductRow:
    id: int
    name: str
    category_name: str
    base_price: int
    stock_total: int
    is_active: bool
    archived: bool


@dataclass(frozen=True, slots=True)
class AdminPage:
    items: list[AdminProductRow]
    page: int
    pages: int
    total: int


class AdminCatalogService:
    def __init__(self, session: AsyncSession, rbac: RbacService) -> None:
        self._s = session
        self._rbac = rbac

    async def _need(self, actor_id: int, permission: Permission) -> None:
        await self._rbac.require(actor_id, permission)

    # =================================================================== categories

    async def create_category(
        self, actor_id: int, name: str, icon: str = "📁", parent_id: int | None = None
    ) -> Category:
        await self._need(actor_id, Permission.CATEGORY_MANAGE)
        name = val.validate_category_name(name)
        icon = val.validate_icon(icon)
        depth = 1
        if parent_id is not None:
            await self._category(parent_id, lock=True)
            depth = await self._depth(parent_id) + 1
            has_products = await self._s.scalar(
                select(func.count()).select_from(Product).where(Product.category_id == parent_id)
            )
            if has_products:
                raise Conflict("parent has products", fa="⚠️ این دسته محصول دارد؛ زیردسته نمی‌پذیرد. ابتدا محصولات را منتقل کن.")
            if depth > MAX_CATEGORY_DEPTH:
                raise InvalidInput(fa=f"⚠️ عمق دسته‌بندی حداکثر {val.fa_num(MAX_CATEGORY_DEPTH)} سطح است.")
        await self._assert_category_name_free(parent_id, name)
        next_order = (
            await self._s.scalar(
                select(func.coalesce(func.max(Category.sort_order), 0) + 1).where(
                    Category.parent_id.is_(None) if parent_id is None else Category.parent_id == parent_id
                )
            )
            or 1
        )
        cat = Category(name=name, icon=icon, parent_id=parent_id, sort_order=next_order)
        self._s.add(cat)
        try:
            await self._s.flush()
        except IntegrityError as exc:
            raise Conflict("duplicate category", fa="⚠️ در همین سطح دسته‌ای با این نام وجود دارد.") from exc
        await audit.record(
            self._s, actor_id=actor_id, action="category.create", target_type="category",
            target_id=cat.id, new={"name": name, "parent_id": parent_id},
        )
        return cat

    async def rename_category(self, actor_id: int, category_id: int, name: str) -> Category:
        await self._need(actor_id, Permission.CATEGORY_MANAGE)
        name = val.validate_category_name(name)
        cat = await self._category(category_id)
        if cat.name == name:
            return cat
        await self._assert_category_name_free(cat.parent_id, name, exclude_id=cat.id)
        old = cat.name
        cat.name = name
        try:
            await self._s.flush()
        except IntegrityError as exc:
            raise Conflict("duplicate category", fa="⚠️ در همین سطح دسته‌ای با این نام وجود دارد.") from exc
        await audit.record(
            self._s, actor_id=actor_id, action="category.rename", target_type="category",
            target_id=cat.id, old={"name": old}, new={"name": name},
        )
        return cat

    async def set_category_active(self, actor_id: int, category_id: int, active: bool) -> Category:
        await self._need(actor_id, Permission.CATEGORY_MANAGE)
        cat = await self._category(category_id)
        if cat.is_active != active:
            cat.is_active = active
            await self._s.flush()
            await audit.record(
                self._s, actor_id=actor_id,
                action="category.activate" if active else "category.deactivate",
                target_type="category", target_id=cat.id,
                old={"is_active": not active}, new={"is_active": active},
            )
        return cat

    async def delete_category(self, actor_id: int, category_id: int) -> None:
        """Only empty categories can be deleted; otherwise deactivate (hide) them."""
        await self._need(actor_id, Permission.CATEGORY_MANAGE)
        cat = await self._category(category_id, lock=True)
        children = await self._s.scalar(
            select(func.count()).select_from(Category).where(Category.parent_id == category_id)
        )
        products = await self._s.scalar(
            select(func.count()).select_from(Product).where(Product.category_id == category_id)
        )
        if children or products:
            raise Conflict(
                "category not empty",
                fa="⚠️ این دسته زیردسته یا محصول دارد و حذف نمی‌شود.\nبه‌جای حذف می‌توانی آن را <b>غیرفعال</b> کنی.",
            )
        name = cat.name
        await self._s.delete(cat)
        try:
            await self._s.flush()
        except IntegrityError as exc:
            raise Conflict("category not empty", fa="⚠️ این دسته همین الان محصول یا زیردسته گرفت و حذف نشد.") from exc
        await audit.record(
            self._s, actor_id=actor_id, action="category.delete", target_type="category",
            target_id=category_id, old={"name": name},
        )

    async def list_categories(self, parent_id: int | None, *, include_inactive: bool = True) -> list[Category]:
        stmt = select(Category).where(
            Category.parent_id.is_(None) if parent_id is None else Category.parent_id == parent_id
        ).order_by(Category.sort_order, Category.id)
        if not include_inactive:
            stmt = stmt.where(Category.is_active.is_(True))
        return list((await self._s.scalars(stmt)).all())

    async def category_depth_ok_for_children(self, category_id: int) -> bool:
        return await self._depth(category_id) < MAX_CATEGORY_DEPTH

    async def get_category(self, category_id: int) -> Category:
        return await self._category(category_id)

    async def category_path_names(self, category_id: int) -> list[str]:
        names: list[str] = []
        current: int | None = category_id
        for _ in range(MAX_CATEGORY_DEPTH + 1):
            if current is None:
                break
            cat = await self._s.get(Category, current)
            if cat is None:
                break
            names.append(cat.name)
            current = cat.parent_id
        return list(reversed(names))

    # =================================================================== products

    async def create_product(
        self,
        actor_id: int,
        *,
        category_id: int,
        name: str,
        description: str | None,
        base_price: int,
        sku: str | None,
        stock: int,
        image_file_ids: Sequence[tuple[str, str]] = (),
        variants: Sequence[dict] = (),
        is_featured: bool = False,
        is_bestseller: bool = False,
        low_stock_threshold: int = 3,
    ) -> Product:
        """Create a product with its variants and images in ONE transaction.

        Without `variants` a single default variant is made from `sku`/`stock`. With
        `variants` (dicts: title, sku, stock, price_override?) each becomes a variant.
        """
        await self._need(actor_id, Permission.PRODUCT_CREATE)
        name = val.validate_name(name)
        description = val.validate_description(description)
        base_price = val.validate_price(base_price)
        low_stock_threshold = val.validate_threshold(low_stock_threshold)
        cat = await self._category(category_id, lock=True)
        if not cat.is_active:
            raise InvalidInput(fa="⚠️ این دسته غیرفعال است.")
        await self._assert_leaf(category_id)
        if len(image_file_ids) > val.MAX_IMAGES:
            raise InvalidInput(fa=f"⚠️ حداکثر {val.fa_num(val.MAX_IMAGES)} عکس برای هر محصول.")

        specs = self._variant_specs(variants, sku, stock, base_price)
        skus = [s["sku"] for s in specs]
        if len(set(skus)) != len(skus):
            raise Conflict("duplicate sku in request", fa="⚠️ کد کالای تکراری بین مدل‌ها.")
        await self._assert_skus_free(skus)

        try:
            # SAVEPOINT: a lost SKU race rolls back only this block, so the caller's session
            # stays usable (the wizard keeps the draft and lets the admin fix the SKU).
            async with self._s.begin_nested():
                product = Product(
                    category_id=category_id, name=name, description=description, base_price=base_price,
                    is_featured=is_featured, is_bestseller=is_bestseller,
                )
                self._s.add(product)
                await self._s.flush()
                for spec in specs:
                    self._s.add(ProductVariant(
                        product_id=product.id, sku=spec["sku"], title=spec["title"], stock=spec["stock"],
                        price_override=spec["price_override"], low_stock_threshold=low_stock_threshold,
                    ))
                for i, (file_id, unique_id) in enumerate(image_file_ids):
                    self._s.add(ProductImage(product_id=product.id, file_id=file_id, file_unique_id=unique_id, sort_order=i))
                await self._s.flush()
        except IntegrityError as exc:  # lost a race on SKU uniqueness
            raise Conflict("sku taken", fa="⚠️ این کد کالا همین الان توسط محصول دیگری گرفته شد.") from exc
        await audit.record(
            self._s, actor_id=actor_id, action="product.create", target_type="product",
            target_id=product.id,
            new={"name": name, "price": base_price, "category_id": category_id, "variants": len(specs), "images": len(image_file_ids)},
        )
        return product

    async def change_price(self, actor_id: int, product_id: int, new_price: int) -> Product:
        """Change a product's base price.

        Variants that carry their own `price_override` keep it (use `change_variant_price`).
        Orders keep their own price snapshot, so history never changes.
        """
        await self._need(actor_id, Permission.PRODUCT_EDIT)
        new_price = val.validate_price(new_price)
        product = await self._editable(product_id)
        old = product.base_price
        if old == new_price:
            return product
        product.base_price = new_price
        await self._s.flush()
        await audit.record(
            self._s, actor_id=actor_id, action="product.price", target_type="product",
            target_id=product.id, old={"price": old}, new={"price": new_price},
        )
        return product

    async def change_variant_price(
        self, actor_id: int, variant_id: int, new_price: int | None
    ) -> ProductVariant:
        """Set a variant-specific price, or None to follow the product's base price."""
        await self._need(actor_id, Permission.PRODUCT_EDIT)
        if new_price is not None:
            new_price = val.validate_price(new_price)
        variant = await self._locked_variant(variant_id)
        if variant.price_override == new_price:
            return variant
        old = variant.price_override
        variant.price_override = new_price
        await self._s.flush()
        await audit.record(
            self._s, actor_id=actor_id, action="variant.price", target_type="variant",
            target_id=variant.id, old={"price_override": old}, new={"price_override": new_price},
            meta={"product_id": variant.product_id},
        )
        return variant

    async def edit_product_text(
        self, actor_id: int, product_id: int, *, name: str | None = None,
        description: str | None = None, clear_description: bool = False,
    ) -> Product:
        await self._need(actor_id, Permission.PRODUCT_EDIT)
        product = await self._editable(product_id)
        old: dict = {}
        new: dict = {}
        if name is not None:
            name = val.validate_name(name)
            if name != product.name:
                old["name"], new["name"] = product.name, name
                product.name = name
        if clear_description:
            if product.description is not None:
                old["description"], new["description"] = "…", None
                product.description = None
        elif description is not None:
            description = val.validate_description(description)
            if description is None:
                raise InvalidInput(fa="⚠️ توضیحات خالی است. برای حذف توضیحات از دکمه «🧹 حذف توضیحات» استفاده کن.")
            if description != product.description:
                old["description"], new["description"] = "…", "…"
                product.description = description
        if new:
            await self._s.flush()
            await audit.record(
                self._s, actor_id=actor_id, action="product.edit", target_type="product",
                target_id=product.id, old=old, new=new,
            )
        return product

    async def move_product(self, actor_id: int, product_id: int, category_id: int) -> Product:
        await self._need(actor_id, Permission.PRODUCT_EDIT)
        product = await self._editable(product_id)
        cat = await self._category(category_id, lock=True)
        if not cat.is_active:
            raise InvalidInput(fa="⚠️ دسته مقصد غیرفعال است.")
        await self._assert_leaf(category_id)
        if product.category_id != category_id:
            old = product.category_id
            product.category_id = category_id
            await self._s.flush()
            await audit.record(
                self._s, actor_id=actor_id, action="product.move", target_type="product",
                target_id=product.id, old={"category_id": old}, new={"category_id": category_id},
            )
        return product

    async def set_flags(
        self, actor_id: int, product_id: int, *, is_featured: bool | None = None,
        is_bestseller: bool | None = None, is_active: bool | None = None,
    ) -> Product:
        await self._need(actor_id, Permission.PRODUCT_EDIT)
        product = await self._product(product_id, lock=True)
        if product.archived_at is not None and is_active:
            raise Conflict("archived", fa="⚠️ محصول بایگانی‌شده است؛ ابتدا آن را بازگردانی کن.")
        old: dict = {}
        new: dict = {}
        for field, value in (("is_featured", is_featured), ("is_bestseller", is_bestseller), ("is_active", is_active)):
            if value is not None and getattr(product, field) != value:
                old[field], new[field] = getattr(product, field), value
                setattr(product, field, value)
        if new:
            await self._s.flush()
            await audit.record(
                self._s, actor_id=actor_id, action="product.flags", target_type="product",
                target_id=product.id, old=old, new=new,
            )
        return product

    async def archive_product(self, actor_id: int, product_id: int) -> Product:
        """Soft delete: hidden from customers, kept for order history. Reversible."""
        await self._need(actor_id, Permission.PRODUCT_DELETE)
        product = await self._product(product_id, lock=True)
        if product.archived_at is None:
            product.archived_at = datetime.now(timezone.utc)
            product.is_active = False
            await self._s.flush()
            await audit.record(
                self._s, actor_id=actor_id, action="product.archive", target_type="product",
                target_id=product.id, old={"archived": False}, new={"archived": True},
            )
        return product

    async def restore_product(self, actor_id: int, product_id: int) -> Product:
        await self._need(actor_id, Permission.PRODUCT_DELETE)
        product = await self._product(product_id, lock=True)
        if product.archived_at is not None:
            product.archived_at = None
            # Comes back hidden on purpose; the admin re-enables it deliberately.
            await self._s.flush()
            await audit.record(
                self._s, actor_id=actor_id, action="product.restore", target_type="product",
                target_id=product.id, old={"archived": True}, new={"archived": False},
            )
        return product

    # =================================================================== variants

    async def add_variant(
        self, actor_id: int, product_id: int, *, title: str, sku: str, stock: int,
        price_override: int | None = None,
    ) -> ProductVariant:
        await self._need(actor_id, Permission.PRODUCT_EDIT)
        product = await self._editable(product_id)
        title = val.validate_variant_title(title)
        sku = val.validate_sku(sku)
        stock = val.validate_stock(stock)
        if price_override is not None:
            price_override = val.validate_price(price_override)
        count = await self._s.scalar(
            select(func.count()).select_from(ProductVariant).where(ProductVariant.product_id == product_id)
        )
        if count >= val.MAX_VARIANTS:
            raise InvalidInput(fa=f"⚠️ حداکثر {val.fa_num(val.MAX_VARIANTS)} مدل برای هر محصول.")
        await self._assert_skus_free([sku])
        # A product that had one untitled default variant now has options: give it a title.
        await self._s.execute(
            update(ProductVariant)
            .where(ProductVariant.product_id == product.id, ProductVariant.title.is_(None))
            .values(title="مدل پیش‌فرض")
        )
        variant = ProductVariant(product_id=product.id, sku=sku, title=title, stock=stock, price_override=price_override)
        try:
            async with self._s.begin_nested():
                self._s.add(variant)
                await self._s.flush()
        except IntegrityError as exc:
            raise Conflict("sku taken", fa="⚠️ این کد کالا قبلاً استفاده شده است.") from exc
        await audit.record(
            self._s, actor_id=actor_id, action="variant.add", target_type="variant",
            target_id=variant.id, new={"product_id": product.id, "sku": sku, "stock": stock},
        )
        return variant

    async def set_variant_active(self, actor_id: int, variant_id: int, active: bool) -> ProductVariant:
        await self._need(actor_id, Permission.PRODUCT_EDIT)
        variant = await self._locked_variant(variant_id)
        if variant.is_active == active:
            return variant
        if not active:
            remaining = await self._s.scalar(
                select(func.count()).select_from(ProductVariant).where(
                    ProductVariant.product_id == variant.product_id,
                    ProductVariant.is_active.is_(True),
                    ProductVariant.id != variant.id,
                )
            )
            if not remaining:
                raise Conflict("last variant", fa="⚠️ هر محصول باید حداقل یک مدل فعال داشته باشد. برای مخفی کردن، خود محصول را غیرفعال کن.")
        variant.is_active = active
        await self._s.flush()
        await audit.record(
            self._s, actor_id=actor_id, action="variant.activate" if active else "variant.deactivate",
            target_type="variant", target_id=variant.id, meta={"product_id": variant.product_id},
        )
        return variant

    # =================================================================== inventory

    async def adjust_stock(
        self, actor_id: int, variant_id: int, *, delta: int | None = None, set_to: int | None = None,
        reason: str = "manual",
    ) -> ProductVariant:
        """Atomically add/remove stock (`delta`) or set it absolutely (`set_to`).

        Single UPDATE guarded by CHECK (stock >= 0) and CHECK (reserved <= stock), so two
        admins adjusting at once, or a concurrent reservation, can never make stock negative
        or drop it below what unpaid orders hold.
        """
        await self._need(actor_id, Permission.INVENTORY_MANAGE)
        if (delta is None) == (set_to is None):
            raise ValueError("pass exactly one of delta / set_to")
        if set_to is not None:
            val.validate_stock(set_to)
        else:
            if delta == 0 or abs(delta) > val.MAX_STOCK:
                raise InvalidInput(fa="⚠️ مقدار تغییر معتبر نیست.")
        variant = await self._locked_variant(variant_id)  # exact before/delta for the audit row
        before = variant.stock
        new_expr = ProductVariant.stock + delta if set_to is None else set_to
        stmt = (
            update(ProductVariant)
            .where(ProductVariant.id == variant_id)
            .values(stock=new_expr)
            .returning(ProductVariant.stock, ProductVariant.reserved)
            .execution_options(synchronize_session=False)
        )
        try:
            row = (await self._s.execute(stmt)).one()
        except IntegrityError as exc:
            # Either stock would go negative or it would fall below reserved units.
            raise InvalidInput(
                fa="⚠️ موجودی نمی‌تواند منفی شود یا کمتر از تعداد رزروشده در سفارش‌های پرداخت‌نشده باشد."
            ) from exc
        await self._s.refresh(variant)
        await audit.record(
            self._s, actor_id=actor_id, action="inventory.adjust", target_type="variant",
            target_id=variant_id, old={"stock": before}, new={"stock": row[0]},
            meta={"product_id": variant.product_id, "reason": reason, "delta": row[0] - before},
        )
        return variant

    async def set_low_stock_threshold(self, actor_id: int, variant_id: int, threshold: int) -> ProductVariant:
        await self._need(actor_id, Permission.INVENTORY_MANAGE)
        threshold = val.validate_threshold(threshold)
        variant = await self._locked_variant(variant_id)
        old = variant.low_stock_threshold
        if old != threshold:
            variant.low_stock_threshold = threshold
            await self._s.flush()
            await audit.record(
                self._s, actor_id=actor_id, action="inventory.threshold", target_type="variant",
                target_id=variant_id, old={"threshold": old}, new={"threshold": threshold},
            )
        return variant

    # =================================================================== images

    async def add_image(self, actor_id: int, product_id: int, file_id: str, file_unique_id: str) -> ProductImage:
        await self._need(actor_id, Permission.PRODUCT_EDIT)
        await self._editable(product_id)
        count = await self._s.scalar(
            select(func.count()).select_from(ProductImage).where(ProductImage.product_id == product_id)
        )
        if count >= val.MAX_IMAGES:
            raise InvalidInput(fa=f"⚠️ حداکثر {val.fa_num(val.MAX_IMAGES)} عکس برای هر محصول.")
        duplicate = await self._s.scalar(
            select(ProductImage.id).where(
                ProductImage.product_id == product_id, ProductImage.file_unique_id == file_unique_id
            )
        )
        if duplicate:
            raise Conflict("duplicate image", fa="⚠️ این عکس قبلاً برای همین محصول ثبت شده است.")
        nxt = await self._s.scalar(
            select(func.coalesce(func.max(ProductImage.sort_order), -1) + 1).where(ProductImage.product_id == product_id)
        )
        img = ProductImage(product_id=product_id, file_id=file_id, file_unique_id=file_unique_id, sort_order=nxt)
        self._s.add(img)
        await self._s.flush()
        await audit.record(
            self._s, actor_id=actor_id, action="product.image.add", target_type="product", target_id=product_id,
            new={"image_id": img.id, "file_unique_id": file_unique_id},
        )
        return img

    async def remove_image(self, actor_id: int, product_id: int, image_id: int) -> None:
        await self._need(actor_id, Permission.PRODUCT_EDIT)
        await self._editable(product_id)
        result = await self._s.execute(
            delete(ProductImage).where(ProductImage.id == image_id, ProductImage.product_id == product_id)
        )
        if not result.rowcount:
            raise NotFound("image not found", fa="⚠️ عکس پیدا نشد.")
        await audit.record(
            self._s, actor_id=actor_id, action="product.image.remove", target_type="product", target_id=product_id,
            old={"image_id": image_id},
        )

    async def list_images(self, product_id: int) -> list[ProductImage]:
        return list((await self._s.scalars(
            select(ProductImage).where(ProductImage.product_id == product_id).order_by(ProductImage.sort_order, ProductImage.id)
        )).all())

    # =================================================================== reads for the admin UI

    async def list_products(
        self, category_id: int | None = None, *, query: str | None = None, archived: bool = False, page: int = 1,
    ) -> AdminPage:
        from app.utils.formatters import normalize_text
        from app.services.catalog import _norm  # same normalization as customer search

        filters = [Product.archived_at.is_not(None) if archived else Product.archived_at.is_(None)]
        if category_id is not None:
            filters.append(Product.category_id == category_id)
        if query:
            q = normalize_text(query)
            for token in q.split(" ")[:5]:
                filters.append(
                    _norm(Product.name).contains(token, autoescape=True)
                    | select(ProductVariant.id).where(
                        ProductVariant.product_id == Product.id,
                        func.lower(ProductVariant.sku).contains(token, autoescape=True),
                    ).correlate(Product).exists()
                )
        total = await self._s.scalar(select(func.count()).select_from(Product).where(*filters)) or 0
        pages = max(1, -(-total // PAGE_SIZE))
        page = min(max(page, 1), pages)
        stock = (
            select(ProductVariant.product_id, func.sum(ProductVariant.stock).label("stock"))
            .group_by(ProductVariant.product_id).subquery()
        )
        rows = (await self._s.execute(
            select(Product, Category.name, func.coalesce(stock.c.stock, 0))
            .join(Category, Category.id == Product.category_id)
            .outerjoin(stock, stock.c.product_id == Product.id)
            .where(*filters)
            .order_by(Product.id.desc())
            .limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE)
        )).all()
        items = [
            AdminProductRow(p.id, p.name, cname, p.base_price, int(st), p.is_active, p.archived_at is not None)
            for p, cname, st in rows
        ]
        return AdminPage(items, page, pages, total)

    async def get_product(self, product_id: int) -> tuple[Product, list[ProductVariant], int]:
        product = await self._product(product_id)
        variants = list((await self._s.scalars(
            select(ProductVariant).where(ProductVariant.product_id == product_id).order_by(ProductVariant.id)
        )).all())
        images = await self._s.scalar(
            select(func.count()).select_from(ProductImage).where(ProductImage.product_id == product_id)
        )
        return product, variants, images or 0

    async def get_variant(self, variant_id: int) -> ProductVariant:
        return await self._variant(variant_id)

    async def low_stock(self, limit: int = 20) -> list[tuple[Product, ProductVariant]]:
        rows = await self._s.execute(
            select(Product, ProductVariant)
            .join(ProductVariant, ProductVariant.product_id == Product.id)
            .where(
                Product.archived_at.is_(None), Product.is_active.is_(True), ProductVariant.is_active.is_(True),
                ProductVariant.stock - ProductVariant.reserved <= ProductVariant.low_stock_threshold,
            )
            .order_by(ProductVariant.stock - ProductVariant.reserved, Product.id)
            .limit(limit)
        )
        return [(p, v) for p, v in rows.all()]

    # =================================================================== internals

    def _variant_specs(self, variants: Sequence[dict], sku: str | None, stock: int, base_price: int) -> list[dict]:
        if not variants:
            if sku is None:
                raise InvalidInput(fa="⚠️ کد کالا (SKU) لازم است.")
            return [{"sku": val.validate_sku(sku), "title": None, "stock": val.validate_stock(stock), "price_override": None}]
        if len(variants) > val.MAX_VARIANTS:
            raise InvalidInput(fa=f"⚠️ حداکثر {val.fa_num(val.MAX_VARIANTS)} مدل برای هر محصول.")
        out = []
        for v in variants:
            po = v.get("price_override")
            out.append({
                "sku": val.validate_sku(v["sku"]),
                "title": val.validate_variant_title(v["title"]),
                "stock": val.validate_stock(v["stock"]),
                "price_override": val.validate_price(po) if po is not None else None,
            })
        return out

    async def check_sku_free(self, sku: str) -> str:
        """Validate and normalise a SKU and make sure nobody uses it (early wizard feedback)."""
        sku = val.validate_sku(sku)
        await self._assert_skus_free([sku])
        return sku

    async def _assert_leaf(self, category_id: int) -> None:
        """Products live only in leaf categories (customers browse parents as sub-menus)."""
        children = await self._s.scalar(
            select(func.count()).select_from(Category).where(Category.parent_id == category_id)
        )
        if children:
            raise InvalidInput(fa="⚠️ محصول فقط در دسته‌ی نهایی (بدون زیردسته) قرار می‌گیرد.")

    async def _assert_skus_free(self, skus: Sequence[str]) -> None:
        taken = (await self._s.scalars(select(ProductVariant.sku).where(ProductVariant.sku.in_(list(skus))))).all()
        if taken:
            raise Conflict("sku taken", fa=f"⚠️ کد کالای <code>{taken[0]}</code> قبلاً استفاده شده است.")

    async def _assert_category_name_free(self, parent_id: int | None, name: str, exclude_id: int | None = None) -> None:
        stmt = select(Category.id).where(
            func.lower(Category.name) == name.lower(),
            Category.parent_id.is_(None) if parent_id is None else Category.parent_id == parent_id,
        )
        if exclude_id is not None:
            stmt = stmt.where(Category.id != exclude_id)
        if await self._s.scalar(stmt):
            raise Conflict("duplicate category", fa="⚠️ در همین سطح دسته‌ای با این نام وجود دارد.")

    async def _depth(self, category_id: int) -> int:
        depth, current = 0, category_id
        for _ in range(MAX_CATEGORY_DEPTH + 2):
            cat = await self._s.get(Category, current)
            if cat is None:
                raise NotFound("category not found", fa="⚠️ دسته پیدا نشد.")
            depth += 1
            if cat.parent_id is None:
                return depth
            current = cat.parent_id
        raise InvalidInput(fa="⚠️ ساختار دسته‌ها نامعتبر است.")

    async def _category(self, category_id: int, *, lock: bool = False) -> Category:
        if lock:
            cat = await self._s.scalar(
                select(Category).where(Category.id == category_id)
                .with_for_update().execution_options(populate_existing=True)
            )
        else:
            cat = await self._s.get(Category, category_id)
        if cat is None:
            raise NotFound("category not found", fa="⚠️ دسته پیدا نشد.")
        return cat

    async def _locked_variant(self, variant_id: int) -> ProductVariant:
        """Lock in the global order (product, then variant) and refuse archived products.
        Checkout locks products FOR SHARE then variants; taking them the other way round
        here would risk a deadlock."""
        probe = await self._variant(variant_id)
        await self._editable(probe.product_id)
        return await self._variant(variant_id, lock=True)

    async def _editable(self, product_id: int) -> Product:
        """Locked product that must not be archived (archived products are read-only)."""
        product = await self._product(product_id, lock=True)
        if product.archived_at is not None:
            raise Conflict("archived", fa="⚠️ محصول بایگانی‌شده است؛ ابتدا آن را بازگردانی کن.")
        return product

    async def _product(self, product_id: int, *, lock: bool = False) -> Product:
        stmt = select(Product).where(Product.id == product_id)
        if lock:
            stmt = stmt.with_for_update()
        product = await self._s.scalar(stmt.execution_options(populate_existing=True))
        if product is None:
            raise NotFound("product not found", fa="⚠️ محصول پیدا نشد.")
        return product

    async def _variant(self, variant_id: int, *, lock: bool = False) -> ProductVariant:
        stmt = select(ProductVariant).where(ProductVariant.id == variant_id)
        if lock:
            stmt = stmt.with_for_update()
        variant = await self._s.scalar(stmt.execution_options(populate_existing=True))
        if variant is None:
            raise NotFound("variant not found", fa="⚠️ مدل پیدا نشد.")
        return variant

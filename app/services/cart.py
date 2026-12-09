"""Persistent shopping cart (PostgreSQL). See docs/CART.md for the design and the lock protocol.

Rules every method follows
  * scoped by the caller's own `user_id`; no cart/user ids ever come from callbacks
  * lock order: cart row, then variant rows by ascending id
  * mutations return the new `CartView` so the UI renders exactly what was committed
  * the cart never reserves stock and never stores totals
"""
import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, InvalidInput, LimitReached, NotFound
from app.db.models import Cart, CartItem, Product, ProductVariant
from app.db.models.cart import DB_MAX_QUANTITY
from app.services.catalog import category_chain, join_category_chain, visibility_condition
from app.utils.formatters import fa_num

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class CartPolicy:
    """Business limits. Changing them never needs a migration (the DB ceiling is DB_MAX_QUANTITY)."""

    max_lines: int = 20
    max_quantity: int = 10

    def __post_init__(self) -> None:
        if not 1 <= self.max_lines <= 20:
            raise ValueError("max_lines must be 1..20 (4 buttons per line, Telegram allows 100)")
        if not 1 <= self.max_quantity <= DB_MAX_QUANTITY:
            raise ValueError(f"max_quantity must be 1..{DB_MAX_QUANTITY}")


class LineStatus(StrEnum):
    OK = "ok"
    UNAVAILABLE = "unavailable"  # hidden, archived, deactivated or its category is hidden
    OUT_OF_STOCK = "out_of_stock"
    INSUFFICIENT = "insufficient"  # quantity exceeds what is left


@dataclass(frozen=True, slots=True)
class CartLine:
    variant_id: int
    product_id: int
    name: str
    variant_title: str | None
    quantity: int
    unit_price: int  # LIVE price (whole tomans)
    unit_price_seen: int  # price the customer last accepted
    available: int  # stock - reserved, never negative
    status: LineStatus

    @property
    def line_total(self) -> int:
        return self.quantity * self.unit_price

    @property
    def price_changed(self) -> bool:
        # Unavailable / sold-out lines show no price, so a change there is not actionable.
        return self.status in (LineStatus.OK, LineStatus.INSUFFICIENT) and self.unit_price != self.unit_price_seen

    @property
    def max_allowed(self) -> int:
        return self.available


@dataclass(frozen=True, slots=True)
class CartView:
    lines: list[CartLine] = field(default_factory=list)
    revision: int = 0
    policy: CartPolicy = field(default_factory=CartPolicy)

    @property
    def is_empty(self) -> bool:
        return not self.lines

    @property
    def total_quantity(self) -> int:
        return sum(l.quantity for l in self.lines)

    @property
    def subtotal(self) -> int:
        """Payable amount of the purchasable lines (live prices)."""
        return sum(l.line_total for l in self.lines if l.status is LineStatus.OK)

    @property
    def has_problems(self) -> bool:
        return any(l.status is not LineStatus.OK for l in self.lines)

    @property
    def has_price_changes(self) -> bool:
        return any(l.price_changed for l in self.lines)

    @property
    def can_checkout(self) -> bool:
        return bool(self.lines) and not self.has_problems and not self.has_price_changes

    def quantity_cap(self, line: CartLine) -> int:
        """Largest quantity the customer may set on this line right now."""
        if line.status is LineStatus.UNAVAILABLE:
            return 0
        return max(min(line.available, self.policy.max_quantity), 0)


class CartService:
    def __init__(self, session: AsyncSession, policy: CartPolicy | None = None) -> None:
        self._s = session
        self._policy = policy or CartPolicy()

    # ================================================================== reads

    async def view(self, user_id: int) -> CartView:
        cart = await self._cart(user_id)
        return await self._build(cart) if cart else CartView(policy=self._policy)

    async def quantities(self, user_id: int, variant_ids: Iterable[int]) -> dict[int, int]:
        ids = list(variant_ids)
        if not ids:
            return {}
        rows = await self._s.execute(
            select(CartItem.variant_id, CartItem.quantity)
            .join(Cart, Cart.id == CartItem.cart_id)
            .where(Cart.user_id == user_id, CartItem.variant_id.in_(ids))
        )
        return {v: q for v, q in rows.all()}

    # ================================================================== writes

    async def ensure_in_cart(self, user_id: int, variant_id: int) -> CartView:
        """Make sure the variant is in the cart (quantity >= 1). Idempotent: tapping "add" twice
        leaves quantity 1; changing the amount is `set_quantity`'s job."""
        cart = await self._lock_cart(user_id)
        row = await self._variant_row(variant_id)
        if row is None or not row.visible:
            raise InvalidInput(fa="⚠️ این کالا در حال حاضر قابل خرید نیست.")
        existing = await self._s.scalar(
            select(CartItem.id).where(CartItem.cart_id == cart.id, CartItem.variant_id == variant_id)
        )
        if existing is None:
            if row.available <= 0:
                raise InvalidInput(fa="🔴 این کالا ناموجود است.")
            lines = await self._s.scalar(
                select(func.count()).select_from(CartItem).where(CartItem.cart_id == cart.id)
            )
            if (lines or 0) >= self._policy.max_lines:
                raise LimitReached(
                    fa=f"⚠️ سبد خرید حداکثر {fa_num(self._policy.max_lines)} کالای متفاوت می‌پذیرد."
                )
            try:
                async with self._s.begin_nested():  # keep the outer transaction usable on a race
                    self._s.add(CartItem(cart_id=cart.id, variant_id=variant_id, quantity=1, unit_price_seen=row.price))
                    await self._s.flush()
            except IntegrityError as exc:  # variant vanished between the check and the insert
                raise NotFound("variant gone", fa="⚠️ این کالا دیگر وجود ندارد.") from exc
            await self._bump(cart)
        return await self._build(cart)

    async def set_quantity(self, user_id: int, variant_id: int, quantity: int) -> CartView:
        """Set the exact quantity (0 removes). Target-based, so repeating it changes nothing."""
        if quantity <= 0:
            return await self.remove(user_id, variant_id)
        if quantity > self._policy.max_quantity:
            raise InvalidInput(fa=f"⚠️ حداکثر {fa_num(self._policy.max_quantity)} عدد از هر کالا.")
        cart = await self._lock_cart(user_id)
        item = await self._item(cart.id, variant_id)
        if item is None:
            raise NotFound("not in cart", fa="⚠️ این کالا دیگر در سبد نیست.")
        if quantity > item.quantity:  # only growth needs stock; shrinking is always allowed
            row = await self._variant_row(variant_id)
            if row is None or not row.visible:
                raise InvalidInput(fa="⚠️ این کالا در حال حاضر قابل خرید نیست.")
            if quantity > row.available:
                raise InvalidInput(
                    fa=f"🟡 فقط {fa_num(row.available)} عدد موجود است." if row.available else "🔴 این کالا ناموجود است."
                )
        if item.quantity != quantity:
            item.quantity = quantity
            await self._s.flush()
            await self._bump(cart)
        return await self._build(cart)

    async def remove(self, user_id: int, variant_id: int) -> CartView:
        """Idempotent: removing something that is already gone is not an error."""
        cart = await self._lock_cart(user_id)
        result = await self._s.execute(
            delete(CartItem).where(CartItem.cart_id == cart.id, CartItem.variant_id == variant_id)
        )
        if result.rowcount:
            await self._bump(cart)
        return await self._build(cart)

    async def clear(self, user_id: int) -> CartView:
        cart = await self._lock_cart(user_id)
        result = await self._s.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        if result.rowcount:
            await self._bump(cart)
        return await self._build(cart)

    async def accept_prices(self, user_id: int, expected_revision: int | None = None) -> CartView:
        """The customer explicitly accepts the prices that were on screen. Bound to the cart
        revision: if anything changed since (another price move, another device), the
        acceptance is refused and the customer must look at the new screen first."""
        cart = await self._lock_cart(user_id)
        self._check_revision(cart, expected_revision)
        changed = [l for l in (await self._build(cart)).lines if l.price_changed]
        for line in changed:
            await self._s.execute(
                update(CartItem)
                .where(CartItem.cart_id == cart.id, CartItem.variant_id == line.variant_id)
                .values(unit_price_seen=line.unit_price)
            )
        if changed:
            await self._bump(cart)
        return await self._build(cart)

    async def fix_problems(self, user_id: int) -> CartView:
        """Drop unavailable/sold-out lines and clamp over-sized quantities to what is left."""
        cart = await self._lock_cart(user_id)
        view = await self._build(cart)
        touched = False
        for line in view.lines:
            if line.status in (LineStatus.UNAVAILABLE, LineStatus.OUT_OF_STOCK):
                await self._s.execute(
                    delete(CartItem).where(CartItem.cart_id == cart.id, CartItem.variant_id == line.variant_id)
                )
                touched = True
            elif line.status is LineStatus.INSUFFICIENT:
                await self._s.execute(
                    update(CartItem)
                    .where(CartItem.cart_id == cart.id, CartItem.variant_id == line.variant_id)
                    .values(quantity=line.available)
                )
                touched = True
        if touched:
            await self._bump(cart)
        return await self._build(cart)

    # ================================================================== checkout seam

    async def lock_for_checkout(self, user_id: int, expected_revision: int | None = None) -> CartView:
        """Phase 6/7 entry point: lock the cart and its variants, then re-validate.

        Call it as the FIRST step of the order-creation transaction. On return the cart row and
        every variant row are locked until commit, so stock read here cannot change before the
        order reserves it. Raises `Conflict` if the cart changed since `expected_revision`,
        has problems, or holds an unaccepted price change.
        """
        cart = await self._lock_cart(user_id)
        self._check_revision(cart, expected_revision)
        ids = (await self._s.scalars(select(CartItem.variant_id).where(CartItem.cart_id == cart.id))).all()
        if ids:
            # GLOBAL LOCK ORDER (checkout and every admin path follow it):
            #   cart -> products (FOR SHARE, ascending id) -> variants (FOR UPDATE, ascending id)
            # FOR SHARE on the products makes an admin price change / archive wait for the
            # order's transaction, so the price validated here is the price the order snapshots.
            product_ids = select(ProductVariant.product_id).where(ProductVariant.id.in_(ids))
            await self._s.execute(
                select(Product.id).where(Product.id.in_(product_ids)).order_by(Product.id).with_for_update(read=True)
            )
            await self._s.execute(
                select(ProductVariant.id).where(ProductVariant.id.in_(ids)).order_by(ProductVariant.id).with_for_update()
            )
        view = await self._build(cart)
        if view.is_empty:
            raise InvalidInput(fa="⚠️ سبد خرید خالی است.")
        if view.has_problems:
            raise Conflict("cart has problems", fa="⚠️ بعضی کالاهای سبد دیگر موجود یا قابل خرید نیستند.")
        if view.has_price_changes:
            raise Conflict("price changed", fa="💱 قیمت بعضی کالاها تغییر کرده است؛ لطفاً سبد را دوباره ببین.")
        return view

    # ================================================================== internals

    @staticmethod
    def _check_revision(cart: Cart, expected: int | None) -> None:
        if expected is not None and cart.revision != expected:
            raise Conflict("cart changed", fa="⚠️ سبد خرید در این فاصله تغییر کرده است. دوباره بررسی کن.")

    async def _cart(self, user_id: int) -> Cart | None:
        return await self._s.scalar(
            select(Cart).where(Cart.user_id == user_id).execution_options(populate_existing=True)
        )

    async def lock_cart(self, user_id: int) -> Cart:
        """Public: get-or-create and lock the user's cart row (first step of order creation)."""
        return await self._lock_cart(user_id)

    async def _lock_cart(self, user_id: int) -> Cart:
        """Get-or-create the user's cart and lock it for the rest of the transaction."""
        await self._s.execute(
            insert(Cart).values(user_id=user_id).on_conflict_do_nothing(index_elements=[Cart.user_id])
        )
        cart = await self._s.scalar(
            select(Cart).where(Cart.user_id == user_id).with_for_update().execution_options(populate_existing=True)
        )
        assert cart is not None
        return cart

    async def _bump(self, cart: Cart) -> None:
        await self._s.execute(update(Cart).where(Cart.id == cart.id).values(revision=Cart.revision + 1))
        await self._s.refresh(cart)

    async def _item(self, cart_id: int, variant_id: int) -> CartItem | None:
        return await self._s.scalar(
            select(CartItem)
            .where(CartItem.cart_id == cart_id, CartItem.variant_id == variant_id)
            .execution_options(populate_existing=True)
        )

    @staticmethod
    def _live_columns():
        c1, c2, c3 = category_chain()
        price = func.coalesce(ProductVariant.price_override, Product.base_price)
        available = func.greatest(ProductVariant.stock - ProductVariant.reserved, 0)
        return c1, c2, c3, price, available

    async def _variant_row(self, variant_id: int):
        c1, c2, c3, price, available = self._live_columns()
        stmt = join_category_chain(
            select(visibility_condition(c1, c2, c3).label("visible"), price.label("price"), available.label("available"))
            .select_from(ProductVariant)
            .join(Product, Product.id == ProductVariant.product_id),
            c1, c2, c3,
        ).where(ProductVariant.id == variant_id)
        return (await self._s.execute(stmt)).one_or_none()

    async def _build(self, cart: Cart) -> CartView:
        c1, c2, c3, price, available = self._live_columns()
        stmt = join_category_chain(
            select(
                CartItem.variant_id, CartItem.quantity, CartItem.unit_price_seen,
                Product.id, Product.name, ProductVariant.title,
                price.label("price"), available.label("available"),
                visibility_condition(c1, c2, c3).label("visible"),
            )
            .select_from(CartItem)
            .join(ProductVariant, ProductVariant.id == CartItem.variant_id)
            .join(Product, Product.id == ProductVariant.product_id),
            c1, c2, c3,
        ).where(CartItem.cart_id == cart.id).order_by(CartItem.id)
        lines: list[CartLine] = []
        for vid, qty, seen, pid, name, title, live, avail, visible in (await self._s.execute(stmt)).all():
            if not visible:
                status = LineStatus.UNAVAILABLE
            elif avail <= 0:
                status = LineStatus.OUT_OF_STOCK
            elif qty > avail:
                status = LineStatus.INSUFFICIENT
            else:
                status = LineStatus.OK
            lines.append(CartLine(vid, pid, name, title, qty, int(live), int(seen), int(avail), status))
        return CartView(lines, cart.revision, self._policy)

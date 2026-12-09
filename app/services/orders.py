"""Transactional order creation, card-to-card payment and receipt submission.

The caller's DbSessionMiddleware commits one transaction per update. Never treat a receipt as
payment: approval is a separate, explicitly authorized Phase 8 action.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, InvalidInput, NotFound, PermissionDenied
from app.db.models import (
    Cart, CartItem, Order, OrderEvent, OrderItem, OrderStatus, Payment, PaymentAccount,
    PaymentStatus, Product, ProductVariant, User,
)
from app.services.checkout import CheckoutService
from app.services.coupons import CouponService, release_coupon
from app.services.cart import CartPolicy, CartService
from app.services.shipping import AddressService


async def release_reservation(session: AsyncSession, order_id: int) -> None:
    """Give an order's reserved units back. Callers MUST hold the order row lock and have
    verified the status still reserves stock (that is what makes the release happen once)."""
    items = (await session.scalars(select(OrderItem).where(OrderItem.order_id == order_id))).all()
    for item in sorted(items, key=lambda x: x.variant_id or 0):
        if item.variant_id is not None:
            result = await session.execute(update(ProductVariant).where(
                ProductVariant.id == item.variant_id,
                ProductVariant.reserved >= item.quantity,
            ).values(reserved=ProductVariant.reserved - item.quantity))
            if result.rowcount != 1:
                raise Conflict("reservation invariant broken")


class OrderService:
    def __init__(self, session: AsyncSession, *, policy: CartPolicy | None = None,
                 timeout_minutes: int = 120, max_open_orders: int = 3,
                 order_block: str | None = None) -> None:
        self._s = session
        self._policy = policy
        self._timeout = timeout_minutes
        self._max_open = max_open_orders
        self._block = order_block  # Persian reason while the store is closed to new orders

    async def create_from_cart(self, user_id: int, *, method_id: int, address_id: int | None,
                               expected_revision: int, coupon_code: str | None = None) -> tuple[Order, Payment, bool]:
        """Lock, revalidate, reserve stock and empty cart atomically. Returns (order,payment,replayed)."""
        cart = await CartService(self._s, self._policy).lock_cart(user_id)
        key = str(expected_revision)
        existing = await self._s.scalar(select(Order).where(
            Order.user_id == user_id, Order.idempotency_key == key
        ).with_for_update())
        if existing:
            payment = await self._s.scalar(select(Payment).where(Payment.order_id == existing.id).order_by(Payment.id.desc()).limit(1))
            if payment is None:
                raise Conflict("order has no payment")
            return existing, payment, True
        if self._block:
            raise Conflict("store closed", fa=self._block)

        open_count = await self._s.scalar(select(func.count()).select_from(Order).where(
            Order.user_id == user_id,
            Order.status.in_([OrderStatus.PENDING_PAYMENT.value, OrderStatus.AWAITING_REVIEW.value]),
        ))
        if open_count >= self._max_open:
            raise Conflict("open order limit", fa="⚠️ چند سفارش پرداخت‌نشده داری؛ ابتدا یکی را کامل یا لغو کن.")

        quote = await CheckoutService(self._s, self._policy).quote(
            user_id, method_id=method_id, address_id=address_id,
            expected_revision=expected_revision, lock=True, coupon_code=coupon_code,
        )
        rows = (await self._s.execute(
            select(CartItem, Product, ProductVariant)
            .join(ProductVariant, ProductVariant.id == CartItem.variant_id)
            .join(Product, Product.id == ProductVariant.product_id)
            .where(CartItem.cart_id == cart.id).order_by(ProductVariant.id)
        )).all()
        if len(rows) != len(quote.cart.lines):
            raise Conflict("cart changed during quote")

        accounts = (await self._s.scalars(select(PaymentAccount).where(
            PaymentAccount.is_active.is_(True)
        ).order_by(PaymentAccount.sort_order, PaymentAccount.id))).all()
        if not accounts:
            raise Conflict("no active payment account", fa="⚠️ در حال حاضر اطلاعات کارت پرداخت ثبت نشده است؛ کمی بعد تلاش کن.")
        instruction_snapshot = [{"bank": a.bank_name, "holder": a.holder_name, "card": a.card_number}
                                for a in accounts]
        a = quote.address
        now = datetime.now(timezone.utc)
        order = Order(
            user_id=user_id, status=OrderStatus.PENDING_PAYMENT.value, idempotency_key=key,
            subtotal=quote.subtotal, shipping_fee=quote.shipping_fee, total=quote.total,
            discount=quote.discount, coupon_id=quote.coupon.id if quote.coupon else None,
            coupon_code=quote.coupon.code if quote.coupon else None,
            shipping_method_id=quote.method.id, shipping_name=quote.method.name,
            shipping_icon=quote.method.icon,
            recipient_name=a.recipient_name if a else None, phone=a.phone if a else None,
            province=a.province if a else None, city=a.city if a else None,
            address=a.address if a else None, postal_code=a.postal_code if a else None,
            expires_at=now + timedelta(minutes=self._timeout),
        )
        self._s.add(order)
        try:
            await self._s.flush()
        except IntegrityError as exc:
            raise Conflict("duplicate order attempt") from exc
        self._s.add(OrderEvent(order_id=order.id, from_status=None,
                               to_status=OrderStatus.PENDING_PAYMENT.value, actor_telegram_id=None,
                               note="Order created"))
        # Locking protocol: cart -> product rows FOR SHARE -> variant rows FOR UPDATE -> shipping
        # row FOR SHARE. Stock guard is repeated in SQL as defense in depth.
        for item, product, variant in rows:
            result = await self._s.execute(update(ProductVariant).where(
                ProductVariant.id == variant.id,
                ProductVariant.stock - ProductVariant.reserved >= item.quantity,
                ProductVariant.is_active.is_(True),
            ).values(reserved=ProductVariant.reserved + item.quantity))
            if result.rowcount != 1:
                raise Conflict("stock changed", fa="⚠️ موجودی یکی از کالاها تغییر کرد؛ سبد را بررسی کن.")
            self._s.add(OrderItem(
                order_id=order.id, variant_id=variant.id, product_name=product.name,
                variant_title=variant.title, sku=variant.sku,
                unit_price=_cart_line_by_variant(quote.cart, variant.id).unit_price,
                quantity=item.quantity,
            ))
        payment = Payment(order_id=order.id, method="card_to_card", amount=quote.total,
                          instructions=instruction_snapshot, status=PaymentStatus.PENDING.value)
        self._s.add(payment)
        await self._s.flush()
        if quote.coupon is not None:  # coupon row is locked (quote lock=True): count check and insert are atomic
            await CouponService(self._s).redeem(quote.coupon, user_id, order.id, quote.discount)
        await self._s.execute(update(Cart).where(Cart.id == cart.id).values(revision=Cart.revision + 1))
        await self._s.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        await self._s.refresh(order)
        return order, payment, False

    async def submit_receipt(self, user_id: int, order_number: int, *, file_id: str,
                             file_unique_id: str, kind: str) -> Order:
        if not file_id or not file_unique_id or kind not in {"photo", "document"}:
            raise InvalidInput(fa="⚠️ تصویر یا فایل رسید معتبر نیست.")
        order = await self._s.scalar(select(Order).where(
            Order.number == order_number, Order.user_id == user_id
        ).with_for_update())
        if order is None:
            raise NotFound(fa="⚠️ سفارش پیدا نشد.")
        if order.status != OrderStatus.PENDING_PAYMENT.value:
            raise Conflict("order does not accept a receipt", fa="⚠️ این سفارش دیگر رسید نمی‌پذیرد.")
        if order.expires_at <= datetime.now(timezone.utc):
            raise Conflict("order expired", fa="⌛️ مهلت پرداخت این سفارش تمام شده است.")
        payment = await self._s.scalar(select(Payment).where(
            Payment.order_id == order.id, Payment.status == PaymentStatus.PENDING.value
        ).with_for_update())
        if payment is None:
            raise Conflict("payment not open")
        payment.receipt_file_id = file_id
        payment.receipt_file_unique_id = file_unique_id
        payment.receipt_kind = kind
        payment.submitted_at = datetime.now(timezone.utc)
        payment.status = PaymentStatus.SUBMITTED.value
        old = order.status
        order.status = OrderStatus.AWAITING_REVIEW.value
        self._s.add(OrderEvent(order_id=order.id, from_status=old, to_status=order.status,
                               actor_telegram_id=None, note="Receipt submitted; awaiting admin review"))
        try:
            await self._s.flush()
        except IntegrityError as exc:
            raise Conflict("receipt already used", fa="⚠️ این رسید قبلاً برای سفارش دیگری فرستاده شده است.") from exc
        return order

    async def cancel(self, user_id: int, order_number: int) -> Order:
        """Customer cancellation only before a receipt is submitted; releases reservation once."""
        order = await self._s.scalar(select(Order).where(
            Order.number == order_number, Order.user_id == user_id
        ).with_for_update())
        if order is None:
            raise NotFound(fa="⚠️ سفارش پیدا نشد.")
        if order.status != OrderStatus.PENDING_PAYMENT.value:
            raise Conflict("cannot cancel this order", fa="⚠️ این سفارش قابل لغو نیست؛ اگر رسید فرستادی با پشتیبانی تماس بگیر.")
        payment = await self._s.scalar(select(Payment).where(Payment.order_id == order.id).order_by(Payment.id.desc()).limit(1).with_for_update())
        if payment is None or payment.status != PaymentStatus.PENDING.value:
            raise Conflict("receipt already submitted", fa="⚠️ پس از ارسال رسید، لغو از این بخش ممکن نیست.")
        await release_reservation(self._s, order.id)
        await release_coupon(self._s, order.id)
        old = order.status
        order.status = OrderStatus.CANCELLED.value
        order.cancelled_at = datetime.now(timezone.utc)
        order.cancel_reason = "Customer cancelled before receipt"
        payment.status = PaymentStatus.CANCELLED.value
        self._s.add(OrderEvent(order_id=order.id, from_status=old, to_status=order.status,
                               actor_telegram_id=None, note=order.cancel_reason))
        await self._s.flush()
        return order

    async def get_for_user(self, user_id: int, order_number: int) -> tuple[Order, Payment]:
        order = await self._s.scalar(select(Order).where(
            Order.number == order_number, Order.user_id == user_id
        ))
        if order is None:
            raise NotFound(fa="⚠️ سفارش پیدا نشد.")
        payment = await self._s.scalar(select(Payment).where(Payment.order_id == order.id).order_by(Payment.id.desc()).limit(1))
        if payment is None:
            raise NotFound("payment missing")
        return order, payment


class PaymentAccountService:
    """Owner-only card management; payment instructions are snapshotted on each order."""
    def __init__(self, session: AsyncSession, rbac) -> None:
        self._s, self._rbac = session, rbac

    def _owner_only(self, actor_id: int) -> None:
        """Card numbers are managed by the OWNER only; no role/permission can grant this."""
        if not self._rbac.is_owner(actor_id):
            raise PermissionDenied("only the owner manages payment cards")

    async def add(self, actor_id: int, *, bank_name: str, holder_name: str, card_number: str) -> PaymentAccount:
        from app.core.permissions import Permission
        from app.services import audit
        import re
        self._owner_only(actor_id)
        bank_name, holder_name = " ".join(bank_name.split()), " ".join(holder_name.split())
        card_number = "".join(c for c in card_number if c.isdigit())
        if not 2 <= len(bank_name) <= 60 or not 2 <= len(holder_name) <= 100 or not re.fullmatch(r"\d{16}", card_number):
            raise InvalidInput(fa="⚠️ نام بانک، نام صاحب کارت یا شمارهٔ ۱۶ رقمی معتبر نیست.")
        account = PaymentAccount(bank_name=bank_name, holder_name=holder_name, card_number=card_number)
        self._s.add(account)
        try:
            await self._s.flush()
        except IntegrityError as exc:
            raise Conflict("duplicate card", fa="⚠️ این شماره کارت قبلاً ثبت شده است.") from exc
        await audit.record(self._s, actor_id=actor_id, action="payment_account.create",
                           target_type="payment_account", target_id=account.id,
                           new={"bank_name": bank_name, "holder_name": holder_name,
                                "card_number_suffix": card_number[-4:]})
        return account

    async def list(self, actor_id: int) -> list[PaymentAccount]:
        self._owner_only(actor_id)
        return list((await self._s.scalars(select(PaymentAccount).order_by(PaymentAccount.sort_order, PaymentAccount.id))).all())

    async def set_active(self, actor_id: int, account_id: int, active: bool) -> PaymentAccount:
        from app.core.permissions import Permission
        from app.services import audit
        self._owner_only(actor_id)
        account = await self._s.scalar(select(PaymentAccount).where(PaymentAccount.id == account_id).with_for_update())
        if account is None:
            raise NotFound(fa="⚠️ کارت پیدا نشد.")
        if account.is_active == active:
            return account
        if not active and account.is_active and await self._s.scalar(select(func.count()).select_from(PaymentAccount).where(PaymentAccount.is_active.is_(True))) <= 1:
            raise Conflict("last active card", fa="⚠️ دست‌کم یک کارت فعال باید باقی بماند.")
        old = account.is_active
        account.is_active = active
        await audit.record(self._s, actor_id=actor_id, action="payment_account.update",
                           target_type="payment_account", target_id=account.id,
                           old={"active": old}, new={"active": active})
        return account

    async def remove(self, actor_id: int, account_id: int) -> None:
        from app.core.permissions import Permission
        from app.services import audit
        self._owner_only(actor_id)
        account = await self._s.scalar(select(PaymentAccount).where(PaymentAccount.id == account_id).with_for_update())
        if account is None:
            return
        if account.is_active and await self._s.scalar(select(func.count()).select_from(PaymentAccount).where(PaymentAccount.is_active.is_(True))) <= 1:
            raise Conflict("last active card", fa="⚠️ دست‌کم یک کارت فعال باید باقی بماند.")
        card_id, suffix = account.id, account.card_number[-4:]
        await self._s.delete(account)
        await audit.record(self._s, actor_id=actor_id, action="payment_account.delete",
                           target_type="payment_account", target_id=card_id,
                           old={"card_number_suffix": suffix})


def _cart_line_by_variant(cart, variant_id: int):
    return next(line for line in cart.lines if line.variant_id == variant_id)


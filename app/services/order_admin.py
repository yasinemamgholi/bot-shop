"""Staff-side order handling: payment review, status lifecycle, admin cancel, expiry sweep.

Every transition goes through `_move` (TRANSITIONS table). Lock order everywhere:
order FOR UPDATE -> payment FOR UPDATE -> variants FOR UPDATE (ascending id), so approve /
reject / cancel / expiry / customer actions on one order serialise and exactly one wins.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, InvalidInput, NotFound, PermissionDenied
from app.core.permissions import Permission as P
from app.db.models import (
    Order, OrderEvent, OrderItem, OrderStatus, Payment, PaymentAccount, PaymentStatus, ProductVariant, User,
)
from app.db.models.order import TRANSITIONS
from app.services import audit
from app.services.coupons import release_coupon
from app.services.orders import release_reservation

PAGE_SIZE = 8
REVIEW_WINDOW_HOURS = 24  # fresh payment window after a rejected receipt
VIEW_PERMS = (P.ORDER_VIEW, P.ORDER_MANAGE, P.PAYMENT_VIEW, P.PAYMENT_VERIFY)


@dataclass(frozen=True)
class OrderPage:
    items: list[Order]
    page: int
    pages: int
    total: int


@dataclass(frozen=True)
class OrderDetail:
    order: Order
    items: list[OrderItem]
    payment: Payment | None
    customer: User


@dataclass(frozen=True)
class Outcome:
    """What happened + whom to tell (the caller sends the message AFTER the commit)."""

    order: Order
    customer_telegram_id: int


class OrderAdminService:
    def __init__(self, session: AsyncSession, rbac) -> None:
        self._s, self._rbac = session, rbac

    # ------------------------------------------------------------------ guards / reads
    async def _need(self, actor_id: int, *perms: P) -> None:
        have = await self._rbac.permissions_of(actor_id)
        if not have & set(perms):
            raise PermissionDenied("missing permission")

    async def list_orders(self, actor_id: int, *, status: str | None, page: int) -> OrderPage:
        await self._need(actor_id, *VIEW_PERMS)
        if status is not None and status not in {s.value for s in OrderStatus}:
            raise InvalidInput(fa="⚠️ وضعیت نامعتبر است.")
        cond = [Order.status == status] if status else []
        total = await self._s.scalar(select(func.count()).select_from(Order).where(*cond)) or 0
        pages = max((total + PAGE_SIZE - 1) // PAGE_SIZE, 1)
        page = min(max(page, 1), pages)
        rows = (await self._s.scalars(
            select(Order).where(*cond).order_by(Order.id.desc()).limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE)
        )).all()
        return OrderPage(list(rows), page, pages, total)

    async def count_awaiting(self, actor_id: int) -> int:
        await self._need(actor_id, *VIEW_PERMS)
        return await self._s.scalar(select(func.count()).select_from(Order).where(
            Order.status == OrderStatus.AWAITING_REVIEW.value)) or 0

    async def detail(self, actor_id: int, number: int) -> OrderDetail:
        await self._need(actor_id, *VIEW_PERMS)
        order = await self._s.scalar(select(Order).where(Order.number == number))
        if order is None:
            raise NotFound(fa="⚠️ سفارش پیدا نشد.")
        items = (await self._s.scalars(
            select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id))).all()
        payment = await self._latest_payment(order.id)
        customer = await self._s.get(User, order.user_id)
        return OrderDetail(order, list(items), payment, customer)

    async def reviewers(self) -> list[int]:
        """Telegram ids that may verify payments: the owner plus active admins with PAYMENT_VERIFY."""
        from app.db.models import Admin, AdminRole, RolePermission
        rows = (await self._s.scalars(
            select(Admin.telegram_id).distinct()
            .join(AdminRole, AdminRole.admin_id == Admin.id)
            .join(RolePermission, RolePermission.role_id == AdminRole.role_id)
            .where(Admin.is_active.is_(True), RolePermission.permission == P.PAYMENT_VERIFY.value)
        )).all()
        ids = set(rows)
        ids.add(self._rbac._owner_id)
        return sorted(ids)

    async def _latest_payment(self, order_id: int, lock: bool = False) -> Payment | None:
        q = select(Payment).where(Payment.order_id == order_id).order_by(Payment.id.desc()).limit(1)
        return await self._s.scalar(q.with_for_update() if lock else q)

    async def _lock_order(self, number: int) -> Order:
        order = await self._s.scalar(select(Order).where(Order.number == number).with_for_update())
        if order is None:
            raise NotFound(fa="⚠️ سفارش پیدا نشد.")
        return order

    async def _customer_tid(self, order: Order) -> int:
        return await self._s.scalar(select(User.telegram_id).where(User.id == order.user_id))

    def _move(self, order: Order, to: OrderStatus, actor_id: int | None, note: str) -> None:
        if to.value not in TRANSITIONS[order.status]:
            raise Conflict(f"illegal transition {order.status}->{to.value}",
                           fa="⚠️ وضعیت سفارش در این فاصله تغییر کرد؛ صفحه را دوباره باز کن.")
        old = order.status
        order.status = to.value
        self._s.add(OrderEvent(order_id=order.id, from_status=old, to_status=to.value,
                               actor_telegram_id=actor_id, note=note[:300]))

    # ------------------------------------------------------------------ payment review
    async def approve(self, actor_id: int, number: int) -> Outcome:
        await self._need(actor_id, P.PAYMENT_VERIFY)
        order = await self._lock_order(number)
        payment = await self._latest_payment(order.id, lock=True)
        if order.status != OrderStatus.AWAITING_REVIEW.value or payment is None \
                or payment.status != PaymentStatus.SUBMITTED.value:
            raise Conflict("not awaiting review", fa="⚠️ این پرداخت دیگر در انتظار بررسی نیست (شاید قبلاً بررسی شده).")
        now = datetime.now(timezone.utc)
        payment.status = PaymentStatus.APPROVED.value
        payment.reviewed_by, payment.reviewed_at = actor_id, now
        order.paid_at = now
        self._move(order, OrderStatus.PAID, actor_id, "Payment approved")
        await self._s.flush()
        await audit.record(self._s, actor_id=actor_id, action="payment.approve", target_type="order",
                           target_id=order.number, new={"amount": payment.amount})
        return Outcome(order, await self._customer_tid(order))

    async def reject(self, actor_id: int, number: int, reason: str) -> Outcome:
        await self._need(actor_id, P.PAYMENT_VERIFY)
        reason = " ".join((reason or "").split())
        if not 3 <= len(reason) <= 300:
            raise InvalidInput(fa="⚠️ دلیل رد باید بین ۳ تا ۳۰۰ نویسه باشد.")
        order = await self._lock_order(number)
        payment = await self._latest_payment(order.id, lock=True)
        if order.status != OrderStatus.AWAITING_REVIEW.value or payment is None \
                or payment.status != PaymentStatus.SUBMITTED.value:
            raise Conflict("not awaiting review", fa="⚠️ این پرداخت دیگر در انتظار بررسی نیست (شاید قبلاً بررسی شده).")
        now = datetime.now(timezone.utc)
        payment.status = PaymentStatus.REJECTED.value
        payment.reviewed_by, payment.reviewed_at, payment.reject_reason = actor_id, now, reason
        self._move(order, OrderStatus.PENDING_PAYMENT, actor_id, f"Receipt rejected: {reason}")
        order.expires_at = now + timedelta(hours=REVIEW_WINDOW_HOURS)
        await self._s.flush()  # the rejected row leaves the "one open payment" index first
        accounts = (await self._s.scalars(
            select(PaymentAccount).where(PaymentAccount.is_active.is_(True))
            .order_by(PaymentAccount.sort_order, PaymentAccount.id))).all()
        snapshot = [{"bank": a.bank_name, "holder": a.holder_name, "card": a.card_number} for a in accounts] \
            or payment.instructions
        self._s.add(Payment(order_id=order.id, method=payment.method, amount=payment.amount,
                            instructions=snapshot, status=PaymentStatus.PENDING.value))
        await self._s.flush()
        await audit.record(self._s, actor_id=actor_id, action="payment.reject", target_type="order",
                           target_id=order.number, new={"reason": reason})
        return Outcome(order, await self._customer_tid(order))

    # ------------------------------------------------------------------ lifecycle
    async def advance(self, actor_id: int, number: int, to: str, tracking_code: str | None = None) -> Outcome:
        await self._need(actor_id, P.ORDER_MANAGE)
        try:
            target = OrderStatus(to)
        except ValueError as exc:
            raise InvalidInput(fa="⚠️ وضعیت نامعتبر است.") from exc
        if target not in (OrderStatus.PROCESSING, OrderStatus.SHIPPED, OrderStatus.DELIVERED):
            raise InvalidInput(fa="⚠️ این تغییر وضعیت مجاز نیست.")
        code = None
        if target is OrderStatus.SHIPPED:
            code = " ".join((tracking_code or "").split())
            if not 3 <= len(code) <= 64:
                raise InvalidInput(fa="⚠️ کد رهگیری باید بین ۳ تا ۶۴ نویسه باشد (برای تحویل حضوری یک توضیح کوتاه بنویس).")
        order = await self._lock_order(number)
        self._move(order, target, actor_id, f"Status set to {target.value}")
        now = datetime.now(timezone.utc)
        if target is OrderStatus.SHIPPED:
            await self._finalize_stock(order.id)
            order.shipped_at, order.tracking_code = now, code
        elif target is OrderStatus.DELIVERED:
            order.delivered_at = now
        await self._s.flush()
        await audit.record(self._s, actor_id=actor_id, action=f"order.{target.value}", target_type="order",
                           target_id=order.number, new={"tracking_code": code} if code else None)
        return Outcome(order, await self._customer_tid(order))

    async def _finalize_stock(self, order_id: int) -> None:
        """Goods leave: stock and reserved both drop by the ordered quantity (guarded)."""
        items = (await self._s.scalars(select(OrderItem).where(OrderItem.order_id == order_id))).all()
        for item in sorted(items, key=lambda x: x.variant_id or 0):
            if item.variant_id is None:
                continue
            res = await self._s.execute(update(ProductVariant).where(
                ProductVariant.id == item.variant_id,
                ProductVariant.reserved >= item.quantity, ProductVariant.stock >= item.quantity,
            ).values(stock=ProductVariant.stock - item.quantity, reserved=ProductVariant.reserved - item.quantity))
            if res.rowcount != 1:
                raise Conflict("stock invariant broken", fa="⚠️ موجودی این سفارش ناسازگار است؛ با مالک هماهنگ کن.")

    async def cancel(self, actor_id: int, number: int, reason: str) -> Outcome:
        await self._need(actor_id, P.ORDER_MANAGE)
        reason = " ".join((reason or "").split()) or "Cancelled by staff"
        order = await self._lock_order(number)
        payment = await self._latest_payment(order.id, lock=True)
        self._move(order, OrderStatus.CANCELLED, actor_id, f"Cancelled by staff: {reason}")
        await release_reservation(self._s, order.id)
        await release_coupon(self._s, order.id)
        order.cancelled_at, order.cancel_reason = datetime.now(timezone.utc), reason[:200]
        if payment is not None and payment.status in (PaymentStatus.PENDING.value, PaymentStatus.SUBMITTED.value):
            payment.status = PaymentStatus.CANCELLED.value
        await self._s.flush()
        await audit.record(self._s, actor_id=actor_id, action="order.cancel", target_type="order",
                           target_id=order.number, new={"reason": reason[:200]})
        return Outcome(order, await self._customer_tid(order))

    # ------------------------------------------------------------------ expiry (system)
    async def expire_due(self, limit: int = 50) -> list[Outcome]:
        """Cancel unpaid orders whose window passed and give the stock back. Safe to run from
        several processes: rows are claimed with SKIP LOCKED and re-validated under the lock."""
        now = datetime.now(timezone.utc)
        orders = (await self._s.scalars(
            select(Order).where(Order.status == OrderStatus.PENDING_PAYMENT.value, Order.expires_at <= now)
            .order_by(Order.expires_at).limit(limit).with_for_update(skip_locked=True)
        )).all()
        done: list[Outcome] = []
        for order in orders:
            payment = await self._latest_payment(order.id, lock=True)
            if payment is not None and payment.status != PaymentStatus.PENDING.value:
                continue  # a receipt landed in the meantime
            self._move(order, OrderStatus.EXPIRED, None, "Payment window expired")
            await release_reservation(self._s, order.id)
            await release_coupon(self._s, order.id)
            order.cancelled_at, order.cancel_reason = now, "Payment window expired"
            if payment is not None:
                payment.status = PaymentStatus.CANCELLED.value
            done.append(Outcome(order, await self._customer_tid(order)))
        await self._s.flush()
        return done

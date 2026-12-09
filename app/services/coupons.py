"""Coupons: staff management (COUPON_VIEW / COUPON_MANAGE) and customer-side validation/redemption.

Concurrency: validation for an order runs under `SELECT ... FOR UPDATE` on the coupon row, inside the
order-creation transaction, and the redemption row is inserted in that same transaction. Two checkouts
racing for the last use therefore serialise on the coupon row; the loser re-counts and is refused.
Lock order stays: cart -> products -> variants -> shipping method -> coupon (always last).
The discount applies to the goods subtotal only and is capped so the goods never become free.
"""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, InvalidInput, NotFound, PermissionDenied
from app.core.permissions import Permission as P
from app.db.models import Coupon, CouponRedemption
from app.services import audit

PAGE_SIZE = 8
CODE_RE = re.compile(r"^[A-Z0-9_-]{3,20}$")
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٬٫,", "01234567890123456789" + "   ")


class CouponInvalid(InvalidInput):
    """The code cannot be used for this order (unknown, expired, used up, below the minimum...)."""


def normalize_code(raw: str) -> str:
    return "".join((raw or "").split()).upper().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))


def parse_int(raw: str, what: str, lo: int, hi: int) -> int:
    text = (raw or "").translate(_DIGITS).replace(" ", "")
    if not (text.isascii() and text.isdigit()) or not lo <= int(text) <= hi:
        raise InvalidInput(fa=f"⚠️ {what} باید یک عدد بین {lo} و {hi} باشد.")
    return int(text)


def compute_discount(coupon: Coupon, subtotal: int) -> int:
    """Discount in toman for this goods subtotal; never makes the goods free (>= 1 toman remains)."""
    if coupon.kind == "percent":
        amount = subtotal * coupon.value // 100
        if coupon.max_discount:
            amount = min(amount, coupon.max_discount)
    else:
        amount = coupon.value
    return max(0, min(amount, subtotal - 1))


@dataclass(frozen=True)
class CouponPage:
    items: list[Coupon]
    page: int
    pages: int
    total: int


class CouponService:
    def __init__(self, session: AsyncSession, rbac=None) -> None:
        self._s, self._rbac = session, rbac

    # ------------------------------------------------------------------ customer side
    async def apply(self, user_id: int, code: str, subtotal: int, *, lock: bool) -> tuple[Coupon, int]:
        """Validate `code` for this user and subtotal. With lock=True (order creation) the coupon row is
        locked first so the usage counts below cannot change before the redemption is inserted."""
        code = normalize_code(code)
        if not CODE_RE.match(code):
            raise CouponInvalid(fa="⚠️ کد تخفیف معتبر نیست.")
        q = select(Coupon).where(Coupon.code == code)
        coupon = await self._s.scalar(q.with_for_update() if lock else q)
        if coupon is None or not coupon.is_active:
            raise CouponInvalid(fa="⚠️ کد تخفیف معتبر نیست.")
        if coupon.expires_at is not None and coupon.expires_at <= datetime.now(timezone.utc):
            raise CouponInvalid(fa="⌛️ مهلت این کد تخفیف تمام شده است.")
        if subtotal < coupon.min_subtotal:
            from app.utils.formatters import format_price
            raise CouponInvalid(fa=f"⚠️ این کد برای خرید بالای {format_price(coupon.min_subtotal)} است.")
        live = Coupon.id == CouponRedemption.coupon_id
        if coupon.usage_limit is not None:
            used = await self._s.scalar(select(func.count()).select_from(CouponRedemption).where(
                CouponRedemption.coupon_id == coupon.id, CouponRedemption.released_at.is_(None))) or 0
            if used >= coupon.usage_limit:
                raise CouponInvalid(fa="⚠️ ظرفیت استفاده از این کد تمام شده است.")
        mine = await self._s.scalar(select(func.count()).select_from(CouponRedemption).where(
            CouponRedemption.coupon_id == coupon.id, CouponRedemption.user_id == user_id,
            CouponRedemption.released_at.is_(None))) or 0
        if mine >= coupon.per_user_limit:
            raise CouponInvalid(fa="⚠️ قبلاً از این کد استفاده کرده‌ای.")
        discount = compute_discount(coupon, subtotal)
        if discount <= 0:
            raise CouponInvalid(fa="⚠️ این کد روی این سبد تخفیفی ایجاد نمی‌کند.")
        return coupon, discount

    async def code_exists(self, code: str) -> bool:
        return await self._s.scalar(select(Coupon.id).where(Coupon.code == normalize_code(code))) is not None

    async def redeem(self, coupon: Coupon, user_id: int, order_id: int, amount: int) -> None:
        """Must run in the same transaction that holds the coupon lock taken by apply(lock=True)."""
        self._s.add(CouponRedemption(coupon_id=coupon.id, user_id=user_id, order_id=order_id, amount=amount))
        try:
            await self._s.flush()
        except IntegrityError as exc:
            raise Conflict("coupon already redeemed for this order") from exc

    # ------------------------------------------------------------------ staff side
    async def _need(self, actor_id: int, *perms: P) -> None:
        if not await self._rbac.permissions_of(actor_id) & set(perms):
            raise PermissionDenied("missing permission")

    async def list(self, actor_id: int, page: int) -> CouponPage:
        await self._need(actor_id, P.COUPON_VIEW, P.COUPON_MANAGE)
        total = await self._s.scalar(select(func.count()).select_from(Coupon)) or 0
        pages = max((total + PAGE_SIZE - 1) // PAGE_SIZE, 1)
        page = min(max(page, 1), pages)
        rows = (await self._s.scalars(select(Coupon).order_by(Coupon.id.desc())
                                      .limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE))).all()
        return CouponPage(list(rows), page, pages, total)

    async def get(self, actor_id: int, coupon_id: int) -> tuple[Coupon, int]:
        await self._need(actor_id, P.COUPON_VIEW, P.COUPON_MANAGE)
        coupon = await self._s.get(Coupon, coupon_id)
        if coupon is None:
            raise NotFound(fa="⚠️ کوپن پیدا نشد.")
        used = await self._s.scalar(select(func.count()).select_from(CouponRedemption).where(
            CouponRedemption.coupon_id == coupon.id, CouponRedemption.released_at.is_(None))) or 0
        return coupon, used

    async def create(self, actor_id: int, *, code: str, kind: str, value: int, max_discount: int | None,
                     min_subtotal: int, usage_limit: int | None, per_user_limit: int,
                     expires_in_days: int | None) -> Coupon:
        await self._need(actor_id, P.COUPON_MANAGE)
        code = normalize_code(code)
        if not CODE_RE.match(code):
            raise InvalidInput(fa="⚠️ کد باید ۳ تا ۲۰ حرف انگلیسی/عدد (با - یا _) باشد.")
        if kind not in ("percent", "fixed"):
            raise InvalidInput(fa="⚠️ نوع تخفیف نامعتبر است.")
        if kind == "percent" and not 1 <= value <= 100:
            raise InvalidInput(fa="⚠️ درصد باید بین ۱ تا ۱۰۰ باشد.")
        if kind == "fixed" and not 1 <= value <= 1_000_000_000:
            raise InvalidInput(fa="⚠️ مبلغ تخفیف نامعتبر است.")
        if kind == "fixed":
            max_discount = None
        coupon = Coupon(
            code=code, kind=kind, value=value, max_discount=max_discount, min_subtotal=min_subtotal,
            usage_limit=usage_limit, per_user_limit=per_user_limit, created_by=actor_id,
            expires_at=datetime.now(timezone.utc) + timedelta(days=expires_in_days) if expires_in_days else None,
        )
        try:
            async with self._s.begin_nested():  # a duplicate must not poison the caller's transaction
                self._s.add(coupon)
                await self._s.flush()
        except IntegrityError as exc:
            raise Conflict("duplicate coupon code", fa="⚠️ این کد قبلاً ثبت شده است.") from exc
        await audit.record(self._s, actor_id=actor_id, action="coupon.create", target_type="coupon",
                           target_id=coupon.id, new={"code": code, "kind": kind, "value": value,
                                                     "usage_limit": usage_limit, "per_user_limit": per_user_limit})
        return coupon

    async def set_active(self, actor_id: int, coupon_id: int, active: bool) -> Coupon:
        await self._need(actor_id, P.COUPON_MANAGE)
        coupon = await self._s.scalar(select(Coupon).where(Coupon.id == coupon_id).with_for_update())
        if coupon is None:
            raise NotFound(fa="⚠️ کوپن پیدا نشد.")
        if coupon.is_active != active:
            coupon.is_active = active
            await self._s.flush()
            await audit.record(self._s, actor_id=actor_id, action="coupon.activate" if active else "coupon.deactivate",
                               target_type="coupon", target_id=coupon.id, new={"is_active": active})
        return coupon

    async def delete(self, actor_id: int, coupon_id: int) -> None:
        """Only never-used coupons can be deleted; used ones are deactivated so history stays intact."""
        await self._need(actor_id, P.COUPON_MANAGE)
        coupon = await self._s.scalar(select(Coupon).where(Coupon.id == coupon_id).with_for_update())
        if coupon is None:
            raise NotFound(fa="⚠️ کوپن پیدا نشد.")
        if await self._s.scalar(select(func.count()).select_from(CouponRedemption).where(
                CouponRedemption.coupon_id == coupon.id)):
            raise Conflict("coupon was used", fa="⚠️ این کوپن استفاده شده است؛ به‌جای حذف، غیرفعالش کن.")
        code = coupon.code
        await self._s.delete(coupon)
        await self._s.flush()
        await audit.record(self._s, actor_id=actor_id, action="coupon.delete", target_type="coupon",
                           target_id=coupon_id, old={"code": code})


async def release_coupon(session: AsyncSession, order_id: int) -> None:
    """Give a cancelled/expired order's coupon use back to the pool (idempotent)."""
    await session.execute(update(CouponRedemption).where(
        CouponRedemption.order_id == order_id, CouponRedemption.released_at.is_(None)
    ).values(released_at=func.now()))

"""Delivery addresses and shipping methods.

Customer side: `AddressService` (saved addresses, max 5, one default) and `ShippingService.active`.
Owner side: `ShippingService` write methods (permission STORE_SETTINGS, audited).

Orders (Phase 7) COPY the address text and the method name/fee, so editing or deleting either
afterwards never changes an existing order.
"""
import re
from dataclasses import dataclass

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, InvalidInput, LimitReached, NotFound
from app.core.permissions import Permission
from app.db.models import ShippingMethod, User, UserAddress
from app.db.models.shipping import MAX_ADDRESSES_PER_USER
from app.services import audit
from app.services.rbac import RbacService
from app.utils.formatters import fa_num, format_price, normalize_text

MAX_SHIPPING_METHODS = 12
MAX_FEE = 100_000_000  # 100 million toman: a typo guard, not a business rule

_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f​‎‏‪-‮⁦-⁩]")


def _line(text: str) -> str:
    return " ".join(_CONTROL.sub(" ", text).split())


# ============================================================================ validation


def normalize_phone(raw: str) -> str:
    """'۰۹۱۲ ۳۴۵ ۶۷۸۹', '+98 912 345 6789', '0098912…' -> '09123456789'."""
    t = re.sub(r"[\s\-()]", "", normalize_text(raw))
    for prefix in ("+98", "0098", "98"):
        if t.startswith(prefix) and len(t) == len(prefix) + 10:
            t = "0" + t[len(prefix):]
            break
    if not re.fullmatch(r"09\d{9}", t):
        raise InvalidInput(fa="⚠️ شمارهٔ موبایل معتبر نیست. مثال: <code>09123456789</code>")
    return t


def normalize_postal(raw: str) -> str:
    t = re.sub(r"[\s\-]", "", normalize_text(raw))
    if not re.fullmatch(r"\d{10}", t):
        raise InvalidInput(fa="⚠️ کدپستی باید ۱۰ رقم باشد. مثال: <code>1234567890</code>")
    return t


def clean_field(raw: str, label: str, lo: int, hi: int) -> str:
    v = _line(raw)
    if not lo <= len(v) <= hi:
        raise InvalidInput(fa=f"⚠️ {label} باید بین {fa_num(lo)} تا {fa_num(hi)} حرف باشد.")
    return v


def clean_address_text(raw: str) -> str:
    v = _CONTROL.sub(" ", raw.replace("\r\n", "\n").replace("\r", "\n")).strip()
    v = re.sub(r"[ \t]+", " ", re.sub(r"\n{2,}", "\n", v))
    if not 10 <= len(v) <= 400:
        raise InvalidInput(fa=f"⚠️ آدرس باید بین {fa_num(10)} تا {fa_num(400)} حرف باشد.")
    return v


@dataclass(frozen=True, slots=True)
class AddressData:
    recipient_name: str
    phone: str
    province: str
    city: str
    address: str
    postal_code: str

    @classmethod
    def parse(cls, *, name: str, phone: str, province: str, city: str, address: str, postal: str) -> "AddressData":
        return cls(
            clean_field(name, "نام گیرنده", 3, 100), normalize_phone(phone),
            clean_field(province, "استان", 2, 50), clean_field(city, "شهر", 2, 50),
            clean_address_text(address), normalize_postal(postal),
        )


# ============================================================================ addresses


class AddressService:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def list(self, user_id: int) -> list[UserAddress]:
        rows = await self._s.scalars(
            select(UserAddress).where(UserAddress.user_id == user_id)
            .order_by(UserAddress.is_default.desc(), UserAddress.id)
        )
        return list(rows.all())

    async def get(self, user_id: int, address_id: int) -> UserAddress:
        """Only the owner's own address; anyone else's id looks like 'not found'."""
        addr = await self._s.scalar(
            select(UserAddress).where(UserAddress.id == address_id, UserAddress.user_id == user_id)
            .execution_options(populate_existing=True)
        )
        if addr is None:
            raise NotFound("address", fa="⚠️ این آدرس پیدا نشد.")
        return addr

    async def _lock_user(self, user_id: int) -> None:
        # Serialises address changes of one user (limit check, default switch).
        await self._s.execute(select(User.id).where(User.id == user_id).with_for_update())

    async def add(self, user_id: int, data: AddressData) -> UserAddress:
        await self._lock_user(user_id)
        count = await self._s.scalar(
            select(func.count()).select_from(UserAddress).where(UserAddress.user_id == user_id)
        )
        if (count or 0) >= MAX_ADDRESSES_PER_USER:
            raise LimitReached(fa=f"⚠️ حداکثر {fa_num(MAX_ADDRESSES_PER_USER)} آدرس می‌توانی ذخیره کنی. یکی را حذف کن.")
        addr = UserAddress(
            user_id=user_id, recipient_name=data.recipient_name, phone=data.phone,
            province=data.province, city=data.city, address=data.address,
            postal_code=data.postal_code, is_default=not count,
        )
        self._s.add(addr)
        await self._s.flush()
        return addr

    async def set_default(self, user_id: int, address_id: int) -> UserAddress:
        await self._lock_user(user_id)
        addr = await self.get(user_id, address_id)
        if not addr.is_default:
            await self._s.execute(
                update(UserAddress).where(UserAddress.user_id == user_id, UserAddress.is_default).values(is_default=False)
            )
            addr.is_default = True
            await self._s.flush()
        return addr

    async def delete(self, user_id: int, address_id: int) -> None:
        """Idempotent. If the default is deleted the oldest remaining address becomes default."""
        await self._lock_user(user_id)
        addr = await self._s.scalar(
            select(UserAddress).where(UserAddress.id == address_id, UserAddress.user_id == user_id)
        )
        if addr is None:
            return
        was_default = addr.is_default
        await self._s.execute(delete(UserAddress).where(UserAddress.id == address_id))
        if was_default:
            nxt = await self._s.scalar(
                select(UserAddress.id).where(UserAddress.user_id == user_id).order_by(UserAddress.id).limit(1)
            )
            if nxt:
                await self._s.execute(update(UserAddress).where(UserAddress.id == nxt).values(is_default=True))


# ============================================================================ shipping


def fee_for(method: ShippingMethod, subtotal: int) -> int:
    """Shipping fee for an order subtotal (free above the method's threshold)."""
    if method.free_above is not None and subtotal >= method.free_above:
        return 0
    return method.fee


class ShippingService:
    def __init__(self, session: AsyncSession, rbac: RbacService | None = None) -> None:
        self._s = session
        self._rbac = rbac

    # ---------------- customer reads
    async def active(self) -> list[ShippingMethod]:
        rows = await self._s.scalars(
            select(ShippingMethod).where(ShippingMethod.is_active.is_(True))
            .order_by(ShippingMethod.sort_order, ShippingMethod.id)
        )
        return list(rows.all())

    async def get_active(self, method_id: int, *, lock_share: bool = False) -> ShippingMethod:
        stmt = select(ShippingMethod).where(ShippingMethod.id == method_id, ShippingMethod.is_active.is_(True))
        if lock_share:  # held until the order transaction ends: the fee cannot change under it
            stmt = stmt.with_for_update(read=True)
        m = await self._s.scalar(stmt.execution_options(populate_existing=True))
        if m is None:
            raise NotFound("method", fa="⚠️ این روش ارسال دیگر فعال نیست؛ روش دیگری انتخاب کن.")
        return m

    # ---------------- owner/admin
    async def all(self) -> list[ShippingMethod]:
        rows = await self._s.scalars(select(ShippingMethod).order_by(ShippingMethod.sort_order, ShippingMethod.id))
        return list(rows.all())

    async def get(self, method_id: int, *, lock: bool = False) -> ShippingMethod:
        stmt = select(ShippingMethod).where(ShippingMethod.id == method_id)
        if lock:
            stmt = stmt.with_for_update()
        m = await self._s.scalar(stmt.execution_options(populate_existing=True))
        if m is None:
            raise NotFound("method", fa="⚠️ روش ارسال پیدا نشد.")
        return m

    async def _need(self, actor_id: int) -> None:
        assert self._rbac is not None
        await self._rbac.require(actor_id, Permission.STORE_SETTINGS)

    @staticmethod
    def _fee(value: int) -> int:
        if not 0 <= value <= MAX_FEE:
            raise InvalidInput(fa=f"⚠️ هزینه باید بین ۰ و {format_price(MAX_FEE)} باشد.")
        return value

    @staticmethod
    def _name(value: str) -> str:
        v = _line(value)
        if not 2 <= len(v) <= 60:
            raise InvalidInput(fa="⚠️ نام روش ارسال باید ۲ تا ۶۰ حرف باشد.")
        return v

    async def _assert_name_free(self, name: str, exclude_id: int | None = None) -> None:
        stmt = select(ShippingMethod.id).where(func.lower(ShippingMethod.name) == name.lower())
        if exclude_id:
            stmt = stmt.where(ShippingMethod.id != exclude_id)
        if await self._s.scalar(stmt):
            raise Conflict("dup", fa="⚠️ روشی با این نام وجود دارد.")

    async def create(
        self, actor_id: int, *, name: str, fee: int, icon: str = "📦", description: str | None = None,
        requires_address: bool = True, free_above: int | None = None,
    ) -> ShippingMethod:
        await self._need(actor_id)
        name, fee = self._name(name), self._fee(fee)
        if free_above is not None and not 0 < free_above <= 10_000_000_000:
            raise InvalidInput(fa="⚠️ سقف ارسال رایگان معتبر نیست.")
        icon = icon.strip()
        if not icon or len(icon) > 8 or any(c.isalnum() or c.isspace() or c in "<>&\"'" for c in icon):
            raise InvalidInput(fa="⚠️ فقط یک ایموجی بفرست؛ مثلاً 🚚")
        await self._assert_name_free(name)
        count = await self._s.scalar(select(func.count()).select_from(ShippingMethod))
        if (count or 0) >= MAX_SHIPPING_METHODS:
            raise LimitReached(fa=f"⚠️ حداکثر {fa_num(MAX_SHIPPING_METHODS)} روش ارسال.")
        order = (await self._s.scalar(select(func.coalesce(func.max(ShippingMethod.sort_order), 0) + 1))) or 1
        m = ShippingMethod(
            name=name, icon=icon, fee=fee, description=_line(description)[:300] if description else None,
            requires_address=requires_address, free_above=free_above, sort_order=order,
        )
        self._s.add(m)
        try:
            await self._s.flush()
        except IntegrityError as exc:
            raise Conflict("dup", fa="⚠️ روشی با این نام وجود دارد.") from exc
        await audit.record(
            self._s, actor_id=actor_id, action="shipping.create", target_type="shipping_method",
            target_id=m.id, new={"name": name, "fee": fee},
        )
        return m

    async def update(self, actor_id: int, method_id: int, **changes) -> ShippingMethod:
        """Fields: name, fee, icon, description, free_above (None clears), requires_address."""
        await self._need(actor_id)
        m = await self.get(method_id, lock=True)
        old: dict = {}
        new: dict = {}
        for key, value in changes.items():
            if key == "name":
                value = self._name(value)
                await self._assert_name_free(value, m.id)
            elif key == "fee":
                value = self._fee(value)
            elif key == "description":
                value = _line(value)[:300] if value else None
            elif key == "free_above":
                if value is not None and not 0 < value <= 10_000_000_000:
                    raise InvalidInput(fa="⚠️ سقف ارسال رایگان معتبر نیست.")
            elif key not in ("icon", "requires_address"):
                raise ValueError(f"unknown field {key}")
            if getattr(m, key) != value:
                old[key], new[key] = getattr(m, key), value
                setattr(m, key, value)
        if new:
            try:
                await self._s.flush()
            except IntegrityError as exc:
                raise Conflict("dup", fa="⚠️ روشی با این نام وجود دارد.") from exc
            await audit.record(
                self._s, actor_id=actor_id, action="shipping.update", target_type="shipping_method",
                target_id=m.id, old=old, new=new,
            )
        return m

    async def _other_active(self, method_id: int) -> int:
        # Serialise "is another method still active?" checks: row locks on different methods do not
        # coordinate, so two admins could otherwise disable the last two methods together.
        await self._s.execute(text("SELECT pg_advisory_xact_lock(70071)"))
        return (await self._s.scalar(
            select(func.count()).select_from(ShippingMethod)
            .where(ShippingMethod.is_active.is_(True), ShippingMethod.id != method_id)
        )) or 0

    async def set_active(self, actor_id: int, method_id: int, active: bool) -> ShippingMethod:
        await self._need(actor_id)
        m = await self.get(method_id, lock=True)
        if m.is_active != active:
            if not active and not await self._other_active(m.id):
                raise Conflict("last", fa="⚠️ حداقل یک روش ارسال باید فعال بماند؛ ابتدا روش دیگری را فعال کن.")
            m.is_active = active
            await self._s.flush()
            await audit.record(
                self._s, actor_id=actor_id, action="shipping.activate" if active else "shipping.deactivate",
                target_type="shipping_method", target_id=m.id,
            )
        return m

    async def remove(self, actor_id: int, method_id: int) -> None:
        await self._need(actor_id)
        m = await self.get(method_id, lock=True)
        if m.is_active and not await self._other_active(m.id):
            raise Conflict("last", fa="⚠️ آخرین روش ارسال فعال را نمی‌شود حذف کرد.")
        name = m.name
        await self._s.delete(m)
        await self._s.flush()
        await audit.record(
            self._s, actor_id=actor_id, action="shipping.delete", target_type="shipping_method",
            target_id=method_id, old={"name": name},
        )

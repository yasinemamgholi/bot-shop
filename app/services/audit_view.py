"""Read-only audit log browsing (AUDIT_LOG_VIEW). The table itself is append-only (DB triggers); nothing here writes.

Sensitive values (card numbers, tokens, secrets, passwords) are masked before they leave the service, in the bot
screens and in the Excel export alike."""
import json
from dataclasses import dataclass
from math import ceil
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import InvalidInput, NotFound
from app.core.permissions import Permission as P
from app.db.models import AuditLog, User

PAGE_SIZE = 8

# (key, Persian label, action prefixes)
CATEGORIES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("all", "همه", ()),
    ("catalog", "📦 کاتالوگ و موجودی", ("product.", "variant.", "category.", "inventory.")),
    ("orders", "🧾 سفارش و پرداخت", ("order.", "payment.", "payment_account.", "shipping.")),
    ("coupons", "🎟 کوپن", ("coupon.",)),
    ("staff", "🛡 ادمین و نقش", ("admin.", "role.")),
    ("broadcast", "📣 پیام همگانی", ("broadcast.",)),
    ("data", "💾 ورود و خروج داده", ("import.", "data.", "report.")),
    ("settings", "⚙️ تنظیمات", ("settings.",)),
)

ACTION_FA = {
    "admin.add": "افزودن ادمین", "admin.remove": "حذف ادمین", "admin.activate": "فعال/غیرفعال‌سازی ادمین",
    "admin.role.assign": "اختصاص نقش", "admin.role.revoke": "لغو نقش", "role.create": "ساخت نقش",
    "role.delete": "حذف نقش", "role.permissions.update": "تغییر دسترسی نقش",
    "product.create": "ساخت محصول", "product.edit": "ویرایش محصول", "product.price": "تغییر قیمت",
    "product.flags": "تغییر وضعیت محصول", "product.archive": "بایگانی محصول", "product.restore": "بازگردانی محصول",
    "product.move": "انتقال محصول", "product.image.add": "افزودن عکس", "product.image.remove": "حذف عکس",
    "variant.add": "افزودن مدل", "variant.price": "قیمت مدل", "variant.activate": "فعال/غیرفعال‌سازی مدل",
    "category.create": "ساخت دسته", "category.rename": "تغییر نام دسته", "category.delete": "حذف دسته",
    "category.activate": "فعال‌سازی دسته", "category.deactivate": "غیرفعال‌سازی دسته",
    "inventory.adjust": "تغییر موجودی", "inventory.threshold": "آستانهٔ کمبود",
    "order.cancel": "لغو سفارش", "payment.approve": "تأیید پرداخت", "payment.reject": "رد پرداخت",
    "payment_account.create": "افزودن کارت", "payment_account.update": "ویرایش کارت", "payment_account.delete": "حذف کارت",
    "shipping.create": "ساخت روش ارسال", "shipping.update": "ویرایش روش ارسال", "shipping.delete": "حذف روش ارسال",
    "shipping.activate": "فعال/غیرفعال‌سازی ارسال", "coupon.create": "ساخت کوپن", "coupon.delete": "حذف کوپن",
    "coupon.activate": "فعال/غیرفعال‌سازی کوپن", "broadcast.create": "شروع پیام همگانی", "broadcast.cancel": "لغو پیام همگانی",
    "report.export": "خروجی گزارش فروش", "data.export": "خروجی داده", "import.categories": "ورود دسته‌ها",
    "import.products": "ورود محصولات", "import.stock": "ورود موجودی", "import.prices": "ورود قیمت‌ها",
    "settings.update": "تغییر تنظیم", "settings.reset": "بازگشت تنظیم به پیش‌فرض",
}
_SENSITIVE = ("card", "token", "secret", "password", "pass", "code")  # "code" also covers coupon and tracking codes


def action_fa(action: str) -> str:
    if action in ACTION_FA:
        return ACTION_FA[action]
    if action.startswith("order."):  # order.<new status>
        return "تغییر وضعیت سفارش: " + action.split(".", 1)[1]
    return action


def category_index(key: str) -> int:
    return next(i for i, c in enumerate(CATEGORIES) if c[0] == key)


def mask_value(value: Any) -> Any:
    """Recursively mask values whose key looks sensitive: keep only the last 4 characters."""
    if isinstance(value, dict):
        return {k: (_mask_text(v) if any(s in str(k).lower() for s in _SENSITIVE) else mask_value(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [mask_value(v) for v in value]
    return value


def _mask_text(value: Any) -> str:
    text = str(value)
    return "••••" + text[-4:] if len(text) > 4 else "••••"


def dumps(value: Any) -> str:
    return "" if value is None else json.dumps(mask_value(value), ensure_ascii=False, sort_keys=True)


@dataclass(frozen=True)
class AuditEntry:
    row: AuditLog
    actor_name: str


@dataclass(frozen=True)
class AuditPage:
    items: list[AuditEntry]
    page: int
    pages: int
    total: int


class AuditViewService:
    def __init__(self, session: AsyncSession, rbac) -> None:
        self._s, self._rbac = session, rbac

    async def _need(self, actor_id: int) -> None:
        await self._rbac.require(actor_id, P.AUDIT_LOG_VIEW)

    @staticmethod
    def _filters(cat: int, user: int) -> list:
        if not 0 <= cat < len(CATEGORIES):
            raise InvalidInput(fa="⚠️ دستهٔ لاگ نامعتبر است.")
        conds = []
        prefixes = CATEGORIES[cat][2]
        if prefixes:
            conds.append(or_(*[AuditLog.action.startswith(p, autoescape=True) for p in prefixes]))
        if user:
            conds.append(AuditLog.actor_id == user)
        return conds

    async def _names(self, ids: set[int]) -> dict[int, str]:
        if not ids:
            return {}
        rows = (await self._s.execute(select(User.telegram_id, User.full_name, User.first_name, User.username)
                                      .where(User.telegram_id.in_(ids)))).all()
        return {tid: (full or first or (f"@{un}" if un else "")) for tid, full, first, un in rows}

    async def list(self, actor_id: int, *, cat: int = 0, user: int = 0, page: int = 1) -> AuditPage:
        await self._need(actor_id)
        conds = self._filters(cat, user)
        total = await self._s.scalar(select(func.count()).select_from(AuditLog).where(*conds)) or 0
        pages = max(1, ceil(total / PAGE_SIZE))
        page = min(max(page, 1), pages)
        rows = (await self._s.scalars(select(AuditLog).where(*conds).order_by(AuditLog.id.desc())
                                      .limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE))).all()
        names = await self._names({r.actor_id for r in rows})
        return AuditPage([AuditEntry(r, names.get(r.actor_id, "")) for r in rows], page, pages, total)

    async def get(self, actor_id: int, entry_id: int) -> AuditEntry:
        await self._need(actor_id)
        row = await self._s.get(AuditLog, entry_id)
        if row is None:
            raise NotFound("audit entry", fa="⚠️ رکورد پیدا نشد.")
        return AuditEntry(row, (await self._names({row.actor_id})).get(row.actor_id, ""))

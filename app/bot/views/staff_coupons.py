"""Staff coupon screens (pure rendering)."""
from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot.callbacks import AdmCoupon, AdmNav
from app.core.permissions import Permission as P
from app.services.coupons import CouponPage
from app.db.models import Coupon
from app.utils.formatters import SEPARATOR, esc, fa_num, format_price
from app.utils.message_manager import Screen

STEPS = {  # state name -> (title, prompt, optional)
    "code": ("کد تخفیف", "کد را بنویس: ۳ تا ۲۰ حرف انگلیسی یا عدد (مثلاً <code>NOROUZ</code>):", False),
    "value": ("مقدار تخفیف", "", False),
    "cap": ("سقف تخفیف", "حداکثر مبلغ تخفیف به تومان (برای بدون سقف <code>0</code>):", True),
    "minimum": ("حداقل خرید", "حداقل مبلغ کالاها برای استفاده از کد، به تومان (<code>0</code> = بدون شرط):", True),
    "limit": ("سقف کل استفاده", "کد در مجموع چند بار قابل استفاده باشد؟ (<code>0</code> = نامحدود):", True),
    "per_user": ("سقف برای هر مشتری", "هر مشتری حداکثر چند بار؟ (مثلاً <code>1</code>):", False),
    "days": ("اعتبار (روز)", "تا چند روز معتبر باشد؟ (<code>0</code> = بدون انقضا):", True),
}
ORDER = list(STEPS)


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _home() -> InlineKeyboardButton:
    return _b("‹ پنل مدیریت", AdmNav(to="home").pack())


def describe(c: Coupon) -> str:
    base = f"{fa_num(c.value)}٪" if c.kind == "percent" else format_price(c.value)
    return base + (f" (سقف {format_price(c.max_discount)})" if c.kind == "percent" and c.max_discount else "")


def coupon_list(page: CouponPage, can_manage: bool) -> Screen:
    lines = [f"🎟 <b>کدهای تخفیف</b>\n{SEPARATOR}", f"{fa_num(page.total)} کد · صفحه {fa_num(page.page)} از {fa_num(page.pages)}"]
    kb = InlineKeyboardBuilder()
    for c in page.items:
        lines.append(f"{'🟢' if c.is_active else '⚪️'} <code>{esc(c.code)}</code> · {describe(c)}")
        kb.row(_b(f"{'🟢' if c.is_active else '⚪️'} {c.code}", AdmCoupon(a="v", id=c.id, p=page.page).pack()))
    if not page.items:
        lines.append("\nهنوز کدی ساخته نشده است.")
    if page.pages > 1:
        kb.row(
            _b("‹ قبلی", AdmCoupon(a="o", p=page.page - 1).pack()) if page.page > 1 else _b("·", AdmNav(to="noop").pack()),
            _b("بعدی ›", AdmCoupon(a="o", p=page.page + 1).pack()) if page.page < page.pages else _b("·", AdmNav(to="noop").pack()),
        )
    if can_manage:
        kb.row(_b("➕ کد جدید", AdmCoupon(a="new").pack()))
    kb.row(_home())
    return Screen("\n".join(lines), kb.as_markup())


def coupon_card(c: Coupon, used: int, can_manage: bool, page: int, notice: str | None = None) -> Screen:
    lines = [
        f"🎟 <b><code>{esc(c.code)}</code></b>\n{SEPARATOR}",
        f"وضعیت: {'🟢 فعال' if c.is_active else '⚪️ غیرفعال'}",
        f"تخفیف: <b>{describe(c)}</b> (روی مبلغ کالاها؛ ارسال شامل نمی‌شود)",
        f"حداقل خرید: {format_price(c.min_subtotal) if c.min_subtotal else 'ندارد'}",
        f"استفاده: {fa_num(used)}" + (f" از {fa_num(c.usage_limit)}" if c.usage_limit else " (نامحدود)"),
        f"سقف هر مشتری: {fa_num(c.per_user_limit)} بار",
        "انقضا: " + (fa_num(c.expires_at.strftime("%Y-%m-%d %H:%M")) + " UTC" if c.expires_at else "ندارد"),
    ]
    if notice:
        lines += ["", notice]
    kb = InlineKeyboardBuilder()
    if can_manage:
        kb.row(_b("⛔️ غیرفعال کن" if c.is_active else "✅ فعال کن", AdmCoupon(a="tg", id=c.id, p=page).pack()),
               _b("🗑 حذف", AdmCoupon(a="dl", id=c.id, p=page).pack()))
    kb.row(_b("‹ کدها", AdmCoupon(a="o", p=page).pack()), _home())
    return Screen("\n".join(lines), kb.as_markup())


def ask_step(name: str, kind: str, error: str | None = None) -> Screen:
    i = ORDER.index(name)
    title, prompt, _opt = STEPS[name]
    if name == "value":
        prompt = "درصد تخفیف را بنویس (۱ تا ۱۰۰):" if kind == "percent" else "مبلغ تخفیف را به تومان بنویس:"
    kb = InlineKeyboardBuilder()
    kb.row(_b("✖️ انصراف", AdmCoupon(a="o").pack()))
    err = f"{error}\n\n" if error else ""
    return Screen(f"➕ <b>کد جدید</b> — مرحلهٔ {fa_num(i + 1)} از {fa_num(len(ORDER) + 1)}\n{SEPARATOR}\n{err}<b>{title}</b>\n{prompt}", kb.as_markup())


def ask_kind(code: str) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("٪ درصدی", AdmCoupon(a="k", id=0).pack()), _b("💵 مبلغ ثابت", AdmCoupon(a="k", id=1).pack()))
    kb.row(_b("✖️ انصراف", AdmCoupon(a="o").pack()))
    return Screen(f"➕ <b>کد جدید</b> · <code>{esc(code)}</code>\n{SEPARATOR}\nنوع تخفیف را انتخاب کن:", kb.as_markup())


def confirm_delete(c: Coupon, page: int) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("🗑 بله، حذف شود", AdmCoupon(a="dly", id=c.id, p=page).pack()), _b("✖️ انصراف", AdmCoupon(a="v", id=c.id, p=page).pack()))
    return Screen(f"🗑 <b>حذف کد</b>\n{SEPARATOR}\n<code>{esc(c.code)}</code> حذف شود؟ (کدی که استفاده شده فقط غیرفعال می‌شود.)", kb.as_markup())

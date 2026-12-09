"""Checkout screens (pure rendering). Same design language as cart and catalog."""
from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot.callbacks import CartCb, CoCb, Nav
from app.db.models import ShippingMethod, UserAddress
from app.services.checkout import Quote
from app.services.shipping import fee_for
from app.utils.formatters import SEPARATOR, esc, fa_num, format_price, truncate
from app.utils.message_manager import Screen

NOOP = Nav(to="noop").pack()
STEPS = ("ارسال", "آدرس", "تأیید")


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _progress(step: int, total: int = 3) -> str:
    names = STEPS if total == 3 else ("ارسال", "تأیید")
    return " ‹ ".join(f"<b>{n}</b>" if i == step else n for i, n in enumerate(names))


def _title(step: int, total: int = 3) -> str:
    return f"🧾 <b>تکمیل خرید</b>\n{_progress(step, total)}\n{SEPARATOR}\n"


def method_fee_text(m: ShippingMethod, subtotal: int) -> str:
    fee = fee_for(m, subtotal)
    if fee == 0:
        return "رایگان 🎉"
    return format_price(fee)


def choose_shipping(methods: list[ShippingMethod], subtotal: int, selected: int = 0, revision: int = 0) -> Screen:
    lines = [_title(0) + "<b>روش ارسال را انتخاب کن:</b>", ""]
    kb = InlineKeyboardBuilder()
    for m in methods:
        mark = "✅ " if m.id == selected else ""
        lines.append(f"{esc(m.icon)} <b>{esc(m.name)}</b> — {method_fee_text(m, subtotal)}")
        if m.description:
            lines.append(f"    <i>{esc(truncate(m.description, 90))}</i>")
        if m.free_above and fee_for(m, subtotal) > 0:
            lines.append(f"    🎁 ارسال رایگان برای خرید بالای {format_price(m.free_above)}")
        kb.row(_b(f"{mark}{m.icon} {truncate(m.name, 24)} · {method_fee_text(m, subtotal)}", CoCb(a="sm", id=m.id, r=revision).pack()))
    kb.row(_b("‹ بازگشت به سبد", CartCb(a="v").pack()))
    return Screen("\n".join(lines), kb.as_markup())


def choose_address(addresses: list[UserAddress], selected: int = 0, can_add: bool = True) -> Screen:
    lines = [_title(1) + "<b>آدرس تحویل را انتخاب کن:</b>", ""]
    kb = InlineKeyboardBuilder()
    for a in addresses:
        star = "⭐ " if a.is_default else ""
        mark = "✅ " if a.id == selected else ""
        lines.append(f"{star}<b>{esc(a.recipient_name)}</b> · {esc(a.city)}\n    {esc(truncate(a.address, 80))}")
        kb.row(
            _b(f"{mark}{truncate(a.recipient_name, 14)} · {truncate(a.city, 12)}", CoCb(a="ad", id=a.id).pack()),
            _b("🗑", CoCb(a="ar", id=a.id).pack()),
        )
    if not addresses:
        lines.append("هنوز آدرسی ذخیره نکرده‌ای.")
    if can_add:
        kb.row(_b("➕ آدرس جدید", CoCb(a="an").pack()))
    kb.row(_b("‹ مرحلهٔ قبل", CoCb(a="bk").pack()))
    return Screen("\n".join(lines), kb.as_markup())


def ask_address_field(step: int, title: str, prompt: str, error: str | None = None) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("✖️ انصراف", CoCb(a="ca").pack()))
    err = f"{error}\n\n" if error else ""
    return Screen(
        f"📍 <b>آدرس جدید</b> — مرحلهٔ {fa_num(step)} از ۶\n{SEPARATOR}\n{err}<b>{title}</b>\n{prompt}", kb.as_markup()
    )


def summary(q: Quote, with_address: bool, notice: str | None = None) -> Screen:
    steps = 3 if with_address else 2
    lines = [_title(steps - 1, steps) + "<b>مرور نهایی سفارش</b>", ""]
    for l in q.cart.lines:
        title = f" · {esc(truncate(l.variant_title, 20))}" if l.variant_title else ""
        lines.append(f"▫️ {esc(truncate(l.name, 40))}{title}\n    {fa_num(l.quantity)} × {format_price(l.unit_price)} = {format_price(l.line_total)}")
    lines += [SEPARATOR, f"🛍 جمع کالاها: {format_price(q.subtotal)}", f"{esc(q.method.icon)} {esc(q.method.name)}: {method_fee_text(q.method, q.subtotal)}"]
    if q.address:
        a = q.address
        lines += ["", f"📍 <b>{esc(a.recipient_name)}</b> · {fa_num(a.phone)}", f"    {esc(a.province)}، {esc(a.city)}", f"    {esc(truncate(a.address, 120))}", f"    کدپستی: {fa_num(a.postal_code)}"]
    elif not q.method.requires_address:
        lines += ["", "🏬 تحویل حضوری؛ آدرس لازم نیست."]
    if q.coupon is not None:
        lines += [f"🎟 کد تخفیف <code>{esc(q.coupon.code)}</code>: −{format_price(q.discount)}"]
    lines += [SEPARATOR, f"💰 <b>مبلغ قابل پرداخت: {format_price(q.total)}</b>"]
    if notice:
        lines += ["", notice]
    kb = InlineKeyboardBuilder()
    kb.row(_b("✅ تأیید و ادامه به پرداخت", CoCb(a="pay", r=q.cart.revision).pack()))
    if q.coupon is not None:
        kb.row(_b("🎟 تغییر کد", CoCb(a="cp").pack()), _b("✖️ حذف کد", CoCb(a="cx").pack()))
    else:
        kb.row(_b("🎟 کد تخفیف دارم", CoCb(a="cp").pack()))
    kb.row(_b("‹ مرحلهٔ قبل", CoCb(a="bs").pack()), _b("🛒 سبد", CartCb(a="v").pack()))
    return Screen("\n".join(lines), kb.as_markup())


def ask_coupon(error: str | None = None) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("✖️ انصراف", CoCb(a="cc").pack()))
    err = f"{error}\n\n" if error else ""
    return Screen(f"🎟 <b>کد تخفیف</b>\n{SEPARATOR}\n{err}کد را بفرست (مثلاً <code>NOROUZ</code>):", kb.as_markup())


def confirm_delete_address(a: UserAddress) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("🗑 بله، حذف شود", CoCb(a="ary", id=a.id).pack()), _b("✖️ انصراف", CoCb(a="ad", id=0).pack()))
    return Screen(f"🗑 <b>حذف آدرس</b>\n{SEPARATOR}\n«{esc(truncate(a.address, 100))}» حذف شود؟", kb.as_markup())


def stale() -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("🛒 رفتن به سبد", CartCb(a="v").pack()))
    return Screen(f"⌛️ <b>این مرحله منقضی شده</b>\n{SEPARATOR}\nلطفاً از سبد خرید دوباره شروع کن.", kb.as_markup())


def payment_soon(q: Quote) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("‹ بازگشت", CoCb(a="bk").pack()))
    return Screen(
        f"✅ <b>همه‌چیز آماده است</b>\n{SEPARATOR}\n💰 مبلغ: <b>{format_price(q.total)}</b>\n\n"
        "ثبت سفارش و پرداخت در مرحلهٔ بعد فعال می‌شود. سبد و آدرس شما حفظ می‌شود.",
        kb.as_markup(),
    )

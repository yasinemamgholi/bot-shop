"""Cart screens (pure rendering). Same design language as the catalog: bold title, separator,
Persian digits, one navigation row. One line per item with its own control row."""
from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot.callbacks import CartCb, Nav
from app.services.cart import CartLine, CartView, LineStatus
from app.utils.formatters import SEPARATOR, esc, fa_num, format_price, truncate
from app.utils.message_manager import Screen

NOOP = Nav(to="noop").pack()
TEXT_LIMIT = 4096


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _name(line: CartLine) -> str:
    title = f" · {esc(truncate(line.variant_title, 30))}" if line.variant_title else ""
    return f"<b>{esc(truncate(line.name, 50))}</b>{title}"


def _line_text(i: int, line: CartLine) -> str:
    head = f"{fa_num(i)}. {_name(line)}"
    if line.status is LineStatus.UNAVAILABLE:
        return f"{head}\n    ⛔️ دیگر قابل خرید نیست"
    if line.status is LineStatus.OUT_OF_STOCK:
        return f"{head}\n    🔴 ناموجود شد"
    price = (
        f"💱 <s>{format_price(line.unit_price_seen)}</s> ← <b>{format_price(line.unit_price)}</b>"
        if line.price_changed
        else format_price(line.unit_price)
    )
    body = f"    {fa_num(line.quantity)} × {price} = <b>{format_price(line.line_total)}</b>"
    if line.status is LineStatus.INSUFFICIENT:
        body += f"\n    🟡 فقط {fa_num(line.available)} عدد موجود است"
    return f"{head}\n{body}"


def empty() -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("🛍 رفتن به فروشگاه", Nav(to="home").pack()))
    return Screen(
        f"🛒 <b>سبد خرید</b>\n{SEPARATOR}\nسبد خرید شما خالی است.\nاز فروشگاه کالا اضافه کن 👇",
        kb.as_markup(),
    )


def cart(view: CartView, notice: str | None = None) -> Screen:
    if view.is_empty:
        screen = empty()
        if notice:
            return Screen(f"{notice}\n\n{screen.text}", screen.keyboard)
        return screen

    lines = [f"🛒 <b>سبد خرید</b>\n{SEPARATOR}"]
    for i, line in enumerate(view.lines, 1):
        lines.append(_line_text(i, line))
    lines += [
        SEPARATOR,
        f"📦 تعداد کل: <b>{fa_num(view.total_quantity)}</b> عدد",
        f"💰 مبلغ قابل پرداخت: <b>{format_price(view.subtotal)}</b>",
    ]
    if view.has_price_changes:
        lines.append("\n💱 قیمت بعضی کالاها تغییر کرده؛ برای ادامه باید قیمت جدید را بپذیری.")
    if view.has_problems:
        lines.append("\n⚠️ بعضی کالاها مشکل دارند؛ «اصلاح خودکار» را بزن.")
    if notice:
        lines.append(f"\n{notice}")
    text = "\n".join(lines)
    if len(text) > TEXT_LIMIT:  # 20 long lines still fit; this is a safety net, not an expected path
        text = text[: TEXT_LIMIT - 20].rsplit("\n", 1)[0] + "\n…"

    kb = InlineKeyboardBuilder()
    for i, line in enumerate(view.lines, 1):
        cap = view.quantity_cap(line)
        minus = _b("➖", CartCb(a="set", v=line.variant_id, q=line.quantity - 1).pack()) if line.status is not LineStatus.UNAVAILABLE else _b("·", NOOP)
        plus = (
            _b("➕", CartCb(a="set", v=line.variant_id, q=line.quantity + 1).pack())
            if line.quantity < cap
            else _b("·", NOOP)
        )
        label = f"{fa_num(i)}" if line.status is LineStatus.OK else f"{fa_num(i)} ⚠️"
        kb.row(
            _b(label, NOOP),
            minus,
            _b(fa_num(line.quantity), NOOP),
            plus,
            _b("🗑", CartCb(a="rm", v=line.variant_id).pack()),
        )
    if view.has_price_changes:
        kb.row(_b("💱 قیمت‌های جدید را می‌پذیرم", CartCb(a="ok", r=view.revision).pack()))
    if view.has_problems:
        kb.row(_b("🧹 اصلاح خودکار سبد", CartCb(a="fx").pack()))
    if view.can_checkout:
        kb.row(_b("✅ ادامه و ثبت سفارش", CartCb(a="go", r=view.revision).pack()))
    kb.row(_b("🗑 خالی کردن سبد", CartCb(a="clr").pack()), _b("🛍 ادامه خرید", Nav(to="home").pack()))
    return Screen(text, kb.as_markup())


def confirm_clear(count: int) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("🗑 بله، خالی شود", CartCb(a="clry").pack()), _b("✖️ انصراف", CartCb(a="v").pack()))
    return Screen(
        f"🗑 <b>خالی کردن سبد</b>\n{SEPARATOR}\nهمهٔ {fa_num(count)} کالای سبد حذف شود؟", kb.as_markup()
    )


def checkout_soon(view: CartView) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("‹ بازگشت به سبد", CartCb(a="v").pack()))
    return Screen(
        f"✅ <b>سبد شما آماده است</b>\n{SEPARATOR}\n"
        f"💰 مبلغ: <b>{format_price(view.subtotal)}</b>\n\n"
        "مرحلهٔ ثبت سفارش (آدرس، ارسال و پرداخت) به‌زودی فعال می‌شود. سبد شما حفظ می‌شود.",
        kb.as_markup(),
    )


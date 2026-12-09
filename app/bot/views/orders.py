"""Customer order screens: payment instructions, order card, list."""
from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot.callbacks import OrdCb
from app.db.models import Order, OrderStatus, Payment
from app.utils.formatters import SEPARATOR, esc, fa_num, format_price
from app.utils.message_manager import Screen

STATUS_FA = {
    "pending_payment": "⏳ در انتظار پرداخت",
    "awaiting_review": "🔎 در انتظار بررسی رسید",
    "paid": "✅ پرداخت تأیید شد",
    "processing": "🛠 در حال آماده‌سازی",
    "shipped": "🚚 ارسال شد",
    "delivered": "📦 تحویل شد",
    "cancelled": "❌ لغو شد",
    "expired": "⌛️ منقضی شد",
}


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _fmt_cards(payment: Payment) -> list[str]:
    out = []
    for c in payment.instructions:
        card = fa_num(" ".join(c["card"][i:i + 4] for i in range(0, 16, 4)))
        out.append(f"🏦 {esc(c['bank'])}\n💳 <code>{card}</code>\n👤 {esc(c['holder'])}")
    return out


def order_card(order: Order, payment: Payment, notice: str | None = None, tz=None) -> Screen:
    lines = [f"🧾 <b>سفارش {fa_num(order.number)}</b>\n{SEPARATOR}",
             f"وضعیت: {STATUS_FA.get(order.status, order.status)}",
             f"💰 مبلغ: <b>{format_price(payment.amount)}</b>"]
    if order.discount:
        lines.append(f"🎟 تخفیف ({esc(order.coupon_code or '')}): −{format_price(order.discount)}")
    kb = InlineKeyboardBuilder()
    if order.status == OrderStatus.PENDING_PAYMENT.value:
        lines += ["", "پرداخت را کارت‌به‌کارت به یکی از کارت‌های زیر انجام بده، سپس عکس رسید را بفرست:", ""]
        lines += [x + "\n" for x in _fmt_cards(payment)]
        local = order.expires_at.astimezone(tz) if tz else order.expires_at
        lines.append(f"⏱ مهلت پرداخت تا <b>{fa_num(local.strftime('%H:%M'))}</b>")
        kb.row(_b("📤 ارسال رسید پرداخت", OrdCb(a="rc", n=order.number).pack()))
        kb.row(_b("❌ لغو سفارش", OrdCb(a="x", n=order.number).pack()))
    elif order.status == OrderStatus.AWAITING_REVIEW.value:
        lines += ["", "رسید شما ثبت شد و پس از بررسی ادمین نتیجه اعلام می‌شود. ارسال رسید به‌تنهایی تأیید پرداخت نیست."]
    if notice:
        lines += ["", notice]
    kb.row(_b("📦 سفارش‌های من", OrdCb(a="l").pack()))
    return Screen("\n".join(lines), kb.as_markup())


def ask_receipt(order_number: int) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("✖️ انصراف", OrdCb(a="v", n=order_number).pack()))
    return Screen(f"📤 <b>رسید سفارش {fa_num(order_number)}</b>\n{SEPARATOR}\nعکس رسید پرداخت را همین‌جا بفرست.", kb.as_markup())


def confirm_cancel(order_number: int) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("❌ بله، لغو شود", OrdCb(a="xy", n=order_number).pack()), _b("‹ بازگشت", OrdCb(a="v", n=order_number).pack()))
    return Screen(f"❌ <b>لغو سفارش {fa_num(order_number)}</b>\n{SEPARATOR}\nموجودی آزاد می‌شود. مطمئنی؟", kb.as_markup())


def order_list(orders: list[Order]) -> Screen:
    kb = InlineKeyboardBuilder()
    lines = [f"📦 <b>سفارش‌های من</b>\n{SEPARATOR}"]
    if not orders:
        lines.append("هنوز سفارشی ثبت نکرده‌ای.")
    for o in orders:
        kb.row(_b(f"{fa_num(o.number)} · {STATUS_FA.get(o.status, o.status)}", OrdCb(a="v", n=o.number).pack()))
    return Screen("\n".join(lines), kb.as_markup() if orders else None)

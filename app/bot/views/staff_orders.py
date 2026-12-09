"""Staff order screens (pure rendering): list with status filter, order card, receipt actions."""
from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot.callbacks import AdmNav, AdmOrd
from app.bot.views.orders import STATUS_FA
from app.core.permissions import Permission as P
from app.services.order_admin import OrderDetail, OrderPage
from app.utils.formatters import SEPARATOR, esc, fa_num, format_price
from app.utils.message_manager import Screen

# Index 0 = "all"; the callback carries the index (short, tamper-proof via the whitelist).
FILTERS: tuple[str | None, ...] = (
    None, "awaiting_review", "pending_payment", "paid", "processing", "shipped", "delivered", "cancelled", "expired",
)
NEXT_STEP = {"paid": "processing", "processing": "shipped", "shipped": "delivered"}
NEXT_LABEL = {"processing": "🛠 شروع آماده‌سازی", "shipped": "🚚 ثبت ارسال", "delivered": "📦 تحویل شد"}
STATUS_INDEX = {s: i for i, s in enumerate(FILTERS) if s}


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _home() -> InlineKeyboardButton:
    return _b("‹ پنل مدیریت", AdmNav(to="home").pack())


def order_list(page: OrderPage, flt: int) -> Screen:
    title = "همه" if FILTERS[flt] is None else STATUS_FA.get(FILTERS[flt], FILTERS[flt])
    lines = [f"🧾 <b>سفارش‌ها</b> · {title}\n{SEPARATOR}", f"{fa_num(page.total)} سفارش · صفحه {fa_num(page.page)} از {fa_num(page.pages)}"]
    kb = InlineKeyboardBuilder()
    for o in page.items:
        # Telegram cuts long button text with "…": the status goes on its own line of the message
        # and the button keeps only the number and price.
        lines.append(f"{fa_num(o.number)} · {STATUS_FA.get(o.status, o.status)}")
        kb.row(_b(f"🧾 {fa_num(o.number)} · {format_price(o.total)}",
                  AdmOrd(a="v", n=o.number, s=flt, p=page.page).pack()))
    if page.pages > 1:
        kb.row(
            _b("‹ قبلی", AdmOrd(a="l", s=flt, p=page.page - 1).pack()) if page.page > 1 else _b("·", AdmNav(to="noop").pack()),
            _b("بعدی ›", AdmOrd(a="l", s=flt, p=page.page + 1).pack()) if page.page < page.pages else _b("·", AdmNav(to="noop").pack()),
        )
    # Full labels (never cut); two buttons per row so Telegram shows them completely.
    row = [_b("🗂 همه" if f is None else STATUS_FA[f], AdmOrd(a="l", s=i).pack())
           for i, f in enumerate(FILTERS) if i != flt]
    for j in range(0, len(row), 2):
        kb.row(*row[j:j + 2])
    kb.row(_home())
    return Screen("\n".join(lines), kb.as_markup())


def order_card(d: OrderDetail, flt: int, page: int, permissions: frozenset[P], notice: str | None = None, tz=None) -> Screen:
    o, pay = d.order, d.payment
    cust = d.customer
    name = esc(cust.full_name or cust.first_name)
    lines = [
        f"🧾 <b>سفارش {fa_num(o.number)}</b>\n{SEPARATOR}",
        f"وضعیت: {STATUS_FA.get(o.status, o.status)}",
        f"👤 {name}" + (f" · @{esc(cust.username)}" if cust.username else ""),
        "",
    ]
    for it in d.items:
        title = f" ({esc(it.variant_title)})" if it.variant_title else ""
        lines.append(f"• {esc(it.product_name)}{title} × {fa_num(it.quantity)} — {format_price(it.unit_price * it.quantity)}")
    lines += [
        "",
        f"جمع کالا: {format_price(o.subtotal)}",
        f"{o.shipping_icon} {esc(o.shipping_name)}: {format_price(o.shipping_fee)}",
        *([f"🎟 تخفیف ({esc(o.coupon_code or '')}): −{format_price(o.discount)}"] if o.discount else []),
        f"💰 <b>مبلغ کل: {format_price(o.total)}</b>",
    ]
    if o.recipient_name:
        lines += ["", f"📍 {esc(o.recipient_name)} · {esc(o.phone or '')}",
                  f"{esc(o.province or '')}، {esc(o.city or '')}، {esc(o.address or '')}",
                  f"کدپستی: {fa_num(o.postal_code or '')}"]
    if pay is not None:
        lines += ["", f"💳 پرداخت: {pay.status}"]
        if pay.reject_reason:
            lines.append(f"دلیل رد قبلی: {esc(pay.reject_reason)}")
    if o.tracking_code:
        lines.append(f"🔖 کد رهگیری: <code>{esc(o.tracking_code)}</code>")
    if notice:
        lines += ["", notice]

    kb = InlineKeyboardBuilder()
    can_verify = P.PAYMENT_VERIFY in permissions
    can_manage = P.ORDER_MANAGE in permissions
    if pay is not None and pay.receipt_file_id and (can_verify or P.PAYMENT_VIEW in permissions or P.ORDER_VIEW in permissions or can_manage):
        kb.row(_b("🖼 مشاهدهٔ رسید", AdmOrd(a="rc", n=o.number, s=flt, p=page).pack()))
    if o.status == "awaiting_review" and can_verify:
        kb.row(_b("✅ تأیید پرداخت", AdmOrd(a="ap", n=o.number, s=flt, p=page).pack()),
               _b("❌ رد رسید", AdmOrd(a="rj", n=o.number, s=flt, p=page).pack()))
    if can_manage and o.status in NEXT_STEP:
        nxt = NEXT_STEP[o.status]
        kb.row(_b(NEXT_LABEL[nxt], AdmOrd(a="sh" if nxt == "shipped" else "st", n=o.number, s=flt, p=page,
                                          t=STATUS_INDEX[nxt]).pack()))
    if can_manage and o.status in ("pending_payment", "awaiting_review", "paid", "processing"):
        kb.row(_b("🗑 لغو سفارش", AdmOrd(a="cx", n=o.number, s=flt, p=page).pack()))
    kb.row(_b("‹ فهرست سفارش‌ها", AdmOrd(a="l", s=flt, p=page).pack()), _home())
    return Screen("\n".join(lines), kb.as_markup())


def ask_text(title: str, prompt: str, back: str) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("✖️ انصراف", back))
    return Screen(f"{title}\n{SEPARATOR}\n{prompt}", kb.as_markup())


def confirm(title: str, text: str, yes_label: str, yes: str, no: str) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b(yes_label, yes), _b("✖️ انصراف", no))
    return Screen(f"{title}\n{SEPARATOR}\n{text}", kb.as_markup())


# ---------------------------------------------------------------- customer notifications

def notify_review(number: int, total: int) -> str:
    return f"🔔 رسید جدید برای سفارش <b>{fa_num(number)}</b> ({format_price(total)}) منتظر بررسی است."


def notify_approved(number: int) -> str:
    return f"✅ پرداخت سفارش <b>{fa_num(number)}</b> تأیید شد. سفارش شما در حال آماده‌سازی است."


def notify_rejected(number: int, reason: str) -> str:
    return (f"❌ رسید سفارش <b>{fa_num(number)}</b> تأیید نشد.\nدلیل: {esc(reason)}\n"
            "تا ۲۴ ساعت فرصت داری دوباره رسید صحیح را از بخش «سفارش‌های من» بفرستی.")


def notify_status(number: int, status: str, tracking: str | None = None) -> str:
    text = f"📣 وضعیت سفارش <b>{fa_num(number)}</b>: {STATUS_FA.get(status, status)}"
    if tracking:
        text += f"\n🔖 کد رهگیری: <code>{esc(tracking)}</code>"
    return text


def notify_cancelled(number: int, reason: str | None) -> str:
    return f"❌ سفارش <b>{fa_num(number)}</b> لغو شد." + (f"\nدلیل: {esc(reason)}" if reason else "")


def notify_expired(number: int) -> str:
    return f"⌛️ مهلت پرداخت سفارش <b>{fa_num(number)}</b> تمام شد و سفارش لغو گردید."

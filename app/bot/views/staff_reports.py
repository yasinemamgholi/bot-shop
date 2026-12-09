"""Dashboard and report screens (pure rendering)."""
from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot.callbacks import AdmNav, AdmOrd, AdmRep
from app.services.reports import PERIOD_FA, PERIODS, Dashboard, DailyRow, Period, ProductRow, Summary
from app.utils.formatters import SEPARATOR, esc, fa_num, format_price, truncate
from app.utils.message_manager import Screen

DEFINITION = "فروش = سفارشی که پرداختش تأیید شده و لغو/منقضی نشده؛ مبنا زمان تأیید پرداخت."


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _home() -> InlineKeyboardButton:
    return _b("‹ پنل مدیریت", AdmNav(to="home").pack())


def _line(label: str, s: Summary) -> str:
    return f"{label}: <b>{format_price(s.revenue)}</b> · {fa_num(s.orders)} سفارش"


def dashboard(d: Dashboard, can_report: bool) -> Screen:
    lines = [
        f"📊 <b>داشبورد</b>\n{SEPARATOR}",
        _line("امروز", d.today), _line("۷ روز اخیر", d.week), _line("۳۰ روز اخیر", d.month),
        "",
        f"🔎 رسید منتظر بررسی: <b>{fa_num(d.awaiting_review)}</b>",
        f"⏳ در انتظار پرداخت: {fa_num(d.pending_payment)}",
        f"🛠 پرداخت‌شده و منتظر آماده‌سازی: {fa_num(d.to_process)}",
        f"📦 در حال آماده‌سازی: {fa_num(d.processing)}",
        "", f"<i>{DEFINITION}</i>",
    ]
    kb = InlineKeyboardBuilder()
    if d.awaiting_review:
        kb.row(_b(f"🔎 بررسی رسیدها ({fa_num(d.awaiting_review)})", AdmOrd(a="l", s=1).pack()))
    kb.row(_b("🔄 به‌روزرسانی", AdmRep(a="d").pack()))
    if can_report:
        kb.row(*[_b(PERIOD_FA[k], AdmRep(a="r", p=i).pack()) for i, k in enumerate(PERIODS[:2])])
        kb.row(*[_b(PERIOD_FA[k], AdmRep(a="r", p=i + 2).pack()) for i, k in enumerate(PERIODS[2:])])
    kb.row(_home())
    return Screen("\n".join(lines), kb.as_markup())


def report(period: Period, s: Summary, products: list[ProductRow], daily: list[DailyRow], can_export: bool, tz_label: str) -> Screen:
    idx = PERIODS.index(period.key)
    lines = [
        f"📈 <b>گزارش فروش · {PERIOD_FA[period.key]}</b>\n{SEPARATOR}",
        f"💰 مبلغ فروش: <b>{format_price(s.revenue)}</b>",
        f"🧾 تعداد سفارش: {fa_num(s.orders)} · میانگین: {format_price(s.average)}",
        f"🛍 جمع کالاها: {format_price(s.goods)} · 🚚 ارسال: {format_price(s.shipping)} · 🎟 تخفیف: −{format_price(s.discount)}",
        f"👥 خریدار: {fa_num(s.buyers)} · کاربر جدید: {fa_num(s.new_users)}",
    ]
    if s.created:
        from app.bot.views.orders import STATUS_FA
        lines += ["", "<b>سفارش‌های ثبت‌شده در این بازه</b>"] + [
            f"{STATUS_FA.get(k, k)}: {fa_num(v)}" for k, v in sorted(s.created.items())]
    if products:
        lines += ["", "<b>پرفروش‌ها</b>"] + [
            f"{fa_num(i)}. {esc(truncate(r.name, 40))} — {fa_num(r.quantity)} عدد · {format_price(r.revenue)}"
            for i, r in enumerate(products[:5], start=1)]
    if daily and period.key != "all":
        lines += ["", "<b>روزانه</b>"] + [
            f"{fa_num(r.day.strftime('%m/%d'))}: {format_price(r.revenue)} ({fa_num(r.orders)})" for r in daily[-7:]]
    lines += ["", f"<i>{DEFINITION} ساعت‌ها به وقت {esc(tz_label)}.</i>"]
    kb = InlineKeyboardBuilder()
    if can_export:
        kb.row(_b("📥 خروجی اکسل", AdmRep(a="x", p=idx).pack()))
    kb.row(*[_b(("• " if i == idx else "") + PERIOD_FA[k], AdmRep(a="r", p=i).pack()) for i, k in enumerate(PERIODS[:2])])
    kb.row(*[_b(("• " if i + 2 == idx else "") + PERIOD_FA[k], AdmRep(a="r", p=i + 2).pack()) for i, k in enumerate(PERIODS[2:])])
    kb.row(_b("‹ داشبورد", AdmRep(a="d").pack()), _home())
    return Screen("\n".join(lines), kb.as_markup())

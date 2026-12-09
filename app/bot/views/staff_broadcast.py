"""Staff broadcast screens (pure rendering)."""
from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot.callbacks import AdmBc, AdmNav
from app.db.models import Broadcast
from app.services.broadcast import Progress
from app.utils.formatters import SEPARATOR, esc, fa_num, truncate
from app.utils.message_manager import Screen

AUDIENCE_FA = {"all": "همهٔ مشتری‌ها", "buyers": "فقط خریداران"}
STATUS_FA = {"sending": "📤 در حال ارسال", "done": "✅ تمام شد", "cancelled": "🛑 لغو شد"}


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _home() -> InlineKeyboardButton:
    return _b("‹ پنل مدیریت", AdmNav(to="home").pack())


def bc_list(items: list[Broadcast], page: int, pages: int, can_send: bool, running: bool) -> Screen:
    lines = [f"📣 <b>پیام‌های همگانی</b>\n{SEPARATOR}"]
    kb = InlineKeyboardBuilder()
    for b in items:
        lines.append(f"#{fa_num(b.id)} · {STATUS_FA.get(b.status, b.status)} · {AUDIENCE_FA.get(b.audience, b.audience)}")
        kb.row(_b(f"#{fa_num(b.id)} · {STATUS_FA.get(b.status, b.status)}", AdmBc(a="v", id=b.id, p=page).pack()))
    if not items:
        lines.append("هنوز پیامی ارسال نشده است.")
    if pages > 1:
        kb.row(
            _b("‹ قبلی", AdmBc(a="o", p=page - 1).pack()) if page > 1 else _b("·", AdmNav(to="noop").pack()),
            _b("بعدی ›", AdmBc(a="o", p=page + 1).pack()) if page < pages else _b("·", AdmNav(to="noop").pack()),
        )
    if can_send and not running:
        kb.row(_b("➕ پیام همگانی جدید", AdmBc(a="new").pack()))
    elif running:
        lines.append("\n⏳ یک پیام همگانی در حال ارسال است؛ تا پایان آن پیام جدیدی نمی‌توان ساخت.")
    kb.row(_home())
    return Screen("\n".join(lines), kb.as_markup())


def progress_card(p: Progress, can_send: bool, page: int, notice: str | None = None) -> Screen:
    b = p.broadcast
    lines = [
        f"📣 <b>پیام همگانی #{fa_num(b.id)}</b>\n{SEPARATOR}",
        f"وضعیت: {STATUS_FA.get(b.status, b.status)} · مخاطب: {AUDIENCE_FA.get(b.audience, b.audience)}",
        f"👥 کل: {fa_num(p.total)} · ✅ ارسال‌شده: {fa_num(p.sent)} · 🚫 بلاک‌کرده: {fa_num(p.blocked)} · "
        f"⚠️ ناموفق: {fa_num(p.failed)} · ⏳ مانده: {fa_num(p.pending)}",
        "", esc(truncate(b.text, 300)),
    ]
    if notice:
        lines += ["", notice]
    kb = InlineKeyboardBuilder()
    kb.row(_b("🔄 به‌روزرسانی", AdmBc(a="v", id=b.id, p=page).pack()))
    if can_send and b.status == "sending":
        kb.row(_b("🛑 لغو ارسال", AdmBc(a="cx", id=b.id, p=page).pack()))
    kb.row(_b("‹ فهرست", AdmBc(a="o", p=page).pack()), _home())
    return Screen("\n".join(lines), kb.as_markup())


def pick_audience(counts: dict[str, int]) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b(f"👥 همهٔ مشتری‌ها ({fa_num(counts['all'])})", AdmBc(a="au", id=0).pack()))
    kb.row(_b(f"🛍 فقط خریداران ({fa_num(counts['buyers'])})", AdmBc(a="au", id=1).pack()))
    kb.row(_b("✖️ انصراف", AdmBc(a="o").pack()))
    return Screen(f"📣 <b>پیام همگانی جدید</b>\n{SEPARATOR}\nپیام برای چه کسانی ارسال شود؟\n"
                  "(بلاک‌کرده‌ها، مسدودشده‌ها و کسانی که پیام تبلیغاتی را متوقف کرده‌اند حذف می‌شوند.)", kb.as_markup())


def ask_text(error: str | None = None) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("✖️ انصراف", AdmBc(a="dr").pack()))
    err = f"{error}\n\n" if error else ""
    return Screen(f"✍️ <b>متن پیام</b>\n{SEPARATOR}\n{err}متن پیام را بنویس (متن ساده؛ حداکثر ۳٬۵۰۰ نویسه، یا ۱٬۰۰۰ اگر عکس داشته باشد):", kb.as_markup())


def ask_photo(error: str | None = None) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("⏭ بدون عکس", AdmBc(a="np").pack()))
    kb.row(_b("✖️ انصراف", AdmBc(a="dr").pack()))
    err = f"{error}\n\n" if error else ""
    return Screen(f"🖼 <b>عکس (اختیاری)</b>\n{SEPARATOR}\n{err}یک عکس بفرست یا «بدون عکس» را بزن:", kb.as_markup())


def preview(draft: dict, audience_size: int) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("🧪 ارسال آزمایشی به خودم", AdmBc(a="ts").pack()))
    kb.row(_b(f"🚀 شروع ارسال برای {fa_num(audience_size)} نفر", AdmBc(a="go").pack()))
    kb.row(_b("✖️ انصراف", AdmBc(a="dr").pack()))
    return Screen(
        f"👁 <b>پیش‌نمایش</b>\n{SEPARATOR}\nمخاطب: <b>{AUDIENCE_FA.get(draft.get('au', 'all'))}</b> ({fa_num(audience_size)} نفر)\n"
        f"عکس: {'دارد' if draft.get('photo') else 'ندارد'}\n\n{esc(truncate(draft.get('text', ''), 600))}\n\n"
        "پیش از شروع، یک بار آزمایشی برای خودت بفرست. بعد از شروع هر نفر حداکثر یک بار پیام می‌گیرد.", kb.as_markup())


def confirm_cancel(b: Broadcast, page: int) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("🛑 بله، لغو شود", AdmBc(a="cxy", id=b.id, p=page).pack()), _b("✖️ انصراف", AdmBc(a="v", id=b.id, p=page).pack()))
    return Screen(f"🛑 <b>لغو ارسال</b>\n{SEPARATOR}\nارسال برای افراد باقی‌مانده متوقف شود؟ پیام‌هایی که رفته‌اند برنمی‌گردند.", kb.as_markup())

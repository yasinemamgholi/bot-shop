"""Screens for data import / export (pure rendering)."""
from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot.callbacks import AdmIo, AdmNav
from app.core.permissions import Permission as P
from app.services.admin.imports import COLUMNS, GUIDE, KIND_FA as IMPORT_FA, KINDS as IMPORT_KINDS, MAX_ROWS, ImportReport, can_import
from app.services.exports import KIND_FA as EXPORT_FA, KINDS as EXPORT_KINDS, ExportResult, can_export
from app.utils.formatters import SEPARATOR, esc, fa_num, truncate
from app.utils.message_manager import Screen

ERROR_LINES = 12
EXPORT_ICON = {"catalog": "📦", "customers": "👥", "coupons": "🎟", "payments": "💳", "audit": "🧾"}
IMPORT_ICON = {"categories": "🗂", "products": "🆕", "stock": "📉", "prices": "💰"}


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _home() -> InlineKeyboardButton:
    return _b("‹ پنل مدیریت", AdmNav(to="home").pack())


def _menu_button() -> InlineKeyboardButton:
    return _b("‹ ورود و خروج داده", AdmIo(a="o").pack())


def visible(permissions: frozenset[P]) -> bool:
    return any(can_export(k, permissions) for k in EXPORT_KINDS) or any(can_import(k, permissions) for k in IMPORT_KINDS)


def menu(permissions: frozenset[P], notice: str | None = None) -> Screen:
    lines = [f"💾 <b>ورود و خروج داده</b>\n{SEPARATOR}"]
    if notice:
        lines += [notice, ""]
    kb = InlineKeyboardBuilder()
    exports = [k for k in EXPORT_KINDS if can_export(k, permissions)]
    if exports:
        lines.append("📤 <b>خروجی Excel</b> — فایل مستقیم در همین چت ارسال می‌شود.")
        for i, k in enumerate(EXPORT_KINDS):
            if k in exports:
                kb.row(_b(f"{EXPORT_ICON[k]} {EXPORT_FA[k]}", AdmIo(a="x", k=i).pack()))
    imports = [k for k in IMPORT_KINDS if can_import(k, permissions)]
    if imports:
        lines += ["", "📥 <b>ورود از Excel</b> — فایل بررسی می‌شود و بعد از تأیید تو اعمال می‌شود؛ یا همه یا هیچ."]
        for i, k in enumerate(IMPORT_KINDS):
            if k in imports:
                kb.row(_b(f"{IMPORT_ICON[k]} {IMPORT_FA[k]}", AdmIo(a="i", k=i).pack()))
    if not exports and not imports:
        lines.append("دسترسی لازم برای این بخش را نداری.")
    kb.row(_home())
    return Screen("\n".join(lines), kb.as_markup())


def exported(result: ExportResult) -> str:
    sheets = " · ".join(f"{esc(title)}: {fa_num(n)}" for title, n in result.counts.items())
    text = f"📥 خروجی <b>{EXPORT_FA[result.kind]}</b>\n{sheets}"
    if result.truncated:
        text += "\n⚠️ داده‌ها به سقف مجاز محدود شد."
    return text


def import_prompt(kind: str, notice: str | None = None) -> Screen:
    lines = [f"📥 <b>{IMPORT_FA[kind]}</b>\n{SEPARATOR}"]
    if notice:
        lines += [notice, ""]
    lines.append("یک فایل <b>.xlsx</b> بفرست (حداکثر ۲ مگابایت و " + fa_num(MAX_ROWS) + " ردیف). ردیف اول، عنوان ستون‌هاست:")
    for col in COLUMNS[kind]:
        status = GUIDE[kind][col.key][0]
        lines.append(f"• <b>{esc(col.label)}</b> <code>{esc(col.key)}</code> — {esc(status)}")
    lines += ["", "قالب آماده را با دکمهٔ زیر بگیر؛ راهنما و مثال در برگهٔ «راهنما» است.",
              "هیچ‌چیز تا وقتی تأیید نکنی تغییر نمی‌کند."]
    kb = InlineKeyboardBuilder()
    kb.row(_b("📄 دریافت قالب", AdmIo(a="t", k=IMPORT_KINDS.index(kind)).pack()))
    kb.row(_menu_button(), _home())
    return Screen("\n".join(lines), kb.as_markup())


def bad_file(kind: str, reason: str) -> Screen:
    return import_prompt(kind, f"⚠️ {esc(reason)}")


def preview(report: ImportReport) -> Screen:
    kind = report.kind
    lines = [f"🔎 <b>پیش‌نمایش · {IMPORT_FA[kind]}</b>\n{SEPARATOR}", f"ردیف‌های خوانده‌شده: <b>{fa_num(report.rows)}</b>"]
    if report.ignored:
        shown = "، ".join(esc(h) for h in report.ignored[:5])
        more = f" و {fa_num(len(report.ignored) - 5)} مورد دیگر" if len(report.ignored) > 5 else ""
        lines.append(f"<i>ستون‌های نادیده‌گرفته‌شده: {shown}{more}</i>")
    kb = InlineKeyboardBuilder()
    if report.errors:
        lines.append(f"\n❌ <b>{fa_num(len(report.errors))} خطا</b> — چیزی اعمال نمی‌شود. فایل را اصلاح کن و دوباره بفرست:")
        for row, message in report.errors[:ERROR_LINES]:
            where = f"ردیف {fa_num(row)}" if row else "فایل"
            lines.append(f"• {where}: {esc(truncate(message, 200))}")
        if len(report.errors) > ERROR_LINES:
            lines.append(f"… و {fa_num(len(report.errors) - ERROR_LINES)} خطای دیگر")
    else:
        lines.append("\n✅ <b>فایل معتبر است.</b> در صورت تأیید:")
        lines += _counts(report)
        if report.samples:
            lines += ["", "<b>نمونه:</b>"] + [f"• {esc(s)}" for s in report.samples]
        for warning in report.warnings:
            lines.append(f"\n⚠️ {esc(warning)}")
        lines.append("\nاین کار همه‌چیز را یک‌جا اعمال می‌کند و در لاگ ثبت می‌شود.")
        kb.row(_b("✅ تأیید و اعمال", AdmIo(a="c", k=IMPORT_KINDS.index(kind)).pack()))
    kb.row(_b("📄 دریافت قالب", AdmIo(a="t", k=IMPORT_KINDS.index(kind)).pack()))
    kb.row(_menu_button(), _home())
    return Screen("\n".join(lines), kb.as_markup())


def _counts(report: ImportReport) -> list[str]:
    out = []
    for label, n in (("ساخته می‌شود", report.created), ("به‌روز می‌شود", report.updated),
                     ("بدون تغییر", report.unchanged), ("از قبل موجود (نادیده)", report.skipped)):
        if n:
            out.append(f"• {label}: <b>{fa_num(n)}</b>")
    return out or ["• تغییری ایجاد نمی‌شود."]


def done(report: ImportReport) -> Screen:
    lines = [f"✅ <b>{IMPORT_FA[report.kind]} انجام شد</b>\n{SEPARATOR}"] + _counts(report)
    kb = InlineKeyboardBuilder()
    kb.row(_menu_button(), _home())
    return Screen("\n".join(lines), kb.as_markup())


def stale() -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_menu_button(), _home())
    return Screen("⚠️ این مرحله منقضی شده است. ورود را دوباره از منوی «ورود و خروج داده» شروع کن.", kb.as_markup())

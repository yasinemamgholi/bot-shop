"""Screens for the audit log browser and the store settings (pure rendering)."""
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot.callbacks import AdmIo, AdmLog, AdmNav, AdmSet
from app.services.audit_view import CATEGORIES, AuditEntry, AuditPage, action_fa, dumps
from app.services.exports import KINDS as EXPORT_KINDS
from app.services.store_settings import SPEC, SettingRow
from app.utils.formatters import SEPARATOR, esc, fa_num, truncate
from app.utils.message_manager import Screen

AUDIT_INDEX = EXPORT_KINDS.index("audit")
NOOP = AdmNav(to="noop").pack()
VALUE_LIMIT = 700


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _home() -> InlineKeyboardButton:
    return _b("‹ پنل مدیریت", AdmNav(to="home").pack())


def _when(dt: datetime, tz: ZoneInfo, full: bool = False) -> str:
    local = dt.astimezone(tz)
    return fa_num(local.strftime("%Y/%m/%d %H:%M:%S" if full else "%m/%d %H:%M"))


def _who(entry: AuditEntry) -> str:
    return esc(entry.actor_name) if entry.actor_name else fa_num(entry.row.actor_id)


# ------------------------------------------------------------------ audit log

def audit_list(page: AuditPage, cat: int, user: int, tz: ZoneInfo, can_export: bool) -> Screen:
    title = CATEGORIES[cat][1]
    lines = [f"🧾 <b>لاگ ممیزی</b> · {esc(title)}\n{SEPARATOR}",
             f"{fa_num(page.total)} رکورد" + (f" · فقط عامل <code>{fa_num(user)}</code>" if user else "")]
    kb = InlineKeyboardBuilder()
    for e in page.items:
        r = e.row
        target = f" · {r.target_type}#{r.target_id}" if r.target_type and r.target_id else ""
        lines.append(f"\n<b>{_when(r.created_at, tz)}</b> · {_who(e)}\n{esc(action_fa(r.action))}{esc(target)}")
        kb.row(_b(f"{_when(r.created_at, tz)} · {truncate(action_fa(r.action), 24)}", AdmLog(a="v", id=r.id, c=cat, u=user, p=page.page).pack()))
    if not page.items:
        lines.append("\nرکوردی نیست.")
    if page.pages > 1:
        prev_ = _b("‹ قبلی", AdmLog(a="l", c=cat, u=user, p=page.page - 1).pack()) if page.page > 1 else _b("·", NOOP)
        next_ = _b("بعدی ›", AdmLog(a="l", c=cat, u=user, p=page.page + 1).pack()) if page.page < page.pages else _b("·", NOOP)
        kb.row(prev_, _b(f"{fa_num(page.page)} / {fa_num(page.pages)}", NOOP), next_)
    filters = [_b(("• " if i == cat else "") + label, AdmLog(a="l", c=i, u=user).pack()) for i, (_k, label, _p) in enumerate(CATEGORIES)]
    for i in range(0, len(filters), 2):
        kb.row(*filters[i:i + 2])
    if user:
        kb.row(_b("✖️ حذف فیلتر عامل", AdmLog(a="l", c=cat).pack()))
    if can_export:
        kb.row(_b("📥 خروجی Excel لاگ", AdmIo(a="x", k=AUDIT_INDEX).pack()))
    kb.row(_home())
    return Screen("\n".join(lines), kb.as_markup())


def _block(label: str, value) -> str | None:
    text = dumps(value)
    if not text:
        return None
    return f"<b>{label}</b>\n<code>{esc(truncate(text, VALUE_LIMIT))}</code>"


def audit_detail(entry: AuditEntry, cat: int, user: int, page: int, tz: ZoneInfo) -> Screen:
    r = entry.row
    lines = [f"🧾 <b>رکورد {fa_num(r.id)}</b>\n{SEPARATOR}",
             f"زمان: {_when(r.created_at, tz, True)}",
             f"عامل: {_who(entry)} (<code>{fa_num(r.actor_id)}</code>)",
             f"عمل: <b>{esc(action_fa(r.action))}</b> (<code>{esc(r.action)}</code>)"]
    if r.target_type:
        lines.append(f"هدف: {esc(r.target_type)} <code>{esc(r.target_id or '')}</code>")
    for label, value in (("قبل", r.old_value), ("بعد", r.new_value), ("اطلاعات", r.meta)):
        block = _block(label, value)
        if block:
            lines += ["", block]
    lines += ["", "<i>مقادیر حساس (مثل شمارهٔ کارت) پنهان شده‌اند.</i>"]
    kb = InlineKeyboardBuilder()
    kb.row(_b("رکوردهای همین عامل", AdmLog(a="l", c=cat, u=r.actor_id).pack()))
    kb.row(_b("‹ فهرست", AdmLog(a="l", c=cat, u=user, p=page).pack()), _home())
    return Screen("\n".join(lines), kb.as_markup())


# ------------------------------------------------------------------ settings

def _show_value(row: SettingRow, short: bool = True) -> str:
    spec, value = row.spec, row.value
    if spec.kind == "bool":
        return "روشن" if value else "خاموش"
    if value is None:
        return "پیش‌فرض"
    text = fa_num(value) if spec.kind == "int" else str(value)
    return esc(truncate(text, 40 if short else 600))  # truncate the raw text, then escape


def settings_list(rows: list[SettingRow], notice: str | None = None) -> Screen:
    lines = [f"⚙️ <b>تنظیمات فروشگاه</b>\n{SEPARATOR}"]
    if notice:
        lines += [notice, ""]
    kb = InlineKeyboardBuilder()
    for i, row in enumerate(rows):
        mark = "" if row.is_default else " ✏️"
        lines.append(f"{row.spec.label}: <b>{_show_value(row)}</b>{mark}")
        if row.spec.kind == "bool":
            kb.row(_b(f"{row.spec.label}: {_show_value(row)} ⇄", AdmSet(a="t", k=i, v=0 if row.value else 1).pack()))
        else:
            kb.row(_b(f"{row.spec.label}", AdmSet(a="e", k=i).pack()))
    lines += ["", "<i>✏️ یعنی مقدار پیش‌فرض تغییر کرده است. تغییرها بلافاصله اعمال می‌شوند.</i>"]
    kb.row(_home())
    return Screen("\n".join(lines), kb.as_markup())


def setting_edit(row: SettingRow, notice: str | None = None) -> Screen:
    spec = row.spec
    lines = [f"{spec.label}\n{SEPARATOR}", spec.hint, "", f"مقدار فعلی: <b>{_show_value(row, short=False)}</b>"]
    if notice:
        lines += ["", notice]
    if spec.kind == "int":
        lines += ["", f"یک عدد بین {fa_num(spec.low)} و {fa_num(spec.high)} بفرست:"]
    else:
        lines += ["", f"متن جدید را بفرست (حداکثر {fa_num(spec.max_len)} حرف):"]
    kb = InlineKeyboardBuilder()
    index = [s.key for s in SPEC].index(spec.key)
    if not row.is_default:
        kb.row(_b("↩️ بازگشت به پیش‌فرض", AdmSet(a="r", k=index).pack()))
    kb.row(_b("‹ تنظیمات", AdmSet(a="o").pack()), _home())
    return Screen("\n".join(lines), kb.as_markup())

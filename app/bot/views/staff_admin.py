"""Screens for admin / role management (pure rendering)."""
from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot.callbacks import AdmNav, AdmRole, AdmUsr
from app.core.permissions import Permission as P
from app.services.rbac import AdminView, RoleView
from app.utils.formatters import SEPARATOR, esc, fa_num
from app.utils.message_manager import Screen

PERMISSIONS: list[P] = list(P)  # callbacks carry the index into this list

LABELS: dict[P, str] = {
    P.DASHBOARD_VIEW: "📊 داشبورد", P.PRODUCT_VIEW: "👁 مشاهدهٔ محصول", P.PRODUCT_CREATE: "➕ ساخت محصول",
    P.PRODUCT_EDIT: "✏️ ویرایش محصول", P.PRODUCT_DELETE: "🗄 حذف محصول", P.CATEGORY_MANAGE: "🗂 دسته‌بندی‌ها",
    P.INVENTORY_MANAGE: "📦 موجودی", P.ORDER_VIEW: "🧾 مشاهدهٔ سفارش", P.ORDER_MANAGE: "🛠 مدیریت سفارش",
    P.PAYMENT_VIEW: "💳 مشاهدهٔ پرداخت", P.PAYMENT_VERIFY: "✅ تأیید پرداخت", P.USER_VIEW: "👥 مشاهدهٔ کاربران",
    P.USER_MANAGE: "🚫 مدیریت کاربران", P.ADMIN_MANAGE: "🛡 مدیریت ادمین‌ها", P.ROLE_MANAGE: "🎭 مدیریت نقش‌ها",
    P.COUPON_VIEW: "🎟 مشاهدهٔ کوپن", P.COUPON_MANAGE: "🎟 مدیریت کوپن", P.BROADCAST_VIEW: "📣 مشاهدهٔ پیام‌همگانی",
    P.BROADCAST_SEND: "📣 ارسال پیام‌همگانی", P.REPORT_VIEW: "📈 گزارش‌ها", P.REPORT_EXPORT: "📤 خروجی گزارش",
    P.IMPORT_MANAGE: "📥 ورود/خروج داده", P.STORE_SETTINGS: "⚙️ تنظیمات فروشگاه", P.AUDIT_LOG_VIEW: "🧾 لاگ ممیزی",
}


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _home() -> InlineKeyboardButton:
    return _b("‹ پنل مدیریت", AdmNav(to="home").pack())


def perm_summary(perms: frozenset[P]) -> str:
    if not perms:
        return "بدون دسترسی"
    return "، ".join(LABELS[p].split(" ", 1)[1] for p in PERMISSIONS if p in perms)


# ------------------------------------------------------------------ admins

def admin_list(admins: list[AdminView], names: dict[int, str], is_owner: bool, limit: int) -> Screen:
    lines = [f"🛡 <b>ادمین‌ها</b>\n{SEPARATOR}", f"{fa_num(len(admins))} از {fa_num(limit)} ادمین"]
    kb = InlineKeyboardBuilder()
    for v in admins:
        a = v.admin
        name = names.get(a.telegram_id) or str(a.telegram_id)
        mark = "🟢" if a.is_active else "⚪️"
        kb.row(_b(f"{mark} {name[:28]}", AdmUsr(a="v", id=a.id).pack()))
    if not admins:
        lines.append("\nهنوز ادمینی ثبت نشده است.")
    if is_owner:
        kb.row(_b("➕ ادمین جدید", AdmUsr(a="new").pack()))
    kb.row(_home())
    return Screen("\n".join(lines), kb.as_markup())


def admin_card(v: AdminView, name: str | None, notice: str | None = None) -> Screen:
    a = v.admin
    lines = [
        f"🛡 <b>{esc(name or str(a.telegram_id))}</b>\n{SEPARATOR}",
        f"🆔 <code>{a.telegram_id}</code>",
        f"وضعیت: {'🟢 فعال' if a.is_active else '⚪️ غیرفعال'}",
        "🎭 نقش‌ها: " + ("، ".join(esc(r.name) for r in v.roles) or "—"),
        "🔑 دسترسی‌ها: " + esc(perm_summary(v.permissions)),
    ]
    if a.last_active_at:
        lines.append(f"آخرین فعالیت: {fa_num(a.last_active_at.strftime('%Y-%m-%d %H:%M'))} UTC")
    if notice:
        lines += ["", notice]
    kb = InlineKeyboardBuilder()
    kb.row(_b("🎭 نقش‌ها", AdmUsr(a="rl", id=a.id).pack()),
           _b("⛔️ غیرفعال کن" if a.is_active else "✅ فعال کن", AdmUsr(a="tg", id=a.id).pack()))
    kb.row(_b("🗑 حذف ادمین", AdmUsr(a="rm", id=a.id).pack()))
    kb.row(_b("‹ ادمین‌ها", AdmUsr(a="o").pack()), _home())
    return Screen("\n".join(lines), kb.as_markup())


def role_picker_for_admin(v: AdminView, roles: list[RoleView], name: str | None) -> Screen:
    have = {r.id for r in v.roles}
    kb = InlineKeyboardBuilder()
    for r in roles:
        kb.row(_b(f"{'✅' if r.role.id in have else '⬜️'} {r.role.name[:30]}", AdmUsr(a="tr", id=v.admin.id, r=r.role.id).pack()))
    kb.row(_b("‹ بازگشت", AdmUsr(a="v", id=v.admin.id).pack()))
    text = f"🎭 <b>نقش‌های {esc(name or str(v.admin.telegram_id))}</b>\n{SEPARATOR}\nروی هر نقش بزن تا داده یا گرفته شود."
    if not roles:
        text += "\n\nهنوز نقشی ساخته نشده است (از «مدیریت نقش‌ها»)."
    return Screen(text, kb.as_markup())


def ask_telegram_id() -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("✖️ انصراف", AdmUsr(a="o").pack()))
    return Screen(
        f"➕ <b>ادمین جدید</b>\n{SEPARATOR}\nآیدی <b>عددی</b> تلگرام او را بفرست (مثلاً <code>123456789</code>).\n"
        "او باید قبلاً بات را /start کرده باشد تا اعلان‌ها به او برسد.", kb.as_markup())


def pick_roles_for_new(tid: int, roles: list[RoleView], chosen: set[int]) -> Screen:
    kb = InlineKeyboardBuilder()
    for r in roles:
        kb.row(_b(f"{'✅' if r.role.id in chosen else '⬜️'} {r.role.name[:30]}", AdmUsr(a="nr", r=r.role.id).pack()))
    kb.row(_b("✅ ثبت ادمین", AdmUsr(a="nd").pack()), _b("✖️ انصراف", AdmUsr(a="o").pack()))
    text = f"➕ <b>ادمین جدید</b> · <code>{tid}</code>\n{SEPARATOR}\nنقش‌های او را انتخاب کن (می‌توانی بعداً هم تغییر بدهی):"
    if not roles:
        text += "\n\nنقشی وجود ندارد؛ او بدون دسترسی ثبت می‌شود و بعداً نقش می‌گیرد."
    return Screen(text, kb.as_markup())


def confirm(title: str, text: str, yes_label: str, yes: str, no: str) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b(yes_label, yes), _b("✖️ انصراف", no))
    return Screen(f"{title}\n{SEPARATOR}\n{text}", kb.as_markup())


# ------------------------------------------------------------------ roles

def role_list(roles: list[RoleView]) -> Screen:
    kb = InlineKeyboardBuilder()
    lines = [f"🎭 <b>نقش‌ها</b>\n{SEPARATOR}"]
    for r in roles:
        kb.row(_b(f"🎭 {r.role.name[:24]} · {fa_num(len(r.permissions))} دسترسی", AdmRole(a="v", id=r.role.id).pack()))
    if not roles:
        lines.append("هنوز نقشی ساخته نشده است.")
    kb.row(_b("➕ نقش جدید", AdmRole(a="new").pack()))
    kb.row(_home())
    return Screen("\n".join(lines), kb.as_markup())


def role_card(v: RoleView, actor_perms: frozenset[P], is_owner: bool, notice: str | None = None) -> Screen:
    lines = [f"🎭 <b>{esc(v.role.name)}</b>\n{SEPARATOR}",
             f"👥 {fa_num(v.members)} ادمین دارد · 🔑 {fa_num(len(v.permissions))} دسترسی",
             "ضربه روی هر دسترسی آن را روشن/خاموش می‌کند. 🔒 = دسترسی‌ای که خودت نداری."]
    if notice:
        lines += ["", notice]
    kb = InlineKeyboardBuilder()
    cells = []
    for i, p in enumerate(PERMISSIONS):
        locked = not is_owner and p not in actor_perms
        mark = "🔒" if locked and p not in v.permissions else ("✅" if p in v.permissions else "⬜️")
        data = AdmNav(to="noop").pack() if locked else AdmRole(a="tp", id=v.role.id, p=i).pack()
        cells.append(_b(f"{mark} {LABELS[p]}", data))
    for j in range(0, len(cells), 2):
        kb.row(*cells[j:j + 2])
    kb.row(_b("🗑 حذف نقش", AdmRole(a="dl", id=v.role.id).pack()))
    kb.row(_b("‹ نقش‌ها", AdmRole(a="o").pack()), _home())
    return Screen("\n".join(lines), kb.as_markup())


def ask_role_name() -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("✖️ انصراف", AdmRole(a="o").pack()))
    return Screen(f"➕ <b>نقش جدید</b>\n{SEPARATOR}\nنام نقش را بنویس (مثلاً: انباردار، پشتیبان). دسترسی‌ها را در مرحلهٔ بعد انتخاب می‌کنی.", kb.as_markup())


# ------------------------------------------------------------------ notifications

def notify_admin_added() -> str:
    return "🛡 به‌عنوان ادمین فروشگاه اضافه شدی. برای ورود به پنل دستور /admin را بفرست."


def notify_access_changed(active: bool) -> str:
    return "🔔 دسترسی‌های مدیریتی تو تغییر کرد. برای دیدن پنل /admin را بفرست." if active else \
        "🔔 دسترسی مدیریتی تو غیرفعال شد."


def notify_removed() -> str:
    return "🔔 دسترسی مدیریتی تو برداشته شد."

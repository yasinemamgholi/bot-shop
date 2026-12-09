"""Admin screens (pure rendering). Same visual language as the customer catalog:
bold title, separator, breadcrumb, Persian digits, one nav row at the bottom."""
from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot.callbacks import AdmCat, AdmList, AdmNav, AdmPick, AdmProd, AdmShip, AdmWiz
from app.core.permissions import Permission as P
from app.db.models import Category, Product, ProductVariant
from app.services.admin.catalog import AdminPage
from app.utils.formatters import SEPARATOR, esc, fa_num, format_price, truncate
from app.utils.message_manager import Screen

NOOP = AdmNav(to="noop").pack()
BACK_HOME = "‹ پنل مدیریت"


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _pager(page: int, pages: int, make) -> list[InlineKeyboardButton]:
    if pages <= 1:
        return []
    return [
        _b("‹ قبلی", make(page - 1)) if page > 1 else _b("·", NOOP),
        _b(f"{fa_num(page)} / {fa_num(pages)}", NOOP),
        _b("بعدی ›", make(page + 1)) if page < pages else _b("·", NOOP),
    ]


def _home_row() -> list[InlineKeyboardButton]:
    return [_b(BACK_HOME, AdmNav(to="home").pack())]


def _stock_badge(v: ProductVariant) -> str:
    avail = max(v.stock - v.reserved, 0)
    if avail <= 0:
        return "🔴"
    return "🟡" if avail <= v.low_stock_threshold else "🟢"


# ---------------------------------------------------------------- panel


def panel(permissions: frozenset[P], is_owner: bool, low_stock: int = 0, awaiting: int = 0) -> Screen:
    role = "👑 مالک" if is_owner else "🛡 ادمین"
    text = f"🛠 <b>پنل مدیریت</b>\n{SEPARATOR}\nنقش شما: {role}\n"
    if low_stock:
        text += f"\n⚠️ <b>{fa_num(low_stock)}</b> مدل موجودی کم یا تمام‌شده دارد."
    kb = InlineKeyboardBuilder()
    added = False
    if P.DASHBOARD_VIEW in permissions or P.REPORT_VIEW in permissions:
        from app.bot.callbacks import AdmRep
        if P.DASHBOARD_VIEW in permissions:
            kb.row(_b("📊 داشبورد و گزارش", AdmRep(a="d").pack()))
        else:
            kb.row(_b("📈 گزارش فروش", AdmRep(a="r", p=1).pack()))
        added = True
    from app.bot.views.staff_io import visible as io_visible
    if io_visible(permissions):
        from app.bot.callbacks import AdmIo
        kb.row(_b("💾 ورود و خروج داده", AdmIo(a="o").pack()))
        added = True
    if P.PRODUCT_VIEW in permissions or P.PRODUCT_EDIT in permissions or P.PRODUCT_CREATE in permissions:
        kb.row(_b("📦 محصولات", AdmNav(to="prod").pack()))
        added = True
    if P.CATEGORY_MANAGE in permissions:
        kb.row(_b("🗂 دسته‌بندی‌ها", AdmNav(to="cat").pack()))
        added = True
    if P.STORE_SETTINGS in permissions:
        from app.bot.callbacks import AdmSet
        kb.row(_b("⚙️ تنظیمات فروشگاه", AdmSet(a="o").pack()))
        kb.row(_b("🚚 روش‌های ارسال", AdmShip(a="o", id=0).pack()))
        added = True
    if P.AUDIT_LOG_VIEW in permissions:
        from app.bot.callbacks import AdmLog
        kb.row(_b("🧾 لاگ ممیزی", AdmLog(a="l").pack()))
        added = True
    if permissions & {P.ORDER_VIEW, P.ORDER_MANAGE, P.PAYMENT_VIEW, P.PAYMENT_VERIFY}:
        from app.bot.callbacks import AdmOrd
        badge = f" ({fa_num(awaiting)})" if awaiting else ""
        kb.row(_b(f"🧾 سفارش‌ها{badge}", AdmOrd(a="l", s=0).pack()))
        if awaiting:
            kb.row(_b(f"🔎 رسیدهای منتظر بررسی{badge}", AdmOrd(a="l", s=1).pack()))
        added = True
    if permissions & {P.COUPON_VIEW, P.COUPON_MANAGE}:
        from app.bot.callbacks import AdmCoupon
        kb.row(_b("🎟 کدهای تخفیف", AdmCoupon(a="o").pack()))
        added = True
    if permissions & {P.BROADCAST_VIEW, P.BROADCAST_SEND}:
        from app.bot.callbacks import AdmBc
        kb.row(_b("📣 پیام همگانی", AdmBc(a="o").pack()))
        added = True
    if P.ADMIN_MANAGE in permissions:
        from app.bot.callbacks import AdmUsr
        kb.row(_b("🛡 ادمین‌ها", AdmUsr(a="o").pack()))
        added = True
    if P.ROLE_MANAGE in permissions:
        from app.bot.callbacks import AdmRole
        kb.row(_b("🎭 نقش‌ها", AdmRole(a="o").pack()))
        added = True
    if is_owner:  # payment cards: owner only
        from app.bot.callbacks import AdmPay
        kb.row(_b("💳 کارت‌های پرداخت", AdmPay(a="o").pack()))
        added = True
    if P.INVENTORY_MANAGE in permissions or P.PRODUCT_VIEW in permissions:
        kb.row(_b(f"📉 موجودی کم{f' ({fa_num(low_stock)})' if low_stock else ''}", AdmNav(to="low").pack()))
        added = True
    if not added:  # staff member without any catalog permission yet
        text += "\nدسترسی مدیریت کاتالوگ برای شما فعال نیست."
    return Screen(text, kb.as_markup() if added else None)


# ---------------------------------------------------------------- products


def products_menu(permissions: frozenset[P], archived_count: int) -> Screen:
    kb = InlineKeyboardBuilder()
    if P.PRODUCT_CREATE in permissions:
        kb.row(_b("➕ محصول جدید", AdmPick(p="w", a="o", id=0).pack()))
    kb.row(_b("📋 همه محصولات", AdmList().pack()), _b("🔎 جست‌وجو", AdmNav(to="psearch").pack()))
    kb.row(_b("🗂 بر اساس دسته", AdmPick(p="f", a="o", id=0).pack()))
    if archived_count and P.PRODUCT_DELETE in permissions:
        kb.row(_b(f"🗄 بایگانی ({fa_num(archived_count)})", AdmList(ar=1).pack()))
    kb.row(*_home_row())
    return Screen(f"📦 <b>مدیریت محصولات</b>\n{SEPARATOR}\nیک گزینه را انتخاب کن:", kb.as_markup())


def product_list(page: AdminPage, flt: AdmList, title: str) -> Screen:
    head = f"{title}\n{SEPARATOR}\n"
    kb = InlineKeyboardBuilder()
    if page.total == 0:
        kb.row(*_home_row())
        return Screen(head + "محصولی پیدا نشد.", kb.as_markup())
    lines = [f"{fa_num(page.total)} محصول · صفحه {fa_num(page.page)} از {fa_num(page.pages)}", ""]
    for r in page.items:
        status = "🗄" if r.archived else ("🟢" if r.is_active else "⚪️")
        lines.append(f"{status} <b>{esc(truncate(r.name, 60))}</b>")
        lines.append(f"    💰 {format_price(r.base_price)} · 📦 {fa_num(r.stock_total)} عدد · 🗂 {esc(truncate(r.category_name, 30))}")
        kb.row(_b(f"{status} {truncate(r.name, 36)}", AdmProd(a="o", id=r.id).pack()))
    pager = _pager(page.page, page.pages, lambda p: AdmList(c=flt.c, ar=flt.ar, q=flt.q, p=p).pack())
    if pager:
        kb.row(*pager)
    kb.row(_b("‹ محصولات", AdmNav(to="prod").pack()), *_home_row())
    return Screen(head + "\n".join(lines), kb.as_markup())


def product_card(
    product: Product, variants: list[ProductVariant], images: int, category_path: list[str],
    permissions: frozenset[P], notice: str | None = None,
) -> Screen:
    state = "🗄 بایگانی‌شده" if product.archived_at else ("🟢 فعال" if product.is_active else "⚪️ غیرفعال (برای مشتری مخفی)")
    lines = [
        f"✨ <b>{esc(truncate(product.name, 120))}</b>",
        SEPARATOR,
        "📍 " + " ‹ ".join(esc(truncate(n, 30)) for n in category_path),
        f"وضعیت: {state}",
        f"💰 قیمت پایه: <b>{format_price(product.base_price)}</b>",
        f"🖼 عکس: {fa_num(images)}   ⭐ ویژه: {'✓' if product.is_featured else '—'}   🔥 پرفروش: {'✓' if product.is_bestseller else '—'}",
        "",
    ]
    for v in variants:
        avail = max(v.stock - v.reserved, 0)
        price = v.price_override or product.base_price
        off = "" if v.is_active else " (غیرفعال)"
        title = esc(v.title) if v.title else "مدل پیش‌فرض"
        extra = f" · رزرو {fa_num(v.reserved)}" if v.reserved else ""
        lines.append(f"{_stock_badge(v)} <b>{title}</b>{off}")
        lines.append(f"    <code>{esc(v.sku)}</code> · {format_price(price)}{' ✎' if v.price_override else ''} · موجودی {fa_num(v.stock)}{extra}")
    if notice:
        lines += ["", notice]
    text = "\n".join(lines)

    kb = InlineKeyboardBuilder()
    pid = product.id
    can_edit = P.PRODUCT_EDIT in permissions
    if can_edit and not product.archived_at:
        kb.row(_b("💰 تغییر قیمت", AdmProd(a="pr", id=pid).pack()), _b("✏️ ویرایش نام/توضیح", AdmProd(a="ed", id=pid).pack()))
    if P.INVENTORY_MANAGE in permissions and not product.archived_at:
        kb.row(_b("📦 مدیریت موجودی", AdmProd(a="st", id=pid).pack()))
    if can_edit and not product.archived_at:
        kb.row(_b("🖼 عکس‌ها", AdmProd(a="im", id=pid).pack()), _b("➕ مدل جدید", AdmProd(a="av", id=pid).pack()))
        kb.row(
            _b("👁 مخفی کن" if product.is_active else "👁 نمایش بده", AdmProd(a="ta", id=pid).pack()),
            _b("⭐ ویژه", AdmProd(a="tf", id=pid).pack()),
            _b("🔥 پرفروش", AdmProd(a="tb", id=pid).pack()),
        )
        kb.row(_b("🗂 انتقال به دسته دیگر", AdmPick(p="m", a="o", id=0, pid=pid).pack()))
    if P.PRODUCT_DELETE in permissions:
        if product.archived_at:
            kb.row(_b("♻️ بازگردانی", AdmProd(a="rs", id=pid).pack()))
        else:
            kb.row(_b("🗑 حذف (بایگانی)", AdmProd(a="ar", id=pid).pack()))
    kb.row(_b("‹ بازگشت به لیست", AdmNav(to="plist").pack()), *_home_row())
    return Screen(text, kb.as_markup())


def price_menu(product: Product, variants: list[ProductVariant]) -> Screen:
    lines = [
        f"💰 <b>تغییر قیمت</b>\n{SEPARATOR}",
        f"<b>{esc(truncate(product.name, 80))}</b>",
        f"قیمت پایه فعلی: <b>{format_price(product.base_price)}</b>",
    ]
    kb = InlineKeyboardBuilder()
    kb.row(_b("💰 تغییر قیمت پایه محصول", AdmProd(a="pb", id=product.id).pack()))
    own = [v for v in variants if v.price_override]
    if len(variants) > 1:
        lines += ["", "مدل‌ها:"]
        for v in variants:
            price = v.price_override or product.base_price
            tag = "قیمت اختصاصی" if v.price_override else "طبق قیمت پایه"
            lines.append(f"▫️ {esc(v.title or 'پیش‌فرض')}: {format_price(price)} ({tag})")
            kb.row(_b(f"✎ قیمت «{truncate(v.title or 'پیش‌فرض', 24)}»", AdmProd(a="pv", id=product.id, x=v.id).pack()))
    if own:
        lines += ["", "ℹ️ تغییر قیمت پایه روی مدل‌هایی که قیمت اختصاصی دارند اثری ندارد."]
    lines += ["", "📌 سفارش‌های قبلی با همان قیمت زمان خرید باقی می‌مانند."]
    kb.row(_b("‹ بازگشت به محصول", AdmProd(a="o", id=product.id).pack()))
    return Screen("\n".join(lines), kb.as_markup())


def ask_price(product: Product, variant: ProductVariant | None) -> Screen:
    target = f"مدل «{esc(variant.title or 'پیش‌فرض')}»" if variant else "قیمت پایه محصول"
    current = (variant.price_override or product.base_price) if variant else product.base_price
    extra = "\nبرای حذف قیمت اختصاصی و پیروی از قیمت پایه، بنویس <code>0</code>." if variant and variant.price_override else ""
    kb = InlineKeyboardBuilder()
    kb.row(_b("✖️ انصراف", AdmProd(a="pr", id=product.id).pack()))
    return Screen(
        f"💰 <b>قیمت جدید</b>\n{SEPARATOR}\n<b>{esc(truncate(product.name, 80))}</b> — {target}\n"
        f"قیمت فعلی: <b>{format_price(current)}</b>\n\nقیمت جدید را به <b>تومان</b> بنویس (مثلاً <code>1250000</code> یا <code>۱٬۲۵۰٬۰۰۰</code>):{extra}",
        kb.as_markup(),
    )


def confirm_price(product: Product, variant: ProductVariant | None, old: int | None, new: int | None, base: int) -> Screen:
    target = f"مدل «{esc(variant.title or 'پیش‌فرض')}»" if variant else "قیمت پایه"
    old_txt = format_price(old) if old else f"طبق قیمت پایه ({format_price(base)})"
    new_txt = format_price(new) if new else f"طبق قیمت پایه ({format_price(base)})"
    warn = ""
    ref = old or base
    eff_new = new or base
    if ref and (eff_new >= ref * 5 or eff_new * 5 <= ref):
        warn = "\n\n⚠️ <b>تغییر بسیار بزرگ است.</b> مطمئنی رقم را درست نوشته‌ای؟"
    kb = InlineKeyboardBuilder()
    kb.row(_b("✅ تأیید و اعمال", AdmProd(a="py", id=product.id, x=variant.id if variant else 0).pack()), _b("✖️ انصراف", AdmProd(a="pr", id=product.id).pack()))
    return Screen(
        f"💰 <b>تأیید تغییر قیمت</b>\n{SEPARATOR}\n<b>{esc(truncate(product.name, 80))}</b> — {target}\n\n"
        f"قبل: {old_txt}\nبعد: <b>{new_txt}</b>{warn}",
        kb.as_markup(),
    )


def stock_menu(product: Product, variants: list[ProductVariant]) -> Screen:
    lines = [f"📦 <b>مدیریت موجودی</b>\n{SEPARATOR}", f"<b>{esc(truncate(product.name, 80))}</b>", ""]
    kb = InlineKeyboardBuilder()
    for v in variants:
        avail = max(v.stock - v.reserved, 0)
        lines.append(f"{_stock_badge(v)} {esc(v.title or 'مدل پیش‌فرض')}: موجودی {fa_num(v.stock)} · قابل فروش {fa_num(avail)} · هشدار ≤ {fa_num(v.low_stock_threshold)}")
        kb.row(_b(f"{_stock_badge(v)} {truncate(v.title or 'پیش‌فرض', 30)} ({fa_num(v.stock)})", AdmProd(a="sv", id=product.id, x=v.id).pack()))
    kb.row(_b("‹ بازگشت به محصول", AdmProd(a="o", id=product.id).pack()))
    return Screen("\n".join(lines), kb.as_markup())


def variant_stock(product: Product, v: ProductVariant, notice: str | None = None) -> Screen:
    avail = max(v.stock - v.reserved, 0)
    text = (
        f"📦 <b>{esc(v.title or 'مدل پیش‌فرض')}</b>\n{SEPARATOR}\n{esc(truncate(product.name, 80))}\n"
        f"<code>{esc(v.sku)}</code>\n\nموجودی: <b>{fa_num(v.stock)}</b>\nرزرو (سفارش پرداخت‌نشده): {fa_num(v.reserved)}\n"
        f"قابل فروش: <b>{fa_num(avail)}</b>\nآستانه هشدار: {fa_num(v.low_stock_threshold)}"
    )
    if notice:
        text += f"\n\n{notice}"
    kb = InlineKeyboardBuilder()
    kb.row(_b("➕ افزودن", AdmProd(a="s+", id=product.id, x=v.id).pack()), _b("➖ کاهش", AdmProd(a="s-", id=product.id, x=v.id).pack()))
    kb.row(_b("🎯 تنظیم مقدار دقیق", AdmProd(a="s=", id=product.id, x=v.id).pack()), _b("⚠️ آستانه هشدار", AdmProd(a="sh", id=product.id, x=v.id).pack()))
    kb.row(_b("🚫 غیرفعال‌سازی مدل" if v.is_active else "✅ فعال‌سازی مدل", AdmProd(a="vt", id=product.id, x=v.id).pack()))
    kb.row(_b("‹ موجودی", AdmProd(a="st", id=product.id).pack()))
    return Screen(text, kb.as_markup())


def ask_value(title: str, prompt: str, back: str) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("✖️ انصراف", back))
    return Screen(f"{title}\n{SEPARATOR}\n{prompt}", kb.as_markup())


def edit_menu(product: Product) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("✏️ نام", AdmProd(a="en", id=product.id).pack()), _b("📝 توضیحات", AdmProd(a="ee", id=product.id).pack()))
    if product.description:
        kb.row(_b("🧹 حذف توضیحات", AdmProd(a="ec", id=product.id).pack()))
    kb.row(_b("‹ بازگشت به محصول", AdmProd(a="o", id=product.id).pack()))
    return Screen(f"✏️ <b>ویرایش محصول</b>\n{SEPARATOR}\n<b>{esc(truncate(product.name, 100))}</b>\n\nکدام را ویرایش کنیم؟", kb.as_markup())


def images_menu(product: Product, images: list) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("➕ افزودن عکس", AdmProd(a="ia", id=product.id).pack()))
    for i, img in enumerate(images, 1):
        kb.row(_b(f"🗑 حذف عکس {fa_num(i)}", AdmProd(a="ir", id=product.id, x=img.id).pack()))
    kb.row(_b("‹ بازگشت به محصول", AdmProd(a="o", id=product.id).pack()))
    return Screen(f"🖼 <b>عکس‌های محصول</b>\n{SEPARATOR}\n{esc(truncate(product.name, 80))}\nتعداد: {fa_num(len(images))}", kb.as_markup())


def confirm_action(title: str, text: str, yes_label: str, yes_data: str, no_data: str) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b(yes_label, yes_data), _b("✖️ انصراف", no_data))
    return Screen(f"{title}\n{SEPARATOR}\n{text}", kb.as_markup())


# ---------------------------------------------------------------- category picker & management


def category_picker(
    purpose: str, parent: Category | None, children: list[Category], path_names: list[str],
    pid: int = 0, can_select_parent: bool = True,
) -> Screen:
    crumb = " ‹ ".join(esc(truncate(n, 30)) for n in path_names) if path_names else "همه دسته‌ها"
    verb = {"w": "دسته محصول جدید را انتخاب کن", "f": "دسته را برای فیلتر انتخاب کن", "m": "دسته مقصد را انتخاب کن"}[purpose]
    kb = InlineKeyboardBuilder()
    for c in children:
        mark = "" if c.is_active else "⚪️ "
        kb.row(_b(f"{mark}{c.icon}  {c.name}", AdmPick(p=purpose, a="o", id=c.id, pid=pid).pack()))
    if parent is not None and can_select_parent:
        kb.row(_b(f"✅ انتخاب «{truncate(parent.name, 28)}»", AdmPick(p=purpose, a="s", id=parent.id, pid=pid).pack()))
    if purpose == "f" and parent is None:
        kb.row(_b("📋 همه محصولات", AdmList().pack()))
    back = AdmPick(p=purpose, a="o", id=parent.parent_id or 0, pid=pid).pack() if parent is not None else (
        AdmProd(a="o", id=pid).pack() if purpose == "m" else AdmNav(to="prod").pack()
    )
    kb.row(_b("‹ بازگشت", back), *_home_row())
    hint = "" if children or parent is None else "\nاین دسته زیردسته ندارد؛ با «انتخاب» ادامه بده."
    empty = "\nهنوز دسته‌ای ساخته نشده است. ابتدا از «🗂 دسته‌بندی‌ها» یکی بساز." if not children and parent is None else ""
    return Screen(f"🗂 <b>{verb}</b>\n{SEPARATOR}\n📍 {crumb}{hint}{empty}", kb.as_markup())


def categories_manage(parent: Category | None, children: list[Category], path_names: list[str], can_add_child: bool) -> Screen:
    crumb = " ‹ ".join(esc(truncate(n, 30)) for n in path_names) if path_names else "ریشه"
    kb = InlineKeyboardBuilder()
    for c in children:
        mark = "" if c.is_active else "⚪️ "
        kb.row(_b(f"{mark}{c.icon}  {c.name}", AdmCat(a="o", id=c.id).pack()))
    if can_add_child:
        kb.row(_b("➕ دسته جدید در اینجا", AdmCat(a="new", id=parent.id if parent else 0).pack()))
    if parent is not None:
        kb.row(
            _b("✏️ تغییر نام", AdmCat(a="rn", id=parent.id).pack()),
            _b("👁 مخفی کن" if parent.is_active else "👁 نمایش بده", AdmCat(a="tg", id=parent.id).pack()),
        )
        kb.row(_b("🗑 حذف این دسته", AdmCat(a="dl", id=parent.id).pack()))
    back = AdmCat(a="o", id=parent.parent_id or 0).pack() if parent is not None else AdmNav(to="home").pack()
    kb.row(_b("‹ بازگشت", back), *([] if parent is None else _home_row()))
    state = "" if parent is None else ("\nوضعیت: " + ("🟢 فعال" if parent.is_active else "⚪️ مخفی"))
    return Screen(f"🗂 <b>مدیریت دسته‌بندی‌ها</b>\n{SEPARATOR}\n📍 {crumb}{state}", kb.as_markup())


# ---------------------------------------------------------------- wizard


STEPS = {"category": 1, "name": 2, "description": 3, "price": 4, "variants": 5, "photos": 6, "preview": 7}


def _progress(step: str) -> str:
    n = STEPS[step]
    return f"{'●' * n}{'○' * (7 - n)}  مرحله {fa_num(n)} از ۷"


def wiz_kb(back: bool = True, skip: bool = False) -> object:
    kb = InlineKeyboardBuilder()
    row = []
    if back:
        row.append(_b("‹ مرحله قبل", AdmWiz(a="back").pack()))
    if skip:
        row.append(_b("⏭ رد کردن", AdmWiz(a="skip").pack()))
    if row:
        kb.row(*row)
    kb.row(_b("✖️ لغو و خروج", AdmWiz(a="cancel").pack()))
    return kb.as_markup()


def wiz_ask(step: str, title: str, prompt: str, *, back: bool = True, skip: bool = False, error: str | None = None) -> Screen:
    err = f"{error}\n\n" if error else ""
    return Screen(f"➕ <b>محصول جدید</b>\n{_progress(step)}\n{SEPARATOR}\n{err}<b>{title}</b>\n{prompt}", wiz_kb(back, skip))


def wiz_variants_choice() -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("📦 بدون مدل (یک محصول ساده)", AdmWiz(a="no").pack()))
    kb.row(_b("🎨 دارای مدل (سایز، رنگ، …)", AdmWiz(a="yes").pack()))
    kb.row(_b("‹ مرحله قبل", AdmWiz(a="back").pack()), _b("✖️ لغو و خروج", AdmWiz(a="cancel").pack()))
    return Screen(
        f"➕ <b>محصول جدید</b>\n{_progress('variants')}\n{SEPARATOR}\n<b>آیا محصول مدل دارد؟</b>\nمثلاً سایز یا رنگ‌های مختلف با قیمت و موجودی جدا.",
        kb.as_markup(),
    )


def wiz_variant_more(variants: list[dict]) -> Screen:
    lines = [f"➕ <b>محصول جدید</b>\n{_progress('variants')}\n{SEPARATOR}", f"<b>مدل‌های ثبت‌شده ({fa_num(len(variants))}):</b>"]
    for v in variants:
        po = f" · {format_price(v['price_override'])}" if v.get("price_override") else ""
        lines.append(f"▫️ {esc(v['title'])} · <code>{esc(v['sku'])}</code> · {fa_num(v['stock'])} عدد{po}")
    kb = InlineKeyboardBuilder()
    kb.row(_b("➕ مدل دیگر", AdmWiz(a="more").pack()), *([_b("✅ تمام شد", AdmWiz(a="done").pack())] if variants else []))
    if variants:
        kb.row(_b("↩️ حذف آخرین مدل", AdmWiz(a="undo").pack()))
    kb.row(_b("‹ مرحله قبل", AdmWiz(a="back").pack()), _b("✖️ لغو و خروج", AdmWiz(a="cancel").pack()))
    return Screen("\n".join(lines), kb.as_markup())


def wiz_photos(count: int, error: str | None = None) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("✅ ادامه" if count else "⏭ بدون عکس", AdmWiz(a="done").pack()))
    if count:
        kb.row(_b("↩️ حذف آخرین عکس", AdmWiz(a="undo").pack()))
    kb.row(_b("‹ مرحله قبل", AdmWiz(a="back").pack()), _b("✖️ لغو و خروج", AdmWiz(a="cancel").pack()))
    err = f"{error}\n\n" if error else ""
    return Screen(
        f"➕ <b>محصول جدید</b>\n{_progress('photos')}\n{SEPARATOR}\n{err}<b>عکس محصول</b>\nعکس‌ها را به‌صورت <b>عکس</b> (نه فایل) بفرست. حداکثر {fa_num(7)} عکس.\nتعداد ثبت‌شده: <b>{fa_num(count)}</b>",
        kb.as_markup(),
    )


def wiz_preview(d: dict, path_names: list[str]) -> Screen:
    lines = [
        f"➕ <b>محصول جدید</b>\n{_progress('preview')}\n{SEPARATOR}",
        "👀 <b>پیش‌نمایش نهایی</b>",
        "",
        f"✨ <b>{esc(truncate(d['name'], 120))}</b>",
        "📍 " + " ‹ ".join(esc(truncate(n, 30)) for n in path_names),
    ]
    if d.get("description"):
        lines.append(esc(truncate(d["description"], 300)))
    lines.append(f"💰 قیمت پایه: <b>{format_price(d['price'])}</b>")
    if d.get("variants"):
        for v in d["variants"]:
            po = format_price(v["price_override"]) if v.get("price_override") else format_price(d["price"])
            lines.append(f"▫️ {esc(v['title'])} · <code>{esc(v['sku'])}</code> · {po} · {fa_num(v['stock'])} عدد")
    else:
        lines.append(f"🏷 <code>{esc(d['sku'])}</code> · موجودی {fa_num(d['stock'])} عدد")
    lines.append(f"🖼 عکس: {fa_num(len(d.get('images', [])))}")
    lines.append(f"⭐ ویژه: {'✓' if d.get('featured') else '—'}   🔥 پرفروش: {'✓' if d.get('bestseller') else '—'}")
    kb = InlineKeyboardBuilder()
    kb.row(_b(f"⭐ ویژه {'✓' if d.get('featured') else ''}", AdmWiz(a="fe").pack()), _b(f"🔥 پرفروش {'✓' if d.get('bestseller') else ''}", AdmWiz(a="bs").pack()))
    kb.row(_b("✅ ثبت و انتشار", AdmWiz(a="pub").pack()))
    kb.row(_b("💾 ثبت به‌صورت پیش‌نویس (مخفی)", AdmWiz(a="draft").pack()))
    kb.row(_b("‹ مرحله قبل", AdmWiz(a="back").pack()), _b("✖️ لغو و خروج", AdmWiz(a="cancel").pack()))
    text = "\n".join(lines)
    if len(text) > 1000:  # photo captions are limited to 1024 characters
        text = text[:990].rsplit("\n", 1)[0] + "\n…"
    return Screen(text, kb.as_markup(), photo=(d.get("images") or [[None]])[0][0])


def low_stock_screen(rows: list[tuple[Product, ProductVariant]]) -> Screen:
    kb = InlineKeyboardBuilder()
    if not rows:
        kb.row(*_home_row())
        return Screen(f"📉 <b>موجودی کم</b>\n{SEPARATOR}\n✅ همه‌ی مدل‌ها موجودی کافی دارند.", kb.as_markup())
    lines = [f"📉 <b>موجودی کم</b>\n{SEPARATOR}"]
    for p, v in rows:
        avail = max(v.stock - v.reserved, 0)
        title = f" / {v.title}" if v.title else ""
        lines.append(
            f"{_stock_badge(v)} <b>{esc(truncate(p.name, 40))}</b>{esc(title)}\n"
            f"    قابل فروش: {fa_num(avail)} · هشدار ≤ {fa_num(v.low_stock_threshold)}"
        )
        kb.row(_b(f"{_stock_badge(v)} {truncate(p.name, 26)}{truncate(title, 14)}", AdmProd(a="sv", id=p.id, x=v.id).pack()))
    kb.row(*_home_row())
    return Screen("\n".join(lines), kb.as_markup())


# ---------------------------------------------------------------- shipping methods (owner)


def shipping_list(methods: list) -> Screen:
    from app.bot.callbacks import AdmShip

    kb = InlineKeyboardBuilder()
    lines = [f"🚚 <b>روش‌های ارسال</b>\n{SEPARATOR}"]
    for m in methods:
        state = "🟢" if m.is_active else "⚪️"
        fee = "رایگان" if m.fee == 0 else format_price(m.fee)
        lines.append(f"{state} {esc(m.icon)} <b>{esc(m.name)}</b> — {fee}")
        kb.row(_b(f"{state} {m.icon} {truncate(m.name, 28)}", AdmShip(a="o", id=m.id).pack()))
    if not methods:
        lines.append("روشی ثبت نشده است.")
    kb.row(_b("➕ روش جدید (ماهکس، حضوری، …)", AdmShip(a="new").pack()))
    kb.row(*_home_row())
    return Screen("\n".join(lines), kb.as_markup())


def shipping_card(m, notice: str | None = None) -> Screen:
    from app.bot.callbacks import AdmShip

    fee = "رایگان" if m.fee == 0 else format_price(m.fee)
    lines = [
        f"{esc(m.icon)} <b>{esc(m.name)}</b>\n{SEPARATOR}",
        f"وضعیت: {'🟢 فعال' if m.is_active else '⚪️ غیرفعال (مشتری نمی‌بیند)'}",
        f"💰 هزینه: <b>{fee}</b>",
        f"🎁 ارسال رایگان از: {format_price(m.free_above) if m.free_above else '—'}",
        f"📍 نیاز به آدرس: {'بله' if m.requires_address else 'خیر (تحویل حضوری)'}",
        f"📝 توضیح: {esc(m.description) if m.description else '—'}",
    ]
    if notice:
        lines += ["", notice]
    kb = InlineKeyboardBuilder()
    kb.row(_b("✏️ نام", AdmShip(a="fn", id=m.id).pack()), _b("💰 هزینه", AdmShip(a="ff", id=m.id).pack()))
    kb.row(_b("🎁 سقف رایگان", AdmShip(a="fa", id=m.id).pack()), _b("📝 توضیح", AdmShip(a="fd", id=m.id).pack()))
    kb.row(_b("🔣 ایموجی", AdmShip(a="fi", id=m.id).pack()), _b("📍 نیاز به آدرس", AdmShip(a="fq", id=m.id).pack()))
    kb.row(_b("👁 غیرفعال کن" if m.is_active else "👁 فعال کن", AdmShip(a="tg", id=m.id).pack()))
    kb.row(_b("🗑 حذف", AdmShip(a="dl", id=m.id).pack()))
    kb.row(_b("‹ روش‌های ارسال", AdmShip(a="o", id=0).pack()), *_home_row())
    return Screen("\n".join(lines), kb.as_markup())

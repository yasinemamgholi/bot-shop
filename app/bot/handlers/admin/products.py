"""Product screens: lists, card, price change, stock, edits, flags, archive, images, variants.

Every action is permission-checked twice: here (cheap UI gate, `need_any`) and in
`AdminCatalogService` (authoritative, reads the database).
"""
import html
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import AdmList, AdmNav, AdmProd
from app.bot.handlers.admin.common import CATALOG_READ, catalog, leave_input, need_any, product_card, variant_of
from app.bot.handlers.admin.panel import category_input
from app.bot.keyboards.reply.main_menu import MENU_BUTTONS
from app.bot.states.admin import AdminInput
from app.bot.views import admin as view
from app.core.exceptions import InvalidInput
from app.core.permissions import Permission as P
from app.services.admin import validation as val
from app.services.admin.catalog import AdminCatalogService
from app.services.rbac import RbacService
from app.utils.formatters import fa_num, format_price
from app.utils.message_manager import show

router = Router(name="admin_products")


# ----------------------------------------------------------------------------- lists


@router.callback_query(AdmList.filter())
async def open_list(
    query: CallbackQuery, callback_data: AdmList, session: AsyncSession, rbac: RbacService,
    permissions: frozenset[P], state: FSMContext,
) -> None:
    need_any(permissions, *CATALOG_READ)
    if callback_data.ar:
        need_any(permissions, P.PRODUCT_DELETE)
    svc = catalog(session, rbac)
    data = await state.get_data()
    search = data.get("admin_query") if callback_data.q else None
    if callback_data.q and not search:  # FSM expired: fall back to the full list
        callback_data = AdmList()
    cat = callback_data.c or None
    page = await svc.list_products(cat, query=search, archived=bool(callback_data.ar), page=callback_data.p)
    if search:
        title = f"🔎 <b>نتیجه برای «{html.escape(search[:40])}»</b>"
    elif callback_data.ar:
        title = "🗄 <b>بایگانی</b>"
    elif cat:
        c = await svc.get_category(cat)
        title = f"🗂 <b>{html.escape(c.icon)} {html.escape(c.name[:60])}</b>"
    else:
        title = "📋 <b>همه محصولات</b>"
    await state.update_data(last_list=callback_data.pack())
    await show(query, view.product_list(page, callback_data, title))


@router.callback_query(AdmNav.filter(F.to == "plist"))
async def back_to_list(
    query: CallbackQuery, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], state: FSMContext,
) -> None:
    raw = (await state.get_data()).get("last_list")
    try:
        flt = AdmList.unpack(raw) if raw else AdmList()
    except Exception:  # noqa: BLE001 - corrupted/old FSM payload
        flt = AdmList()
    await open_list(query, flt, session, rbac, permissions, state)


# ----------------------------------------------------------------------------- actions


@dataclass(slots=True)
class Ctx:
    query: CallbackQuery
    svc: AdminCatalogService
    permissions: frozenset[P]
    state: FSMContext
    pid: int
    x: int

    @property
    def actor(self) -> int:
        return self.query.from_user.id

    async def card(self, notice: str | None = None) -> None:
        await leave_input(self.state)
        await show(self.query, await product_card(self.svc, self.pid, self.permissions, notice))

    async def ask(self, kind: str, title: str, prompt: str, back: str, vid: int = 0) -> None:
        await self.state.set_state(AdminInput.value)
        await self.state.update_data(k=kind, pid=self.pid, vid=vid)
        await show(self.query, view.ask_value(title, prompt, back))


Action = Callable[[Ctx], Awaitable[None]]


async def _open(c: Ctx) -> None:
    await c.card()


async def _price_menu(c: Ctx) -> None:
    await leave_input(c.state)
    product, variants, _ = await c.svc.get_product(c.pid)
    await show(c.query, view.price_menu(product, variants))


async def _price_base(c: Ctx) -> None:
    product, _, _ = await c.svc.get_product(c.pid)
    await leave_input(c.state)
    await c.state.set_state(AdminInput.value)
    await c.state.update_data(k="pb", pid=c.pid, vid=0)
    await show(c.query, view.ask_price(product, None))


async def _price_variant(c: Ctx) -> None:
    product, _, _ = await c.svc.get_product(c.pid)
    variant = await variant_of(c.svc, c.pid, c.x)
    await leave_input(c.state)
    await c.state.set_state(AdminInput.value)
    await c.state.update_data(k="pv", pid=c.pid, vid=c.x)
    await show(c.query, view.ask_price(product, variant))


async def _stock_menu(c: Ctx) -> None:
    await leave_input(c.state)
    product, variants, _ = await c.svc.get_product(c.pid)
    await show(c.query, view.stock_menu(product, variants))


async def _variant_stock(c: Ctx, notice: str | None = None) -> None:
    await leave_input(c.state)
    product, _, _ = await c.svc.get_product(c.pid)
    variant = await variant_of(c.svc, c.pid, c.x)
    await show(c.query, view.variant_stock(product, variant, notice))


def _stock_ask(kind: str, title: str, prompt: str) -> Action:
    async def run(c: Ctx) -> None:
        await variant_of(c.svc, c.pid, c.x)
        await c.ask(kind, title, prompt, AdmProd(a="sv", id=c.pid, x=c.x).pack(), vid=c.x)

    return run


async def _toggle_variant(c: Ctx) -> None:
    variant = await variant_of(c.svc, c.pid, c.x)
    await c.svc.set_variant_active(c.actor, variant.id, not variant.is_active)
    await _variant_stock(c)


async def _toggle_flag(c: Ctx, field: str) -> None:
    product, _, _ = await c.svc.get_product(c.pid)
    await c.svc.set_flags(c.actor, c.pid, **{field: not getattr(product, field)})
    await c.card()


async def _edit_menu(c: Ctx) -> None:
    await leave_input(c.state)
    product, _, _ = await c.svc.get_product(c.pid)
    await show(c.query, view.edit_menu(product))


async def _edit_name(c: Ctx) -> None:
    await c.ask("en", "✏️ <b>نام جدید</b>", "نام جدید محصول را بنویس:", AdmProd(a="ed", id=c.pid).pack())


async def _edit_desc(c: Ctx) -> None:
    await c.ask(
        "ee", "📝 <b>توضیحات جدید</b>",
        f"توضیحات را بنویس (حداکثر {fa_num(val.DESC_MAX)} حرف):", AdmProd(a="ed", id=c.pid).pack(),
    )


async def _clear_desc(c: Ctx) -> None:
    await c.svc.edit_product_text(c.actor, c.pid, clear_description=True)
    await _edit_menu(c)


async def _ask_archive(c: Ctx) -> None:
    product, _, _ = await c.svc.get_product(c.pid)
    await show(c.query, view.confirm_action(
        "🗑 <b>حذف محصول</b>",
        f"«{html.escape(product.name[:80])}» از دید مشتریان پنهان و بایگانی می‌شود.\n"
        "سابقه سفارش‌ها حفظ می‌شود و هر زمان می‌توانی آن را بازگردانی کنی.",
        "🗑 بله، بایگانی شود", AdmProd(a="ary", id=c.pid).pack(), AdmProd(a="o", id=c.pid).pack(),
    ))


async def _archive(c: Ctx) -> None:
    await c.svc.archive_product(c.actor, c.pid)
    await c.card("🗄 محصول بایگانی شد.")


async def _restore(c: Ctx) -> None:
    await c.svc.restore_product(c.actor, c.pid)
    await c.card("♻️ بازگردانی شد. محصول فعلاً مخفی است؛ با «👁 نمایش بده» منتشرش کن.")


async def _images_menu(c: Ctx) -> None:
    await leave_input(c.state)
    product, _, _ = await c.svc.get_product(c.pid)
    await show(c.query, view.images_menu(product, await c.svc.list_images(c.pid)))


async def _image_add(c: Ctx) -> None:
    await c.svc.get_product(c.pid)
    await c.state.set_state(AdminInput.photo)
    await c.state.update_data(k="ia", pid=c.pid)
    await show(c.query, view.ask_value("🖼 <b>افزودن عکس</b>", "عکس را به‌صورت <b>عکس</b> (نه فایل) بفرست.", AdmProd(a="im", id=c.pid).pack()))


async def _image_remove(c: Ctx) -> None:
    await c.svc.remove_image(c.actor, c.pid, c.x)
    await _images_menu(c)


async def _variant_add(c: Ctx) -> None:
    await c.ask(
        "av", "➕ <b>مدل جدید</b>",
        "این‌طور بنویس (قیمت اختیاری است):\n<code>عنوان | SKU | موجودی | قیمت</code>\n"
        "مثال: <code>آبی / L | SH-42-BLU-L | 10 | 1350000</code>",
        AdmProd(a="o", id=c.pid).pack(),
    )


async def _confirm_price(c: Ctx) -> None:
    """Apply the price the admin confirmed. The button carries the target ids and the FSM
    holds the amount; both must match, and the price must not have changed meanwhile."""
    data = await c.state.get_data()
    kind, vid, new, shown_old = data.get("k"), int(data.get("vid", 0)), int(data.get("new", 0)), int(data.get("old", 0))
    if (
        await c.state.get_state() != AdminInput.confirm.state
        or kind not in ("pb", "pv")
        or int(data.get("pid", 0)) != c.pid
        or (kind == "pv" and vid != c.x)
    ):
        await c.query.answer("این تأییدیه منقضی شده است؛ دوباره قیمت را وارد کن.", show_alert=True)
        return
    product, _, _ = await c.svc.get_product(c.pid)
    if kind == "pb":
        old = product.base_price
        if old != shown_old:
            raise InvalidInput(fa="⚠️ قیمت در این فاصله تغییر کرده است. دوباره قیمت را وارد کن.")
        await c.svc.change_price(c.actor, c.pid, new)
        note = f"✅ قیمت پایه تغییر کرد:\n{format_price(old)} ← <b>{format_price(new)}</b>"
    else:
        variant = await variant_of(c.svc, c.pid, vid)
        old = variant.price_override
        if (old or 0) != shown_old:
            raise InvalidInput(fa="⚠️ قیمت در این فاصله تغییر کرده است. دوباره قیمت را وارد کن.")
        await c.svc.change_variant_price(c.actor, vid, new or None)
        now = format_price(new) if new else "طبق قیمت پایه"
        note = (
            f"✅ قیمت مدل «{html.escape(variant.title or 'پیش‌فرض')}» تغییر کرد:\n"
            f"{format_price(old) if old else 'طبق قیمت پایه'} ← <b>{now}</b>"
        )
    await c.card(note)


EDIT, STOCK, DELETE, READ = {P.PRODUCT_EDIT}, {P.INVENTORY_MANAGE}, {P.PRODUCT_DELETE}, set(CATALOG_READ)

ACTIONS: dict[str, tuple[set[P], Action]] = {
    "o": (READ, _open),
    "pr": (EDIT, _price_menu), "pb": (EDIT, _price_base), "pv": (EDIT, _price_variant),
    "st": (STOCK, _stock_menu), "sv": (STOCK, _variant_stock),
    "s+": (STOCK, _stock_ask("s+", "➕ <b>افزودن موجودی</b>", "چند عدد اضافه شود؟")),
    "s-": (STOCK, _stock_ask("s-", "➖ <b>کاهش موجودی</b>", "چند عدد کم شود؟")),
    "s=": (STOCK, _stock_ask("s=", "🎯 <b>تنظیم موجودی</b>", "موجودی دقیق جدید را بنویس:")),
    "sh": (STOCK, _stock_ask("sh", "⚠️ <b>آستانه هشدار</b>", "وقتی قابل‌فروش از این عدد کمتر یا مساوی شد هشدار بده:")),
    "vt": (EDIT, _toggle_variant),
    "ta": (EDIT, lambda c: _toggle_flag(c, "is_active")),
    "tf": (EDIT, lambda c: _toggle_flag(c, "is_featured")),
    "tb": (EDIT, lambda c: _toggle_flag(c, "is_bestseller")),
    "ed": (EDIT, _edit_menu), "en": (EDIT, _edit_name), "ee": (EDIT, _edit_desc), "ec": (EDIT, _clear_desc),
    "ar": (DELETE, _ask_archive), "ary": (DELETE, _archive), "rs": (DELETE, _restore),
    "im": (EDIT, _images_menu), "ia": (EDIT, _image_add), "ir": (EDIT, _image_remove),
    "av": (EDIT, _variant_add), "py": (EDIT, _confirm_price),
}


@router.callback_query(AdmProd.filter())
async def product_action(
    query: CallbackQuery, callback_data: AdmProd, session: AsyncSession, rbac: RbacService,
    permissions: frozenset[P], state: FSMContext,
) -> None:
    entry = ACTIONS.get(callback_data.a)
    if entry is None:
        await query.answer()
        return
    needed, fn = entry
    need_any(permissions, *needed)
    if callback_data.a not in ("rs", "ary"):
        product, _, _ = await catalog(session, rbac).get_product(callback_data.id)
        if product.archived_at is not None:
            need_any(permissions, P.PRODUCT_DELETE)  # archived items are visible only to those who can restore
            if callback_data.a != "o":
                raise InvalidInput(fa="⚠️ محصول بایگانی‌شده است؛ ابتدا آن را بازگردانی کن.")
    await fn(Ctx(query, catalog(session, rbac), permissions, state, callback_data.id, callback_data.x))


# ----------------------------------------------------------------------------- text input


async def _after_price_input(message: Message, svc: AdminCatalogService, state: FSMContext, kind: str, pid: int, vid: int) -> None:
    raw = message.text or ""
    amount = val.parse_amount(raw)
    product, _, _ = await svc.get_product(pid)
    if kind == "pb":
        new = val.validate_price(amount)
        variant, old, new_eff = None, product.base_price, new
    else:
        variant = await variant_of(svc, pid, vid)
        new = None if amount == 0 else val.validate_price(amount)
        old, new_eff = variant.price_override, new
    if (new_eff or 0) == (old or 0):
        raise InvalidInput(fa="ℹ️ این همان قیمت فعلی است؛ عدد دیگری بنویس.")
    await state.set_state(AdminInput.confirm)
    await state.update_data(k=kind, pid=pid, vid=vid, new=new or 0, old=old or 0)
    await show(message, view.confirm_price(product, variant, old, new, product.base_price))


@router.message(AdminInput.value, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def got_value(
    message: Message, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], state: FSMContext,
) -> None:
    data = await state.get_data()
    kind, pid, vid = data.get("k"), int(data.get("pid", 0)), int(data.get("vid", 0))
    svc = catalog(session, rbac)
    actor = message.from_user.id
    text = message.text or ""

    if kind in ("cn", "cr"):
        need_any(permissions, P.CATEGORY_MANAGE)
        await category_input(message, session, rbac, state, kind, pid)
        return
    if kind in ("pb", "pv"):
        need_any(permissions, P.PRODUCT_EDIT)
        await _after_price_input(message, svc, state, kind, pid, vid)
        return
    if kind in ("s+", "s-", "s=", "sh"):
        need_any(permissions, P.INVENTORY_MANAGE)
        variant = await variant_of(svc, pid, vid)
        amount = val.parse_amount(text)
        if kind == "s+":
            await svc.adjust_stock(actor, vid, delta=val.validate_quantity(amount), reason="admin_add")
            note = f"✅ {fa_num(amount)} عدد اضافه شد."
        elif kind == "s-":
            await svc.adjust_stock(actor, vid, delta=-val.validate_quantity(amount), reason="admin_remove")
            note = f"✅ {fa_num(amount)} عدد کم شد."
        elif kind == "s=":
            await svc.adjust_stock(actor, vid, set_to=amount, reason="admin_set")
            note = f"✅ موجودی روی {fa_num(amount)} تنظیم شد."
        else:
            await svc.set_low_stock_threshold(actor, vid, amount)
            note = f"✅ آستانه هشدار روی {fa_num(amount)} تنظیم شد."
        await leave_input(state)
        product, _, _ = await svc.get_product(pid)
        await show(message, view.variant_stock(product, await svc.get_variant(variant.id), note))
        return
    if kind in ("en", "ee"):
        need_any(permissions, P.PRODUCT_EDIT)
        if kind == "en":
            await svc.edit_product_text(actor, pid, name=text)
        else:
            await svc.edit_product_text(actor, pid, description=text)
        await leave_input(state)
        await show(message, await product_card(svc, pid, permissions, "✅ ذخیره شد."))
        return
    if kind == "av":
        need_any(permissions, P.PRODUCT_EDIT)
        parts = [p.strip() for p in text.split("|")]
        if not 3 <= len(parts) <= 4:
            raise InvalidInput(fa="⚠️ قالب درست: <code>عنوان | SKU | موجودی | قیمت</code> (قیمت اختیاری)")
        stock = val.parse_amount(parts[2])
        price = val.parse_amount(parts[3]) if len(parts) == 4 and parts[3] else None
        await svc.add_variant(actor, pid, title=parts[0], sku=parts[1], stock=stock, price_override=price)
        await leave_input(state)
        await show(message, await product_card(svc, pid, permissions, "✅ مدل اضافه شد."))
        return
    await state.set_state(None)  # unknown/stale kind: do not keep the admin trapped


@router.message(AdminInput.photo, F.photo)
async def got_photo(
    message: Message, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], state: FSMContext,
) -> None:
    need_any(permissions, P.PRODUCT_EDIT)
    pid = int((await state.get_data()).get("pid", 0))
    svc = catalog(session, rbac)
    photo = message.photo[-1]
    await svc.add_image(message.from_user.id, pid, photo.file_id, photo.file_unique_id)
    await state.set_state(None)
    product, _, _ = await svc.get_product(pid)
    await show(message, view.images_menu(product, await svc.list_images(pid)))


@router.message(StateFilter(AdminInput.photo), ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def photo_expected(message: Message) -> None:
    await message.answer("⚠️ لطفاً یک <b>عکس</b> بفرست (نه فایل یا متن).")


@router.message(StateFilter(AdminInput.value), ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def text_expected(message: Message) -> None:
    await message.answer("⚠️ لطفاً پاسخ را به‌صورت <b>متن</b> بنویس یا «انصراف» را بزن.")


@router.message(StateFilter(AdminInput.confirm), ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def confirm_with_buttons(message: Message) -> None:
    await message.answer("👆 لطفاً با دکمه‌های «تأیید» یا «انصراف» پیام بالا تصمیم بگیر.")

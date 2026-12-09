"""Admin entry point, navigation, low-stock view, search and category management."""
import html

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import AdmCat, AdmList, AdmNav, AdmPick
from app.bot.handlers.admin.common import CATALOG_READ, catalog, leave_input, need_any, product_card
from app.bot.keyboards.reply.main_menu import MENU_BUTTONS
from app.bot.states.admin import AdminInput, ProductSearch
from app.bot.views import admin as view
from app.core.exceptions import Conflict, DomainError, InvalidInput
from app.core.permissions import Permission as P
from app.services.admin import validation as val
from app.services.rbac import RbacService
from app.utils.message_manager import Screen, show

router = Router(name="admin_panel")


async def _awaiting(session: AsyncSession) -> int:
    from sqlalchemy import func, select

    from app.db.models import Order
    return await session.scalar(select(func.count()).select_from(Order).where(Order.status == "awaiting_review")) or 0


async def panel_screen(session: AsyncSession, rbac: RbacService, permissions: frozenset[P], is_owner: bool) -> Screen:
    low = 0
    if permissions & {P.PRODUCT_VIEW, P.INVENTORY_MANAGE}:
        low = len(await catalog(session, rbac).low_stock(100))
    awaiting = 0
    if permissions & {P.ORDER_VIEW, P.ORDER_MANAGE, P.PAYMENT_VIEW, P.PAYMENT_VERIFY}:
        awaiting = await _awaiting(session)
    return view.panel(permissions, is_owner, low, awaiting)


@router.message(Command("admin"))
async def cmd_admin(
    message: Message, permissions: frozenset[P], is_owner: bool, session: AsyncSession,
    rbac: RbacService, state: FSMContext,
) -> None:
    # Non-staff get no reply at all, so the panel's existence is not revealed.
    if not permissions:
        return
    await state.clear()
    await show(message, await panel_screen(session, rbac, permissions, is_owner))


@router.callback_query(AdmNav.filter(F.to == "noop"))
async def nav_noop(query: CallbackQuery) -> None:
    await query.answer()


@router.callback_query(AdmNav.filter(F.to.in_({"home", "cancel"})))
async def nav_home(
    query: CallbackQuery, session: AsyncSession, rbac: RbacService, permissions: frozenset[P],
    is_owner: bool, state: FSMContext,
) -> None:
    await state.clear()
    await show(query, await panel_screen(session, rbac, permissions, is_owner))


@router.callback_query(AdmNav.filter(F.to == "prod"))
async def nav_products(
    query: CallbackQuery, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], state: FSMContext,
) -> None:
    need_any(permissions, *CATALOG_READ)
    await leave_input(state)
    archived = (
        (await catalog(session, rbac).list_products(archived=True)).total if P.PRODUCT_DELETE in permissions else 0
    )
    await show(query, view.products_menu(permissions, archived))


@router.callback_query(AdmNav.filter(F.to == "low"))
async def nav_low(query: CallbackQuery, session: AsyncSession, rbac: RbacService, permissions: frozenset[P]) -> None:
    need_any(permissions, P.PRODUCT_VIEW, P.INVENTORY_MANAGE)
    await show(query, view.low_stock_screen(await catalog(session, rbac).low_stock(20)))


# ----------------------------------------------------------------------------- search


@router.callback_query(AdmNav.filter(F.to == "psearch"))
async def ask_search(query: CallbackQuery, state: FSMContext, permissions: frozenset[P]) -> None:
    need_any(permissions, *CATALOG_READ)
    await leave_input(state)
    await state.set_state(ProductSearch.query)
    await show(query, view.ask_value(
        "🔎 <b>جست‌وجوی محصول</b>", "نام یا کد کالا (SKU) را بنویس:", AdmNav(to="prod").pack()
    ))


@router.message(ProductSearch.query, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def got_search(
    message: Message, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], state: FSMContext,
) -> None:
    need_any(permissions, *CATALOG_READ)
    q = " ".join((message.text or "").split())[:100]
    if len(q) < 2:
        await message.answer("⚠️ حداقل ۲ حرف بنویس.")
        return
    flt = AdmList(q=1)
    await state.set_state(None)
    await state.update_data(admin_query=q, last_list=flt.pack())
    page = await catalog(session, rbac).list_products(query=q, page=1)
    await show(message, view.product_list(page, flt, f"🔎 <b>نتیجه برای «{html.escape(q[:40])}»</b>"))


# ----------------------------------------------------------------------------- categories


async def _cat_screen(session: AsyncSession, rbac: RbacService, cid: int) -> Screen:
    svc = catalog(session, rbac)
    parent = None if cid == 0 else await svc.get_category(cid)
    children = await svc.list_categories(parent.id if parent else None)
    path = await svc.category_path_names(cid) if parent else []
    can_add = parent is None or await svc.category_depth_ok_for_children(parent.id)
    return view.categories_manage(parent, children, path, can_add)


@router.callback_query(AdmNav.filter(F.to == "cat"))
async def nav_categories(
    query: CallbackQuery, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], state: FSMContext,
) -> None:
    need_any(permissions, P.CATEGORY_MANAGE)
    await leave_input(state)
    await show(query, await _cat_screen(session, rbac, 0))


@router.callback_query(AdmCat.filter(F.a == "o"))
async def cat_open(
    query: CallbackQuery, callback_data: AdmCat, session: AsyncSession, rbac: RbacService,
    permissions: frozenset[P], state: FSMContext,
) -> None:
    need_any(permissions, P.CATEGORY_MANAGE)
    await leave_input(state)
    await show(query, await _cat_screen(session, rbac, callback_data.id))


@router.callback_query(AdmCat.filter(F.a.in_({"new", "rn"})))
async def cat_ask(query: CallbackQuery, callback_data: AdmCat, state: FSMContext, permissions: frozenset[P]) -> None:
    need_any(permissions, P.CATEGORY_MANAGE)
    new = callback_data.a == "new"
    await state.set_state(AdminInput.value)
    await state.update_data(k="cn" if new else "cr", pid=callback_data.id)
    if new:
        title = "➕ <b>دسته جدید</b>"
        prompt = "نام دسته را بنویس. اگر خواستی ایموجی هم بگذار:\n<code>پوشاک | 👕</code>"
    else:
        title, prompt = "✏️ <b>تغییر نام دسته</b>", "نام جدید دسته را بنویس:"
    await show(query, view.ask_value(title, prompt, AdmCat(a="o", id=callback_data.id).pack()))


@router.callback_query(AdmCat.filter(F.a == "tg"))
async def cat_toggle(
    query: CallbackQuery, callback_data: AdmCat, session: AsyncSession, rbac: RbacService, permissions: frozenset[P],
) -> None:
    need_any(permissions, P.CATEGORY_MANAGE)
    svc = catalog(session, rbac)
    cat = await svc.get_category(callback_data.id)
    await svc.set_category_active(query.from_user.id, cat.id, not cat.is_active)
    await show(query, await _cat_screen(session, rbac, cat.id))


@router.callback_query(AdmCat.filter(F.a == "dl"))
async def cat_ask_delete(
    query: CallbackQuery, callback_data: AdmCat, session: AsyncSession, rbac: RbacService, permissions: frozenset[P],
) -> None:
    need_any(permissions, P.CATEGORY_MANAGE)
    cat = await catalog(session, rbac).get_category(callback_data.id)
    await show(query, view.confirm_action(
        "🗑 <b>حذف دسته</b>",
        f"دسته «{html.escape(cat.name[:60])}» حذف شود؟\nفقط دسته‌ی خالی حذف می‌شود.",
        "🗑 بله، حذف شود", AdmCat(a="dly", id=cat.id).pack(), AdmCat(a="o", id=cat.id).pack(),
    ))


@router.callback_query(AdmCat.filter(F.a == "dly"))
async def cat_delete(
    query: CallbackQuery, callback_data: AdmCat, session: AsyncSession, rbac: RbacService, permissions: frozenset[P],
) -> None:
    need_any(permissions, P.CATEGORY_MANAGE)
    svc = catalog(session, rbac)
    cat = await svc.get_category(callback_data.id)
    parent = cat.parent_id or 0
    await svc.delete_category(query.from_user.id, cat.id)
    await show(query, await _cat_screen(session, rbac, parent))


async def category_input(
    message: Message, session: AsyncSession, rbac: RbacService, state: FSMContext, kind: str, cid: int
) -> None:
    """Text answer for 'new category' (kind cn) or 'rename category' (kind cr)."""
    svc = catalog(session, rbac)
    actor = message.from_user.id
    text = message.text or ""
    if kind == "cn":
        name, _, icon = text.partition("|")
        await svc.create_category(actor, name, icon.strip() or "📁", cid or None)
    else:
        await svc.rename_category(actor, cid, text)
    await leave_input(state)
    await show(message, await _cat_screen(session, rbac, cid))


# ----------------------------------------------------------------------------- category picker


@router.callback_query(AdmPick.filter(F.a == "o"))
async def pick_open(
    query: CallbackQuery, callback_data: AdmPick, session: AsyncSession, rbac: RbacService,
    permissions: frozenset[P], state: FSMContext,
) -> None:
    purpose = callback_data.p
    needs = {"w": {P.PRODUCT_CREATE}, "f": CATALOG_READ, "m": {P.PRODUCT_EDIT}}
    if purpose not in needs:
        await query.answer()
        return
    need_any(permissions, *needs[purpose])
    svc = catalog(session, rbac)
    parent = None if callback_data.id == 0 else await svc.get_category(callback_data.id)
    if purpose == "w":
        from app.bot.handlers.admin.wizard import start_wizard

        data = await state.get_data()
        if "wiz" not in data or callback_data.pid == 0 and parent is None and not data.get("wiz", {}).get("name"):
            await start_wizard(state)
    children = await svc.list_categories(parent.id if parent else None, include_inactive=purpose == "f")
    if purpose != "f":
        children = [c for c in children if c.is_active]
    path = await svc.category_path_names(parent.id) if parent else []
    selectable = purpose == "f" or not await svc.list_categories(parent.id if parent else None, include_inactive=True)
    await show(query, view.category_picker(purpose, parent, children, path, callback_data.pid, selectable))


@router.callback_query(AdmPick.filter(F.a == "s"))
async def pick_select(
    query: CallbackQuery, callback_data: AdmPick, session: AsyncSession, rbac: RbacService,
    permissions: frozenset[P], state: FSMContext,
) -> None:
    svc = catalog(session, rbac)
    purpose = callback_data.p
    if purpose == "f":
        need_any(permissions, *CATALOG_READ)
        flt = AdmList(c=callback_data.id)
        cat = await svc.get_category(callback_data.id)
        page = await svc.list_products(callback_data.id, page=1)
        await state.update_data(last_list=flt.pack())
        await show(query, view.product_list(page, flt, f"🗂 <b>{html.escape(cat.icon)} {html.escape(cat.name[:60])}</b>"))
    elif purpose == "m":
        need_any(permissions, P.PRODUCT_EDIT)
        await svc.move_product(query.from_user.id, callback_data.pid, callback_data.id)
        await show(query, await product_card(svc, callback_data.pid, permissions, "✅ محصول منتقل شد."))
    elif purpose == "w":
        need_any(permissions, P.PRODUCT_CREATE)
        from app.bot.handlers.admin.wizard import enter_step, start_wizard

        cat = await svc.get_category(callback_data.id)
        if not cat.is_active:
            raise InvalidInput(fa="⚠️ این دسته غیرفعال است.")
        if "wiz" not in await state.get_data():
            await start_wizard(state)
        await enter_step(query, state, svc, "name", {"category_id": cat.id})
    else:
        await query.answer()


__all__ = ["router", "category_input", "panel_screen", "DomainError", "Conflict"]

import re

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import CatCb, ListCb, Nav, ProdCb, SearchCb
from app.bot.keyboards.reply.main_menu import MENU_BUTTONS, SHOP
from app.core.exceptions import DomainError
from app.bot.views import catalog as view
from app.db.models import User
from app.services.cart import CartPolicy, CartService
from app.services.catalog import (
    CatalogService,
    Scope,
    clean_search_query,
)
from app.utils.formatters import esc, truncate
from app.utils.message_manager import Screen, show

router = Router(name="catalog")
router.message.filter(F.chat.type == "private")

TITLES = {
    Scope.FEATURED: "⭐ <b>محصولات ویژه</b>",
    Scope.BESTSELLER: "🔥 <b>پرفروش‌ترین‌ها</b>",
    Scope.SEARCH: "🔎 <b>نتیجه جست‌وجو</b>",
}


class SearchStates(StatesGroup):
    waiting_query = State()


async def _home(session: AsyncSession) -> Screen:
    svc = CatalogService(session)
    roots = await svc.child_categories(None)
    featured = (await svc.list_products(Scope.FEATURED)).total > 0
    best = (await svc.list_products(Scope.BESTSELLER)).total > 0
    return view.shop_home(roots, featured, best)


# ---------- entry points ----------


@router.message(F.text == SHOP)
@router.message(Command("shop"))
async def open_shop(message: Message, session: AsyncSession, state: FSMContext) -> None:
    await state.clear()
    await show(message, await _home(session))


@router.callback_query(Nav.filter(F.to == "home"))
async def nav_home(query: CallbackQuery, session: AsyncSession, state: FSMContext) -> None:
    await state.clear()
    await show(query, await _home(session))


@router.callback_query(Nav.filter(F.to == "noop"))
async def nav_noop(query: CallbackQuery) -> None:
    await query.answer()


# ---------- categories ----------


@router.callback_query(CatCb.filter())
async def open_category(query: CallbackQuery, callback_data: CatCb, session: AsyncSession) -> None:
    svc = CatalogService(session)
    path = await svc.category_path(callback_data.id)
    if path is None:
        await show(query, view.unavailable())
        return
    children = await svc.child_categories(callback_data.id)
    if children:
        await show(query, view.subcategories(path, children))
    else:
        page = await svc.list_products(Scope.CATEGORY, callback_data.id, callback_data.page)
        title = f"{path[-1].icon} <b>{esc(truncate(path[-1].name, 80))}</b>"
        await show(query, view.product_list(page, Scope.CATEGORY, callback_data.id, title, path))


# ---------- product lists ----------


@router.callback_query(ListCb.filter())
async def open_list(query: CallbackQuery, callback_data: ListCb, session: AsyncSession) -> None:
    try:
        scope = Scope(callback_data.s)
    except ValueError:
        await show(query, view.unavailable())
        return
    if scope is Scope.SEARCH:  # searches use SearchCb; a stale/forged ListCb is not valid
        await show(query, view.unavailable())
        return
    svc = CatalogService(session)
    path = None
    if scope is Scope.CATEGORY:
        path = await svc.category_path(callback_data.sid)
        if path is None:
            await show(query, view.unavailable())
            return
        title = f"{path[-1].icon} <b>{esc(truncate(path[-1].name, 80))}</b>"
    else:
        title = TITLES[scope]
    page = await svc.list_products(scope, callback_data.sid, callback_data.page)
    await show(query, view.product_list(page, scope, callback_data.sid, title, path))


# ---------- product detail ----------


@router.callback_query(ProdCb.filter())
async def open_product(
    query: CallbackQuery, callback_data: ProdCb, session: AsyncSession, user: User, cart_policy: CartPolicy
) -> None:
    svc = CatalogService(session)
    detail = await svc.product_detail(callback_data.id)
    if detail is None:
        await show(query, view.unavailable())
        return
    try:
        scope = Scope(callback_data.s)
    except ValueError:
        scope = Scope.CATEGORY
    carts = CartService(session, cart_policy)
    # A variant id that does not belong to this product is ignored (forged / stale callback).
    chosen = callback_data.v if callback_data.v in {v.id for v in detail.variants} else 0
    if callback_data.buy and chosen:  # idempotent: a second tap on a stale button changes nothing
        try:
            await carts.ensure_in_cart(user.id, chosen)
        except DomainError as exc:
            await query.answer(re.sub(r"<[^>]+>", "", exc.fa or "ممکن نیست"), show_alert=True)
    selected = chosen or (detail.variants[0].id if len(detail.variants) == 1 else 0)
    in_cart = (await carts.quantities(user.id, [selected])).get(selected, 0) if selected else 0
    await show(
        query,
        view.product_detail(
            detail,
            scope,
            callback_data.sid,
            callback_data.page,
            selected_variant=chosen,
            image_index=callback_data.img,
            in_cart=in_cart,
        ),
    )


# ---------- search ----------


@router.callback_query(Nav.filter(F.to == "search"))
async def ask_search(query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(SearchStates.waiting_query)
    await show(query, view.search_prompt())


@router.message(SearchStates.waiting_query, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def receive_search(message: Message, session: AsyncSession, state: FSMContext) -> None:
    q = clean_search_query(message.text or "")
    if q is None:
        await show(message, view.search_too_short())
        return
    # Leave search mode (so later messages are never mistaken for queries) but keep the raw
    # query in FSM data so pagination callbacks stay tiny.
    await state.set_state(None)
    await state.update_data(search_query=message.text.strip())
    page = await CatalogService(session).search(q, 1)
    await show(
        message,
        view.product_list(page, Scope.SEARCH, 0, TITLES[Scope.SEARCH], query_label=message.text.strip()),
    )


@router.callback_query(SearchCb.filter())
async def search_page(
    query: CallbackQuery, callback_data: SearchCb, session: AsyncSession, state: FSMContext
) -> None:
    data = await state.get_data()
    raw = data.get("search_query")
    if not raw:  # FSM expired (e.g. Redis TTL / restart): ask again instead of failing
        await state.set_state(SearchStates.waiting_query)
        await show(query, view.search_prompt())
        return
    page = await CatalogService(session).search(raw, callback_data.page)
    await show(
        query,
        view.product_list(page, Scope.SEARCH, 0, TITLES[Scope.SEARCH], query_label=raw),
    )

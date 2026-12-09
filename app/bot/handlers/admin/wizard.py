"""New-product wizard. Draft data lives in FSM (`wiz`) and is written in ONE service call at
the end, so a cancelled or abandoned wizard never leaves half a product in the database."""
from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import AdmProd, AdmWiz
from app.bot.handlers.admin.common import catalog, need_any, product_card
from app.bot.keyboards.reply.main_menu import MENU_BUTTONS
from app.bot.states.admin import ProductWizard as W
from app.bot.views import admin as view
from app.core.exceptions import DomainError
from app.core.permissions import Permission as P
from app.services.admin import validation as val
from app.services.admin.catalog import AdminCatalogService
from app.services.rbac import RbacService
from app.utils.message_manager import Screen, show

router = Router(name="admin_wizard")

STATE_OF = {
    "category": W.category, "name": W.name, "description": W.description, "price": W.price,
    "variants_choice": W.variants_choice, "sku": W.sku, "stock": W.stock, "v_title": W.v_title,
    "v_sku": W.v_sku, "v_stock": W.v_stock, "v_price": W.v_price, "v_more": W.v_more,
    "photos": W.photos, "preview": W.preview,
}
STEP_OF = {s.state: k for k, s in STATE_OF.items()}


async def start_wizard(state: FSMContext) -> None:
    await state.clear()
    await state.update_data(wiz={"images": [], "variants": [], "featured": False, "bestseller": False})


def _prev(step: str, wiz: dict) -> str:
    if step == "category":
        return "category"
    if step == "stock":
        return "sku"
    if step == "photos":
        return "v_more" if wiz.get("variants") else "stock"
    return {
        "name": "category", "description": "name", "price": "description", "variants_choice": "price",
        "sku": "variants_choice", "v_title": "v_more" if wiz.get("variants") else "variants_choice",
        "v_sku": "v_title", "v_stock": "v_sku", "v_price": "v_stock", "v_more": "v_more", "preview": "photos",
    }[step]


async def _render(step: str, wiz: dict, svc: AdminCatalogService, error: str | None = None) -> Screen:
    if step == "category":
        roots = [c for c in await svc.list_categories(None, include_inactive=False)]
        return view.category_picker("w", None, roots, [])
    if step == "name":
        return view.wiz_ask("name", "نام محصول", "نام محصول را بنویس (۲ تا ۲۰۰ حرف):", error=error)
    if step == "description":
        return view.wiz_ask("description", "توضیحات", "توضیحات محصول را بنویس یا «رد کردن» را بزن.", skip=True, error=error)
    if step == "price":
        return view.wiz_ask("price", "قیمت پایه (تومان)", "مثلاً <code>1250000</code> یا <code>۱٬۲۵۰٬۰۰۰</code>", error=error)
    if step == "variants_choice":
        return view.wiz_variants_choice()
    if step == "sku":
        return view.wiz_ask("variants", "کد کالا (SKU)", "یک کد یکتا بنویس؛ مثال: <code>SH-42-BLK</code>", error=error)
    if step == "stock":
        return view.wiz_ask("variants", "موجودی اولیه", "تعداد موجود در انبار را بنویس (می‌تواند ۰ باشد):", error=error)
    if step == "v_title":
        return view.wiz_ask("variants", "عنوان مدل", "مثلاً <code>قرمز / L</code>", error=error)
    if step == "v_sku":
        return view.wiz_ask("variants", "کد کالای این مدل", "کد یکتا؛ مثال: <code>SH-42-RED-L</code>", error=error)
    if step == "v_stock":
        return view.wiz_ask("variants", "موجودی این مدل", "تعداد موجود را بنویس:", error=error)
    if step == "v_price":
        return view.wiz_ask(
            "variants", "قیمت اختصاصی این مدل", "اگر قیمتش با قیمت پایه فرق دارد بنویس، وگرنه «رد کردن».",
            skip=True, error=error,
        )
    if step == "v_more":
        return view.wiz_variant_more(wiz["variants"])
    if step == "photos":
        return view.wiz_photos(len(wiz["images"]), error)
    names = await svc.category_path_names(wiz["category_id"])
    d = dict(wiz)
    d["images"] = [tuple(i) for i in wiz["images"]]
    return view.wiz_preview(d, names)


async def enter_step(
    target: CallbackQuery | Message, state: FSMContext, svc: AdminCatalogService, step: str,
    updates: dict | None = None, error: str | None = None,
) -> None:
    wiz = (await state.get_data()).get("wiz")
    if wiz is None:  # expired draft
        await state.clear()
        await show(target, view.ask_value("➕ <b>محصول جدید</b>", "این جلسه منقضی شده است. از «📦 محصولات ← ➕ محصول جدید» دوباره شروع کن.", "an:home"))
        return
    wiz.update(updates or {})
    await state.update_data(wiz=wiz)
    await state.set_state(STATE_OF[step])
    await show(target, await _render(step, wiz, svc, error))


def _guard(permissions: frozenset[P]) -> None:
    need_any(permissions, P.PRODUCT_CREATE)


# ----------------------------------------------------------------------------- text steps


async def _on_text(message: Message, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], state: FSMContext) -> None:
    _guard(permissions)
    svc = catalog(session, rbac)
    step = STEP_OF.get(await state.get_state())
    wiz = (await state.get_data()).get("wiz")
    if step is None or wiz is None:
        await enter_step(message, state, svc, "category")
        return
    text = message.text or ""
    try:
        nxt, upd = await _apply(step, text, wiz, svc)
    except DomainError as exc:
        await enter_step(message, state, svc, step, error=exc.fa or "⚠️ ورودی نامعتبر")
        return
    await enter_step(message, state, svc, nxt, upd)


async def _apply(step: str, text: str, wiz: dict, svc: AdminCatalogService) -> tuple[str, dict]:
    if step == "name":
        return "description", {"name": val.validate_name(text)}
    if step == "description":
        return "price", {"description": val.validate_description(text)}
    if step == "price":
        return "variants_choice", {"price": val.validate_price(val.parse_amount(text))}
    if step == "sku":
        return "stock", {"sku": await svc.check_sku_free(text)}
    if step == "stock":
        return "photos", {"stock": val.validate_stock(val.parse_amount(text))}
    if step == "v_title":
        return "v_sku", {"cur": {"title": val.validate_variant_title(text)}}
    if step == "v_sku":
        sku = await svc.check_sku_free(text)
        if any(v["sku"] == sku for v in wiz["variants"]):
            raise DomainError(fa="⚠️ این کد قبلاً برای مدل دیگری در همین محصول وارد شد.")
        cur = dict(wiz.get("cur") or {})
        cur["sku"] = sku
        return "v_stock", {"cur": cur}
    if step == "v_stock":
        cur = dict(wiz.get("cur") or {})
        cur["stock"] = val.validate_stock(val.parse_amount(text))
        return "v_price", {"cur": cur}
    if step == "v_price":
        cur = dict(wiz.get("cur") or {})
        if not {"title", "sku", "stock"} <= cur.keys():
            return "v_title", {"cur": None}
        cur["price_override"] = val.validate_price(val.parse_amount(text))
        return "v_more", {"variants": [*wiz["variants"], cur], "cur": None}
    raise DomainError(fa="⚠️ در این مرحله از دکمه‌ها استفاده کن.")


for _step in ("name", "description", "price", "sku", "stock", "v_title", "v_sku", "v_stock", "v_price"):
    router.message.register(_on_text, StateFilter(STATE_OF[_step]), F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))


@router.message(StateFilter(W.photos), F.photo)
async def got_photo(message: Message, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], state: FSMContext) -> None:
    _guard(permissions)
    svc = catalog(session, rbac)
    wiz = (await state.get_data()).get("wiz")
    if wiz is None:
        await enter_step(message, state, svc, "category")
        return
    photo = message.photo[-1]
    images = wiz["images"]
    if len(images) >= val.MAX_IMAGES:
        await enter_step(message, state, svc, "photos", error=f"⚠️ حداکثر {val.fa_num(val.MAX_IMAGES)} عکس.")
        return
    if any(i[1] == photo.file_unique_id for i in images):
        await enter_step(message, state, svc, "photos", error="⚠️ این عکس قبلاً اضافه شده است.")
        return
    await enter_step(message, state, svc, "photos", {"images": [*images, [photo.file_id, photo.file_unique_id]]})


@router.message(StateFilter(W.photos), ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def photo_expected(message: Message) -> None:
    await message.answer("⚠️ لطفاً <b>عکس</b> بفرست (نه فایل). برای ادامه از دکمه‌ها استفاده کن.")


@router.message(StateFilter(W.category, W.variants_choice, W.v_more, W.preview), ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def use_buttons(message: Message) -> None:
    await message.answer("👆 در این مرحله از دکمه‌های پیام بالا استفاده کن.")


# ----------------------------------------------------------------------------- buttons


@router.callback_query(AdmWiz.filter(F.a == "cancel"))
async def cancel(query: CallbackQuery, state: FSMContext, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], is_owner: bool) -> None:
    from app.bot.handlers.admin.panel import panel_screen

    await state.clear()
    await show(query, await panel_screen(session, rbac, permissions, is_owner))


@router.callback_query(AdmWiz.filter(F.a == "back"))
async def back(query: CallbackQuery, state: FSMContext, session: AsyncSession, rbac: RbacService, permissions: frozenset[P]) -> None:
    _guard(permissions)
    step = STEP_OF.get(await state.get_state())
    wiz = (await state.get_data()).get("wiz")
    svc = catalog(session, rbac)
    if step is None or wiz is None:
        await enter_step(query, state, svc, "category")
        return
    await enter_step(query, state, svc, _prev(step, wiz))


@router.callback_query(AdmWiz.filter(F.a == "skip"), StateFilter(W.description, W.v_price))
async def skip(query: CallbackQuery, state: FSMContext, session: AsyncSession, rbac: RbacService, permissions: frozenset[P]) -> None:
    _guard(permissions)
    svc = catalog(session, rbac)
    wiz = (await state.get_data()).get("wiz") or {}
    if STEP_OF.get(await state.get_state()) == "description":
        await enter_step(query, state, svc, "price", {"description": None})
    else:
        cur = dict(wiz.get("cur") or {})
        if not {"title", "sku", "stock"} <= cur.keys():
            await enter_step(query, state, svc, "v_title", {"cur": None})
            return
        await enter_step(query, state, svc, "v_more", {"variants": [*wiz.get("variants", []), cur], "cur": None})


@router.callback_query(AdmWiz.filter(F.a.in_({"yes", "no"})), StateFilter(W.variants_choice))
async def variants_choice(query: CallbackQuery, callback_data: AdmWiz, state: FSMContext, session: AsyncSession, rbac: RbacService, permissions: frozenset[P]) -> None:
    _guard(permissions)
    svc = catalog(session, rbac)
    await enter_step(query, state, svc, "v_title" if callback_data.a == "yes" else "sku", {"variants": []} if callback_data.a == "no" else None)


@router.callback_query(AdmWiz.filter(F.a == "more"), StateFilter(W.v_more))
async def more(query: CallbackQuery, state: FSMContext, session: AsyncSession, rbac: RbacService, permissions: frozenset[P]) -> None:
    _guard(permissions)
    wiz = (await state.get_data()).get("wiz") or {}
    if len(wiz.get("variants", [])) >= val.MAX_VARIANTS:
        await query.answer(f"حداکثر {val.MAX_VARIANTS} مدل", show_alert=True)
        return
    await enter_step(query, state, catalog(session, rbac), "v_title")


@router.callback_query(AdmWiz.filter(F.a == "done"), StateFilter(W.v_more, W.photos))
async def done(query: CallbackQuery, state: FSMContext, session: AsyncSession, rbac: RbacService, permissions: frozenset[P]) -> None:
    _guard(permissions)
    svc = catalog(session, rbac)
    nxt = "photos" if STEP_OF.get(await state.get_state()) == "v_more" else "preview"
    if nxt == "photos" and not (await state.get_data()).get("wiz", {}).get("variants"):
        await query.answer("حداقل یک مدل لازم است.", show_alert=True)
        return
    await enter_step(query, state, svc, nxt)


@router.callback_query(AdmWiz.filter(F.a == "undo"), StateFilter(W.v_more, W.photos))
async def undo(query: CallbackQuery, state: FSMContext, session: AsyncSession, rbac: RbacService, permissions: frozenset[P]) -> None:
    _guard(permissions)
    wiz = (await state.get_data()).get("wiz") or {}
    if STEP_OF.get(await state.get_state()) == "v_more":
        await enter_step(query, state, catalog(session, rbac), "v_more", {"variants": wiz.get("variants", [])[:-1]})
    else:
        await enter_step(query, state, catalog(session, rbac), "photos", {"images": wiz.get("images", [])[:-1]})


@router.callback_query(AdmWiz.filter(F.a.in_({"fe", "bs"})), StateFilter(W.preview))
async def toggle(query: CallbackQuery, callback_data: AdmWiz, state: FSMContext, session: AsyncSession, rbac: RbacService, permissions: frozenset[P]) -> None:
    _guard(permissions)
    wiz = (await state.get_data()).get("wiz") or {}
    key = "featured" if callback_data.a == "fe" else "bestseller"
    await enter_step(query, state, catalog(session, rbac), "preview", {key: not wiz.get(key)})


@router.callback_query(AdmWiz.filter(F.a.in_({"pub", "draft"})), StateFilter(W.preview))
async def publish(query: CallbackQuery, callback_data: AdmWiz, state: FSMContext, session: AsyncSession, rbac: RbacService, permissions: frozenset[P]) -> None:
    _guard(permissions)
    svc = catalog(session, rbac)
    wiz = (await state.get_data()).get("wiz")
    if wiz is None:
        await enter_step(query, state, svc, "category")
        return
    actor = query.from_user.id
    try:
        product = await svc.create_product(
            actor, category_id=wiz["category_id"], name=wiz["name"], description=wiz.get("description"),
            base_price=wiz["price"], sku=wiz.get("sku"), stock=wiz.get("stock", 0),
            image_file_ids=[tuple(i) for i in wiz["images"]], variants=wiz.get("variants") or [],
            is_featured=wiz.get("featured", False), is_bestseller=wiz.get("bestseller", False),
        )
        if callback_data.a == "draft":
            await svc.set_flags(actor, product.id, is_active=False)
    except DomainError as exc:  # e.g. SKU taken meanwhile: keep the draft, let the admin fix it
        await enter_step(query, state, svc, "preview", error=exc.fa)
        return
    await state.clear()
    note = "✅ محصول ساخته شد و برای مشتریان نمایش داده می‌شود." if callback_data.a == "pub" else "💾 به‌صورت پیش‌نویس (مخفی) ذخیره شد."
    await show(query, await product_card(svc, product.id, permissions, note))


@router.callback_query(AdmWiz.filter(), ~StateFilter(*STATE_OF.values()))
async def stale(query: CallbackQuery) -> None:
    await query.answer("این مرحله منقضی شده است. از منوی محصولات دوباره شروع کن.", show_alert=True)


__all__ = ["router", "start_wizard", "enter_step", "AdmProd"]

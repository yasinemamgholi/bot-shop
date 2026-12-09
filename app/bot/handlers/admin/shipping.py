"""Owner screens for shipping methods: add (Mahex, in-store pickup, ...), edit fee/name, hide
(e.g. stop offering Tipax), delete. Requires STORE_SETTINGS; the service re-checks it."""
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import AdmShip
from app.bot.handlers.admin.common import need_any
from app.bot.keyboards.reply.main_menu import MENU_BUTTONS
from app.bot.states.admin import ShippingInput
from app.bot.views import admin as view
from app.core.exceptions import DomainError, InvalidInput
from app.core.permissions import Permission as P
from app.services.admin import validation as val
from app.services.rbac import RbacService
from app.services.shipping import ShippingService
from app.utils.formatters import esc
from app.utils.message_manager import show

router = Router(name="admin_shipping")

PROMPTS = {
    "fn": ("✏️ <b>نام روش ارسال</b>", "نام جدید را بنویس:"),
    "ff": ("💰 <b>هزینهٔ ارسال</b>", "هزینه را به تومان بنویس (<code>0</code> = رایگان):"),
    "fa": ("🎁 <b>سقف ارسال رایگان</b>", "اگر مبلغ خرید از این عدد بیشتر شد ارسال رایگان شود. برای حذف سقف <code>0</code> بنویس:"),
    "fd": ("📝 <b>توضیح</b>", "توضیح کوتاه برای مشتری (مثلاً زمان تحویل). برای حذف <code>-</code> بنویس:"),
    "fi": ("🔣 <b>ایموجی</b>", "فقط یک ایموجی بفرست؛ مثلاً 🚚"),
}
NEW_FLOW = [  # (field, title, prompt)
    ("name", "نام روش ارسال", "مثلاً: ماهکس، تحویل حضوری، پیک موتوری"),
    ("fee", "هزینه (تومان)", "فقط عدد؛ برای رایگان <code>0</code> بنویس:"),
]


def _svc(session: AsyncSession, rbac: RbacService) -> ShippingService:
    return ShippingService(session, rbac)


async def _list(session, rbac):
    return view.shipping_list(await _svc(session, rbac).all())


@router.callback_query(AdmShip.filter(F.a == "o"))
async def open_method(
    query: CallbackQuery, callback_data: AdmShip, session: AsyncSession, rbac: RbacService,
    permissions: frozenset[P], state: FSMContext,
) -> None:
    need_any(permissions, P.STORE_SETTINGS)
    await state.set_state(None)
    if callback_data.id == 0:
        await show(query, await _list(session, rbac))
    else:
        await show(query, view.shipping_card(await _svc(session, rbac).get(callback_data.id)))


@router.callback_query(AdmShip.filter(F.a.in_({"tg", "fq"})))
async def toggle(
    query: CallbackQuery, callback_data: AdmShip, session: AsyncSession, rbac: RbacService, permissions: frozenset[P],
) -> None:
    need_any(permissions, P.STORE_SETTINGS)
    svc = _svc(session, rbac)
    m = await svc.get(callback_data.id)
    if callback_data.a == "tg":
        m = await svc.set_active(query.from_user.id, m.id, not m.is_active)
    else:
        m = await svc.update(query.from_user.id, m.id, requires_address=not m.requires_address)
    await show(query, view.shipping_card(m))


@router.callback_query(AdmShip.filter(F.a.in_(set(PROMPTS))))
async def ask_field(
    query: CallbackQuery, callback_data: AdmShip, session: AsyncSession, rbac: RbacService,
    permissions: frozenset[P], state: FSMContext,
) -> None:
    need_any(permissions, P.STORE_SETTINGS)
    await _svc(session, rbac).get(callback_data.id)
    await state.set_state(ShippingInput.value)
    await state.update_data(k=callback_data.a, sid=callback_data.id)
    title, prompt = PROMPTS[callback_data.a]
    await show(query, view.ask_value(title, prompt, AdmShip(a="o", id=callback_data.id).pack()))


@router.callback_query(AdmShip.filter(F.a == "new"))
async def new_method(query: CallbackQuery, permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, P.STORE_SETTINGS)
    await state.set_state(ShippingInput.value)
    await state.update_data(k="new", sid=0, draft={})
    title, prompt = NEW_FLOW[0][1], NEW_FLOW[0][2]
    await show(query, view.ask_value(f"➕ <b>{title}</b> (۱ از ۲)", prompt, AdmShip(a="o", id=0).pack()))


@router.callback_query(AdmShip.filter(F.a == "dl"))
async def ask_delete(
    query: CallbackQuery, callback_data: AdmShip, session: AsyncSession, rbac: RbacService, permissions: frozenset[P],
) -> None:
    need_any(permissions, P.STORE_SETTINGS)
    m = await _svc(session, rbac).get(callback_data.id)
    await show(query, view.confirm_action(
        "🗑 <b>حذف روش ارسال</b>",
        f"«{esc(m.name)}» حذف شود؟ سفارش‌های قبلی تغییر نمی‌کنند (نام و هزینه در سفارش ذخیره است).\n"
        "اگر فقط می‌خواهی مشتری نبیند، «غیرفعال کن» را بزن.",
        "🗑 بله، حذف شود", AdmShip(a="dly", id=m.id).pack(), AdmShip(a="o", id=m.id).pack(),
    ))


@router.callback_query(AdmShip.filter(F.a == "dly"))
async def delete(
    query: CallbackQuery, callback_data: AdmShip, session: AsyncSession, rbac: RbacService, permissions: frozenset[P],
) -> None:
    need_any(permissions, P.STORE_SETTINGS)
    await _svc(session, rbac).remove(query.from_user.id, callback_data.id)
    await show(query, await _list(session, rbac))


@router.message(ShippingInput.value, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def got_value(
    message: Message, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], state: FSMContext,
) -> None:
    need_any(permissions, P.STORE_SETTINGS)
    data = await state.get_data()
    kind, sid = data.get("k"), int(data.get("sid", 0))
    svc = _svc(session, rbac)
    actor = message.from_user.id
    text = message.text or ""
    if kind == "new":
        draft = dict(data.get("draft") or {})
        if "name" not in draft:
            draft["name"] = text
            await state.update_data(draft=draft)
            await show(message, view.ask_value(f"➕ <b>{NEW_FLOW[1][1]}</b> (۲ از ۲)", NEW_FLOW[1][2], AdmShip(a="o", id=0).pack()))
            return
        fee = val.parse_amount(text)
        m = await svc.create(actor, name=draft["name"], fee=fee)
        await state.set_state(None)
        await show(message, view.shipping_card(m, "✅ روش ارسال ساخته شد. با «📍 نیاز به آدرس» تحویل حضوری را تنظیم کن."))
        return
    changes: dict
    if kind == "fn":
        changes = {"name": text}
    elif kind == "ff":
        changes = {"fee": val.parse_amount(text)}
    elif kind == "fa":
        amount = val.parse_amount(text)
        changes = {"free_above": amount or None}
    elif kind == "fd":
        changes = {"description": None if text.strip() == "-" else text}
    elif kind == "fi":
        changes = {"icon": text.strip()}
        if not text.strip() or len(text.strip()) > 8 or any(c.isalnum() or c.isspace() or c in "<>&\"'" for c in text.strip()):
            raise InvalidInput(fa="⚠️ فقط یک ایموجی بفرست؛ مثلاً 🚚")
    else:
        await state.set_state(None)
        return
    m = await svc.update(actor, sid, **changes)
    await state.set_state(None)
    await show(message, view.shipping_card(m, "✅ ذخیره شد."))


__all__ = ["router", "DomainError"]

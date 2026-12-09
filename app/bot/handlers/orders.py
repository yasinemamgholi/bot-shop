"""Customer orders: view, receipt upload, cancel. Ownership is enforced by OrderService."""
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import OrdCb
from app.bot.keyboards.reply.main_menu import MENU_BUTTONS, ORDERS
from app.bot.states.orders import ReceiptUpload
from app.bot.views import orders as view
from app.core.settings import get_settings
from app.db.models import Order, User
from app.bot.views.staff_orders import notify_review
from app.services.order_admin import OrderAdminService
from app.services.orders import OrderService
from app.services.rbac import RbacService
from app.utils.notify import safe_send
from app.utils.message_manager import show

router = Router(name="orders")
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.message.chat.type == "private")


def _svc(session: AsyncSession) -> OrderService:
    return OrderService(session)


def _tz():
    return ZoneInfo(get_settings().store_timezone)


async def _card(session: AsyncSession, user: User, number: int, notice: str | None = None):
    order, payment = await _svc(session).get_for_user(user.id, number)
    return view.order_card(order, payment, notice, _tz())


async def _list(session: AsyncSession, user: User):
    rows = (await session.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.id.desc()).limit(10))).all()
    return view.order_list(list(rows))


@router.message(F.text == ORDERS)
async def my_orders(message: Message, user: User, session: AsyncSession, state: FSMContext) -> None:
    await state.set_state(None)
    await show(message, await _list(session, user))


@router.callback_query(OrdCb.filter(F.a == "l"))
async def orders_list(query: CallbackQuery, user: User, session: AsyncSession, state: FSMContext) -> None:
    await state.set_state(None)
    await show(query, await _list(session, user))


@router.callback_query(OrdCb.filter(F.a == "v"))
async def open_order(query: CallbackQuery, callback_data: OrdCb, user: User, session: AsyncSession, state: FSMContext) -> None:
    await state.set_state(None)
    await show(query, await _card(session, user, callback_data.n))


@router.callback_query(OrdCb.filter(F.a == "rc"))
async def ask_receipt(query: CallbackQuery, callback_data: OrdCb, user: User, session: AsyncSession, state: FSMContext) -> None:
    order, _ = await _svc(session).get_for_user(user.id, callback_data.n)
    if order.status != "pending_payment":
        await show(query, await _card(session, user, callback_data.n))
        return
    await state.set_state(ReceiptUpload.waiting)
    await state.update_data(n=order.number)
    await show(query, view.ask_receipt(order.number))


async def _notify_review(bot, chat: int, text: str, file_id: str, kind: str) -> None:
    await safe_send(bot, chat, text, photo=file_id if kind == "photo" else None,
                    document=file_id if kind == "document" else None)


async def _accept(message: Message, user: User, session: AsyncSession, state: FSMContext, rbac: RbacService,
                  after_commit: list, file_id: str, unique_id: str, kind: str) -> None:
    n = int((await state.get_data()).get("n", 0))
    order = await _svc(session).submit_receipt(user.id, n, file_id=file_id, file_unique_id=unique_id, kind=kind)
    await state.set_state(None)
    text = notify_review(order.number, order.total)
    for chat in await OrderAdminService(session, rbac).reviewers():
        after_commit.append(lambda chat=chat: _notify_review(message.bot, chat, text, file_id, kind))
    await show(message, await _card(session, user, n, "✅ رسید ثبت شد."))


@router.message(ReceiptUpload.waiting, F.photo)
async def got_photo(message: Message, user: User, session: AsyncSession, state: FSMContext, rbac: RbacService, after_commit: list) -> None:
    photo = message.photo[-1]
    await _accept(message, user, session, state, rbac, after_commit, photo.file_id, photo.file_unique_id, "photo")


@router.message(ReceiptUpload.waiting, F.document.mime_type.in_({"image/jpeg", "image/png", "application/pdf"}))
async def got_document(message: Message, user: User, session: AsyncSession, state: FSMContext, rbac: RbacService, after_commit: list) -> None:
    d = message.document
    await _accept(message, user, session, state, rbac, after_commit, d.file_id, d.file_unique_id, "document")


@router.message(ReceiptUpload.waiting, ~F.text.in_(MENU_BUTTONS), ~F.text.startswith("/"))
async def receipt_expected(message: Message) -> None:
    await message.answer("⚠️ لطفاً عکس رسید را بفرست (یا فایل تصویری/PDF).")


@router.callback_query(OrdCb.filter(F.a == "x"))
async def ask_cancel(query: CallbackQuery, callback_data: OrdCb, user: User, session: AsyncSession) -> None:
    order, _ = await _svc(session).get_for_user(user.id, callback_data.n)
    await show(query, view.confirm_cancel(order.number))


@router.callback_query(OrdCb.filter(F.a == "xy"))
async def do_cancel(query: CallbackQuery, callback_data: OrdCb, user: User, session: AsyncSession, state: FSMContext) -> None:
    await state.set_state(None)
    await _svc(session).cancel(user.id, callback_data.n)
    await show(query, await _card(session, user, callback_data.n, "❌ سفارش لغو شد."))

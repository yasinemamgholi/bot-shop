"""Customer cart handlers. The cart owner is ALWAYS the caller (`user.id`); callbacks carry only a
variant id and a target quantity, so there is nothing to forge across users."""
import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import CartCb
from app.bot.keyboards.reply.main_menu import CART
from app.bot.views import cart as view
from app.core.exceptions import DomainError
from app.db.models import User
from app.services.cart import CartPolicy, CartService
from app.utils.message_manager import show

logger = logging.getLogger(__name__)

router = Router(name="cart")
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.message.chat.type == "private")


def _svc(session: AsyncSession, cart_policy: CartPolicy) -> CartService:
    return CartService(session, cart_policy)


@router.message(F.text == CART)
@router.message(Command("cart"))
async def open_cart(
    message: Message, user: User, session: AsyncSession, state: FSMContext, cart_policy: CartPolicy
) -> None:
    await state.set_state(None)  # leave search / any input mode
    await show(message, view.cart(await _svc(session, cart_policy).view(user.id)))


@router.callback_query(CartCb.filter(F.a == "v"))
async def view_cart(query: CallbackQuery, user: User, session: AsyncSession, cart_policy: CartPolicy) -> None:
    await show(query, view.cart(await _svc(session, cart_policy).view(user.id)))


@router.callback_query(CartCb.filter(F.a == "set"))
async def set_quantity(
    query: CallbackQuery, callback_data: CartCb, user: User, session: AsyncSession, cart_policy: CartPolicy
) -> None:
    svc = _svc(session, cart_policy)
    try:
        cart = await svc.set_quantity(user.id, callback_data.v, callback_data.q)
        notice = None
    except DomainError as exc:
        # Refused (e.g. stock ran out): tell the customer and show the cart as it really is.
        await session.rollback()
        cart, notice = await svc.view(user.id), exc.fa
    await show(query, view.cart(cart, notice))


@router.callback_query(CartCb.filter(F.a == "rm"))
async def remove_line(
    query: CallbackQuery, callback_data: CartCb, user: User, session: AsyncSession, cart_policy: CartPolicy
) -> None:
    await show(query, view.cart(await _svc(session, cart_policy).remove(user.id, callback_data.v)))


@router.callback_query(CartCb.filter(F.a == "clr"))
async def ask_clear(query: CallbackQuery, user: User, session: AsyncSession, cart_policy: CartPolicy) -> None:
    cart = await _svc(session, cart_policy).view(user.id)
    await show(query, view.cart(cart) if cart.is_empty else view.confirm_clear(len(cart.lines)))


@router.callback_query(CartCb.filter(F.a == "clry"))
async def clear(query: CallbackQuery, user: User, session: AsyncSession, cart_policy: CartPolicy) -> None:
    await show(query, view.cart(await _svc(session, cart_policy).clear(user.id), "🗑 سبد خالی شد."))


@router.callback_query(CartCb.filter(F.a == "ok"))
async def accept_prices(
    query: CallbackQuery, callback_data: CartCb, user: User, session: AsyncSession, cart_policy: CartPolicy
) -> None:
    svc = _svc(session, cart_policy)
    cart = await svc.accept_prices(user.id, callback_data.r or None)
    await show(query, view.cart(cart, "✅ قیمت‌های جدید پذیرفته شد."))


@router.callback_query(CartCb.filter(F.a == "fx"))
async def fix_cart(query: CallbackQuery, user: User, session: AsyncSession, cart_policy: CartPolicy) -> None:
    await show(query, view.cart(await _svc(session, cart_policy).fix_problems(user.id), "🧹 سبد اصلاح شد."))


@router.callback_query(CartCb.filter())
async def unknown_action(query: CallbackQuery) -> None:
    await query.answer()  # forged / future action codes never leave a spinner

"""Customer checkout: shipping method -> address -> summary. Nothing here creates an order
(Phase 7); it prepares and validates the choices and shows the exact figures.

FSM data `co` = {m: shipping method id, a: address id, r: cart revision}. FSM only remembers
CHOICES; every step re-validates them in the database (active method, address owned by the
caller, cart unchanged), so a stale or forged value can never reach an order.
"""
from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import CartCb, CoCb
from app.bot.keyboards.reply.main_menu import MENU_BUTTONS
from app.bot.states.checkout import AddressWizard as W
from app.bot.states.checkout import CouponEntry
from app.services.coupons import CouponInvalid, normalize_code
from zoneinfo import ZoneInfo

from app.bot.views import checkout as view
from app.bot.views import orders as orders_view
from app.core.settings import get_settings
from app.services.orders import OrderService
from app.core.exceptions import Conflict, DomainError
from app.services.store_settings import StoreConfig
from app.db.models import User
from app.db.models.shipping import MAX_ADDRESSES_PER_USER
from app.services.cart import CartPolicy
from app.services.checkout import CheckoutService
from app.services.shipping import (
    AddressData, AddressService, ShippingService, clean_address_text, clean_field,
    normalize_phone, normalize_postal,
)
from app.utils.message_manager import show

router = Router(name="checkout")
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.message.chat.type == "private")


async def _co(state: FSMContext) -> dict:
    return dict((await state.get_data()).get("co") or {})


async def _save(state: FSMContext, **changes) -> dict:
    co = await _co(state)
    co.update(changes)
    await state.update_data(co=co)
    return co


async def _shipping_screen(session, user, state, cart_policy, notice: str | None = None):
    # Validates the cart (not empty, no problems, prices accepted) and snapshots its revision.
    quote_cart = await CheckoutService(session, cart_policy)._carts.view(user.id)
    if not quote_cart.can_checkout:
        return None
    co = await _save(state, r=quote_cart.revision)
    methods = await ShippingService(session).active()
    return view.choose_shipping(methods, quote_cart.subtotal, co.get("m", 0), quote_cart.revision)


# ----------------------------------------------------------------------------- entry


@router.callback_query(CartCb.filter(F.a == "go"))
async def start_checkout(
    query: CallbackQuery, callback_data: CartCb, user: User, session: AsyncSession,
    state: FSMContext, cart_policy: CartPolicy, store: StoreConfig,
) -> None:
    from app.services.cart import CartService

    if store.order_block:  # fail before the customer fills in any form
        raise Conflict("store closed", fa=store.order_block)

    # Full re-validation under the cart lock, bound to the screen the customer saw.
    await CartService(session, cart_policy).lock_for_checkout(user.id, callback_data.r or None)
    await state.set_state(None)
    await state.update_data(co={}, addr=None)
    screen = await _shipping_screen(session, user, state, cart_policy)
    await show(query, screen or view.stale())


@router.callback_query(CoCb.filter(F.a == "sm"))
async def pick_method(
    query: CallbackQuery, callback_data: CoCb, user: User, session: AsyncSession,
    state: FSMContext, cart_policy: CartPolicy,
) -> None:
    co = await _co(state)
    if not co:
        await show(query, view.stale())
        return
    method = await ShippingService(session).get_active(callback_data.id)
    co = await _save(state, m=method.id)
    if not method.requires_address:
        co.pop("a", None)
        await state.update_data(co=co)
        await _show_summary(query, user, session, state, cart_policy)
        return
    addresses = await AddressService(session).list(user.id)
    default = next((a.id for a in addresses if a.is_default), 0)
    await show(query, view.choose_address(addresses, co.get("a") or default, len(addresses) < MAX_ADDRESSES_PER_USER))


@router.callback_query(CoCb.filter(F.a == "ad"))
async def pick_address(
    query: CallbackQuery, callback_data: CoCb, user: User, session: AsyncSession,
    state: FSMContext, cart_policy: CartPolicy,
) -> None:
    if not await _co(state):
        await show(query, view.stale())
        return
    address = await AddressService(session).get(user.id, callback_data.id)  # ownership check
    await _save(state, a=address.id)
    await _show_summary(query, user, session, state, cart_policy)


async def _show_summary(target, user, session, state, cart_policy) -> None:
    co = await _co(state)
    notice = None
    try:
        quote = await CheckoutService(session, cart_policy).quote(
            user.id, method_id=co.get("m", 0), address_id=co.get("a"), lock=False, coupon_code=co.get("c"),
        )
    except CouponInvalid as exc:  # the saved code expired / was disabled / no longer fits the cart
        co.pop("c", None)
        await state.update_data(co=co)
        quote = await CheckoutService(session, cart_policy).quote(
            user.id, method_id=co.get("m", 0), address_id=co.get("a"), lock=False)
        notice = "⚠️ کد تخفیف دیگر معتبر نیست و حذف شد."
        if exc.fa:
            notice += "\n" + exc.fa
    await _save(state, r=quote.cart.revision)
    await show(target, view.summary(quote, quote.address is not None, notice))


@router.callback_query(CoCb.filter(F.a.in_({"bk", "bs"})))
async def back(
    query: CallbackQuery, callback_data: CoCb, user: User, session: AsyncSession, state: FSMContext, cart_policy: CartPolicy,
) -> None:
    co = await _co(state)
    await state.set_state(None)
    if not co:
        await show(query, view.stale())
        return
    method_id = co.get("m")
    if callback_data.a == "bs" and method_id and co.get("a"):  # summary -> address list
        addresses = await AddressService(session).list(user.id)
        await show(query, view.choose_address(addresses, co.get("a", 0), len(addresses) < MAX_ADDRESSES_PER_USER))
        return
    screen = await _shipping_screen(session, user, state, cart_policy)
    await show(query, screen or view.stale())


# ----------------------------------------------------------------------------- address management


@router.callback_query(CoCb.filter(F.a == "ar"))
async def ask_remove(query: CallbackQuery, callback_data: CoCb, user: User, session: AsyncSession) -> None:
    await show(query, view.confirm_delete_address(await AddressService(session).get(user.id, callback_data.id)))


@router.callback_query(CoCb.filter(F.a == "ary"))
async def remove(
    query: CallbackQuery, callback_data: CoCb, user: User, session: AsyncSession, state: FSMContext,
) -> None:
    await AddressService(session).delete(user.id, callback_data.id)
    co = await _co(state)
    if co.get("a") == callback_data.id:
        co.pop("a")
        await state.update_data(co=co)
    addresses = await AddressService(session).list(user.id)
    await show(query, view.choose_address(addresses, co.get("a", 0), len(addresses) < MAX_ADDRESSES_PER_USER))


FIELDS = [  # (state, key, title, prompt, cleaner)
    (W.name, "name", "نام و نام خانوادگی گیرنده", "نام کامل کسی که سفارش را تحویل می‌گیرد:", lambda t: clean_field(t, "نام گیرنده", 3, 100)),
    (W.phone, "phone", "شمارهٔ موبایل گیرنده", "مثال: <code>09123456789</code>", normalize_phone),
    (W.province, "province", "استان", "مثال: تهران", lambda t: clean_field(t, "استان", 2, 50)),
    (W.city, "city", "شهر", "مثال: تهران", lambda t: clean_field(t, "شهر", 2, 50)),
    (W.address, "address", "آدرس کامل", "خیابان، کوچه، پلاک، واحد:", clean_address_text),
    (W.postal, "postal", "کدپستی (۱۰ رقم)", "مثال: <code>1234567890</code>", normalize_postal),
]
STEP_OF = {f[0].state: i for i, f in enumerate(FIELDS)}


@router.callback_query(CoCb.filter(F.a == "an"))
async def new_address(query: CallbackQuery, user: User, session: AsyncSession, state: FSMContext) -> None:
    if not await _co(state):
        await show(query, view.stale())
        return
    if len(await AddressService(session).list(user.id)) >= MAX_ADDRESSES_PER_USER:
        await query.answer(f"حداکثر {MAX_ADDRESSES_PER_USER} آدرس؛ ابتدا یکی را حذف کن.", show_alert=True)
        return
    await state.update_data(addr={})
    await state.set_state(FIELDS[0][0])
    st, _, title, prompt, _c = FIELDS[0]
    await show(query, view.ask_address_field(1, title, prompt))


@router.callback_query(CoCb.filter(F.a == "ca"))
async def cancel_address(
    query: CallbackQuery, user: User, session: AsyncSession, state: FSMContext
) -> None:
    await state.set_state(None)
    await state.update_data(addr=None)
    co = await _co(state)
    addresses = await AddressService(session).list(user.id)
    await show(query, view.choose_address(addresses, co.get("a", 0), len(addresses) < MAX_ADDRESSES_PER_USER))


@router.message(StateFilter(*[f[0] for f in FIELDS]), F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def got_field(
    message: Message, user: User, session: AsyncSession, state: FSMContext, cart_policy: CartPolicy,
) -> None:
    i = STEP_OF[await state.get_state()]
    _st, key, title, prompt, clean = FIELDS[i]
    data = dict((await state.get_data()).get("addr") or {})
    try:
        data[key] = clean(message.text or "")
    except DomainError as exc:
        await show(message, view.ask_address_field(i + 1, title, prompt, exc.fa))
        return
    await state.update_data(addr=data)
    if i + 1 < len(FIELDS):
        await state.set_state(FIELDS[i + 1][0])
        _s, _k, t2, p2, _c = FIELDS[i + 1]
        await show(message, view.ask_address_field(i + 2, t2, p2))
        return
    address = await AddressService(session).add(
        user.id,
        AddressData(data["name"], data["phone"], data["province"], data["city"], data["address"], data["postal"]),
    )
    await state.set_state(None)
    await state.update_data(addr=None)
    await _save(state, a=address.id)
    await _show_summary(message, user, session, state, cart_policy)


@router.message(StateFilter(*[f[0] for f in FIELDS]), ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def text_expected(message: Message) -> None:
    await message.answer("⚠️ لطفاً پاسخ را به‌صورت متن بنویس.")


# ----------------------------------------------------------------------------- coupon


@router.callback_query(CoCb.filter(F.a == "cp"))
async def ask_coupon(query: CallbackQuery, state: FSMContext) -> None:
    if not await _co(state):
        await show(query, view.stale())
        return
    await state.set_state(CouponEntry.code)
    await show(query, view.ask_coupon())


@router.callback_query(CoCb.filter(F.a == "cc"))
async def cancel_coupon(query: CallbackQuery, user: User, session: AsyncSession, state: FSMContext, cart_policy: CartPolicy) -> None:
    await state.set_state(None)
    await _show_summary(query, user, session, state, cart_policy)


@router.callback_query(CoCb.filter(F.a == "cx"))
async def drop_coupon(query: CallbackQuery, user: User, session: AsyncSession, state: FSMContext, cart_policy: CartPolicy) -> None:
    co = await _co(state)
    co.pop("c", None)
    await state.update_data(co=co)
    await _show_summary(query, user, session, state, cart_policy)


@router.message(CouponEntry.code, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def got_coupon(message: Message, user: User, session: AsyncSession, state: FSMContext, cart_policy: CartPolicy) -> None:
    co = await _co(state)
    if not co:
        await state.set_state(None)
        await show(message, view.stale())
        return
    code = normalize_code(message.text or "")
    try:  # preview only: the authoritative check happens again, under lock, when the order is created
        quote = await CheckoutService(session, cart_policy).quote(
            user.id, method_id=co.get("m", 0), address_id=co.get("a"), lock=False, coupon_code=code)
    except CouponInvalid as exc:
        await show(message, view.ask_coupon(exc.fa))
        return
    await state.set_state(None)
    await _save(state, c=code, r=quote.cart.revision)
    await show(message, view.summary(quote, quote.address is not None))


# ----------------------------------------------------------------------------- confirm


@router.callback_query(CoCb.filter(F.a == "pay"))
async def confirm(
    query: CallbackQuery, callback_data: CoCb, user: User, session: AsyncSession,
    state: FSMContext, cart_policy: CartPolicy, order_cfg: tuple[int, int], store: StoreConfig,
) -> None:
    """Final validation under the global lock order. Phase 7 replaces the last line with the
    transactional order creation using this very quote."""
    co = await _co(state)
    if not co:
        await show(query, view.stale())
        return
    timeout, max_open = order_cfg
    order, payment, _replayed = await OrderService(
        session, policy=cart_policy, timeout_minutes=timeout, max_open_orders=max_open, order_block=store.order_block
    ).create_from_cart(
        user.id, method_id=co.get("m", 0), address_id=co.get("a"), expected_revision=callback_data.r,
        coupon_code=co.get("c"),
    )
    await state.update_data(co=None)
    await show(query, orders_view.order_card(
        order, payment, "✅ سفارش ثبت شد و موجودی برای شما رزرو شد.", ZoneInfo(get_settings().store_timezone)))

"""Owner screens for payment cards (card-to-card). OWNER ONLY (not grantable to admin roles); the service re-checks it.
The full card number is shown only to staff with that permission; the audit log keeps the last 4 digits."""
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import AdmPay
from app.bot.keyboards.reply.main_menu import MENU_BUTTONS
from app.bot.states.orders import CardInput
from app.bot.views import admin as admin_view
from app.core.exceptions import PermissionDenied
from app.services.orders import PaymentAccountService
from app.services.rbac import RbacService
from app.utils.formatters import SEPARATOR, esc, fa_num
from app.utils.message_manager import Screen, show

router = Router(name="admin_payments")


def need_owner(is_owner: bool) -> None:
    """UI gate; the service enforces it again. Payment cards are OWNER-only."""
    if not is_owner:
        raise PermissionDenied("owner only")

STEPS = [("bank", "نام بانک", "مثلاً: ملی، ملت، پاسارگاد"), ("holder", "نام صاحب کارت", "نام و نام خانوادگی صاحب حساب"),
         ("card", "شمارهٔ کارت", "۱۶ رقم، با یا بدون فاصله")]


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _list(accounts) -> Screen:
    kb = InlineKeyboardBuilder()
    lines = [f"💳 <b>کارت‌های دریافت پرداخت</b>\n{SEPARATOR}"]
    for a in accounts:
        mark = "🟢" if a.is_active else "⚪️"
        lines.append(f"{mark} {esc(a.bank_name)} · {fa_num(a.card_number[-4:])}… · {esc(a.holder_name)}")
        kb.row(_b(f"{mark} {a.bank_name[:20]} …{a.card_number[-4:]}", AdmPay(a="tg", id=a.id).pack()),
               _b("🗑", AdmPay(a="dl", id=a.id).pack()))
    if not accounts:
        lines.append("هنوز کارتی ثبت نشده؛ تا کارت فعال نباشد مشتری نمی‌تواند سفارش ثبت کند.")
    kb.row(_b("➕ کارت جدید", AdmPay(a="new").pack()))
    kb.row(*admin_view._home_row())
    return Screen("\n".join(lines), kb.as_markup())


def _ask(step: int) -> Screen:
    _k, title, prompt = STEPS[step]
    kb = InlineKeyboardBuilder()
    kb.row(_b("✖️ انصراف", AdmPay(a="o").pack()))
    return Screen(f"➕ <b>{title}</b> ({fa_num(step + 1)} از ۳)\n{SEPARATOR}\n{prompt}", kb.as_markup())


async def _screen(session: AsyncSession, rbac: RbacService, actor_id: int) -> Screen:
    return _list(await PaymentAccountService(session, rbac).list(actor_id))


@router.callback_query(AdmPay.filter(F.a == "o"))
async def open_list(query: CallbackQuery, session: AsyncSession, rbac: RbacService, is_owner: bool, state: FSMContext) -> None:
    need_owner(is_owner)
    await state.set_state(None)
    await show(query, await _screen(session, rbac, query.from_user.id))


@router.callback_query(AdmPay.filter(F.a == "tg"))
async def toggle(query: CallbackQuery, callback_data: AdmPay, session: AsyncSession, rbac: RbacService, is_owner: bool) -> None:
    need_owner(is_owner)
    svc = PaymentAccountService(session, rbac)
    current = next((a for a in await svc.list(query.from_user.id) if a.id == callback_data.id), None)
    if current is not None:
        await svc.set_active(query.from_user.id, current.id, not current.is_active)
    await show(query, await _screen(session, rbac, query.from_user.id))


@router.callback_query(AdmPay.filter(F.a == "dl"))
async def ask_delete(query: CallbackQuery, callback_data: AdmPay, is_owner: bool) -> None:
    need_owner(is_owner)
    await show(query, admin_view.confirm_action(
        "🗑 <b>حذف کارت</b>", "این کارت حذف شود؟ سفارش‌های قبلی تغییری نمی‌کنند.",
        "🗑 بله، حذف شود", AdmPay(a="dly", id=callback_data.id).pack(), AdmPay(a="o").pack()))


@router.callback_query(AdmPay.filter(F.a == "dly"))
async def delete(query: CallbackQuery, callback_data: AdmPay, session: AsyncSession, rbac: RbacService, is_owner: bool) -> None:
    need_owner(is_owner)
    await PaymentAccountService(session, rbac).remove(query.from_user.id, callback_data.id)
    await show(query, await _screen(session, rbac, query.from_user.id))


@router.callback_query(AdmPay.filter(F.a == "new"))
async def new_card(query: CallbackQuery, is_owner: bool, state: FSMContext) -> None:
    need_owner(is_owner)
    await state.set_state(CardInput.value)
    await state.update_data(draft={})
    await show(query, _ask(0))


@router.message(CardInput.value, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def got_value(message: Message, session: AsyncSession, rbac: RbacService, is_owner: bool, state: FSMContext) -> None:
    need_owner(is_owner)
    draft = dict((await state.get_data()).get("draft") or {})
    step = len(draft)
    draft[STEPS[step][0]] = message.text or ""
    if step + 1 < len(STEPS):
        await state.update_data(draft=draft)
        await show(message, _ask(step + 1))
        return
    await PaymentAccountService(session, rbac).add(
        message.from_user.id, bank_name=draft["bank"], holder_name=draft["holder"], card_number=draft["card"])
    await state.set_state(None)
    await show(message, await _screen(session, rbac, message.from_user.id))

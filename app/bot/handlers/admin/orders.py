"""Staff order handling: list, order card, receipt review (approve/reject), lifecycle, cancel.
Permissions: view = any of ORDER_VIEW/ORDER_MANAGE/PAYMENT_VIEW/PAYMENT_VERIFY; approve/reject =
PAYMENT_VERIFY; status changes and cancel = ORDER_MANAGE. The service re-checks on every call;
customer notifications are sent only after the transaction committed."""
from collections.abc import Awaitable, Callable
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import AdmOrd
from app.bot.handlers.admin.common import need_any
from app.bot.keyboards.reply.main_menu import MENU_BUTTONS
from app.bot.states.orders import StaffOrderInput
from app.bot.views import staff_orders as view
from app.core.exceptions import InvalidInput
from app.core.permissions import Permission as P
from app.core.settings import get_settings
from app.services.order_admin import VIEW_PERMS, OrderAdminService, Outcome
from app.services.rbac import RbacService
from app.utils.message_manager import show
from app.utils.notify import safe_send

router = Router(name="admin_orders")

AfterCommit = list[Callable[[], Awaitable[None]]]
CLOSED = {"cancelled", "expired", "delivered"}


def _svc(session: AsyncSession, rbac: RbacService) -> OrderAdminService:
    return OrderAdminService(session, rbac)


def _tz():
    return ZoneInfo(get_settings().store_timezone)


def _flt(cb: AdmOrd) -> int:
    return cb.s if cb.s < len(view.FILTERS) else 0


async def _card(svc, actor: int, cb: AdmOrd, permissions, notice: str | None = None):
    return view.order_card(await svc.detail(actor, cb.n), _flt(cb), cb.p, permissions, notice, _tz())


def _tell(after: AfterCommit, bot: Bot, out: Outcome, text: str) -> None:
    after.append(lambda: _send(bot, out.customer_telegram_id, text))


async def _send(bot: Bot, chat: int, text: str) -> None:
    await safe_send(bot, chat, text)


@router.callback_query(AdmOrd.filter(F.a == "l"))
async def open_list(query: CallbackQuery, callback_data: AdmOrd, session: AsyncSession, rbac: RbacService,
                    permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, *VIEW_PERMS)
    await state.set_state(None)
    flt = _flt(callback_data)
    page = await _svc(session, rbac).list_orders(query.from_user.id, status=view.FILTERS[flt], page=callback_data.p)
    await show(query, view.order_list(page, flt))


@router.callback_query(AdmOrd.filter(F.a == "v"))
async def open_card(query: CallbackQuery, callback_data: AdmOrd, session: AsyncSession, rbac: RbacService,
                    permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, *VIEW_PERMS)
    await state.set_state(None)
    await show(query, await _card(_svc(session, rbac), query.from_user.id, callback_data, permissions))


@router.callback_query(AdmOrd.filter(F.a == "rc"))
async def show_receipt(query: CallbackQuery, callback_data: AdmOrd, session: AsyncSession, rbac: RbacService,
                       permissions: frozenset[P]) -> None:
    need_any(permissions, *VIEW_PERMS)
    d = await _svc(session, rbac).detail(query.from_user.id, callback_data.n)
    pay = d.payment
    if pay is None or not pay.receipt_file_id:
        await query.answer("رسیدی ثبت نشده است.", show_alert=True)
        return
    caption = f"🖼 رسید سفارش {callback_data.n}"
    if pay.receipt_kind == "document":
        await query.bot.send_document(query.from_user.id, pay.receipt_file_id, caption=caption)
    else:
        await query.bot.send_photo(query.from_user.id, pay.receipt_file_id, caption=caption)
    await query.answer()


# ------------------------------------------------------------------ approve (confirm first)

@router.callback_query(AdmOrd.filter(F.a == "ap"))
async def ask_approve(query: CallbackQuery, callback_data: AdmOrd, permissions: frozenset[P]) -> None:
    need_any(permissions, P.PAYMENT_VERIFY)
    back = AdmOrd(a="v", n=callback_data.n, s=callback_data.s, p=callback_data.p).pack()
    await show(query, view.confirm(
        "✅ <b>تأیید پرداخت</b>", f"پرداخت سفارش {callback_data.n} تأیید شود؟ رسید و مبلغ را بررسی کرده‌ای؟",
        "✅ بله، تأیید", AdmOrd(a="apy", n=callback_data.n, s=callback_data.s, p=callback_data.p).pack(), back))


@router.callback_query(AdmOrd.filter(F.a == "apy"))
async def approve(query: CallbackQuery, callback_data: AdmOrd, session: AsyncSession, rbac: RbacService,
                  permissions: frozenset[P], bot: Bot, after_commit: AfterCommit) -> None:
    need_any(permissions, P.PAYMENT_VERIFY)
    svc = _svc(session, rbac)
    out = await svc.approve(query.from_user.id, callback_data.n)
    _tell(after_commit, bot, out, view.notify_approved(out.order.number))
    await show(query, await _card(svc, query.from_user.id, callback_data, permissions, "✅ پرداخت تأیید شد."))


# ------------------------------------------------------------------ status step (confirm first)

@router.callback_query(AdmOrd.filter(F.a == "st"))
async def ask_step(query: CallbackQuery, callback_data: AdmOrd, permissions: frozenset[P]) -> None:
    need_any(permissions, P.ORDER_MANAGE)
    target = view.FILTERS[callback_data.t] if callback_data.t < len(view.FILTERS) else None
    back = AdmOrd(a="v", n=callback_data.n, s=callback_data.s, p=callback_data.p).pack()
    await show(query, view.confirm(
        "🔄 <b>تغییر وضعیت</b>", f"وضعیت سفارش {callback_data.n} تغییر کند؟",
        view.NEXT_LABEL.get(target or "", "تأیید"),
        AdmOrd(a="sty", n=callback_data.n, s=callback_data.s, p=callback_data.p, t=callback_data.t).pack(), back))


@router.callback_query(AdmOrd.filter(F.a == "sty"))
async def do_step(query: CallbackQuery, callback_data: AdmOrd, session: AsyncSession, rbac: RbacService,
                  permissions: frozenset[P], bot: Bot, after_commit: AfterCommit) -> None:
    need_any(permissions, P.ORDER_MANAGE)
    target = view.FILTERS[callback_data.t] if callback_data.t < len(view.FILTERS) else None
    if target not in ("processing", "delivered"):
        raise InvalidInput(fa="⚠️ این تغییر وضعیت مجاز نیست.")
    svc = _svc(session, rbac)
    out = await svc.advance(query.from_user.id, callback_data.n, target)
    _tell(after_commit, bot, out, view.notify_status(out.order.number, out.order.status))
    await show(query, await _card(svc, query.from_user.id, callback_data, permissions, "✅ وضعیت به‌روز شد."))


# ------------------------------------------------------------------ text answers (reason / tracking)

PROMPTS = {
    "rj": ("❌ <b>رد رسید</b>", "دلیل رد را برای مشتری بنویس (۳ تا ۳۰۰ حرف):", P.PAYMENT_VERIFY),
    "sh": ("🚚 <b>ثبت ارسال</b>", "کد رهگیری را بنویس (برای تحویل حضوری یک توضیح کوتاه):", P.ORDER_MANAGE),
    "cx": ("🗑 <b>لغو سفارش</b>", "دلیل لغو را بنویس؛ موجودی رزرو آزاد می‌شود و به مشتری اطلاع داده می‌شود:", P.ORDER_MANAGE),
}


@router.callback_query(AdmOrd.filter(F.a.in_(set(PROMPTS))))
async def ask_value(query: CallbackQuery, callback_data: AdmOrd, permissions: frozenset[P], state: FSMContext) -> None:
    title, prompt, perm = PROMPTS[callback_data.a]
    need_any(permissions, perm)
    await state.set_state(StaffOrderInput.value)
    await state.update_data(sk=callback_data.a, sn=callback_data.n, ss=callback_data.s, sp=callback_data.p)
    back = AdmOrd(a="v", n=callback_data.n, s=callback_data.s, p=callback_data.p).pack()
    await show(query, view.ask_text(f"{title} · {callback_data.n}", prompt, back))


@router.message(StaffOrderInput.value, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def got_value(message: Message, session: AsyncSession, rbac: RbacService, permissions: frozenset[P],
                    state: FSMContext, bot: Bot, after_commit: AfterCommit) -> None:
    data = await state.get_data()
    kind = data.get("sk")
    if kind not in PROMPTS:
        await state.set_state(None)
        return
    need_any(permissions, PROMPTS[kind][2])
    cb = AdmOrd(a="v", n=int(data["sn"]), s=int(data["ss"]), p=int(data["sp"]))
    svc = _svc(session, rbac)
    actor = message.from_user.id
    text = message.text or ""
    if kind == "rj":
        out = await svc.reject(actor, cb.n, text)
        _tell(after_commit, bot, out, view.notify_rejected(out.order.number, " ".join(text.split())))
        notice = "❌ رسید رد شد و مشتری مطلع می‌شود."
    elif kind == "sh":
        out = await svc.advance(actor, cb.n, "shipped", text)
        _tell(after_commit, bot, out, view.notify_status(out.order.number, "shipped", out.order.tracking_code))
        notice = "🚚 ارسال ثبت شد."
    else:
        out = await svc.cancel(actor, cb.n, text)
        _tell(after_commit, bot, out, view.notify_cancelled(out.order.number, out.order.cancel_reason))
        notice = "🗑 سفارش لغو شد."
    await state.set_state(None)  # only after the service accepted the value (a bad value keeps the state)
    await show(message, await _card(svc, actor, cb, permissions, notice))

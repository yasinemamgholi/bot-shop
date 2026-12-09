"""Staff broadcast handlers (BROADCAST_VIEW to watch, BROADCAST_SEND to compose/start/cancel) and the
customer opt-out. The service re-checks permissions; the draft only lives in FSM until "start"."""
from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import AdmBc
from app.bot.handlers.admin.common import need_any
from app.bot.keyboards.reply.main_menu import MENU_BUTTONS
from app.bot.states.admin import BroadcastWizard as W
from app.bot.views import staff_broadcast as view
from app.core.exceptions import DomainError
from app.core.permissions import Permission as P
from app.db.models import User
from app.services.broadcast import BroadcastService, clean_text
from app.services.broadcast_worker import send_one
from app.services.rbac import RbacService
from app.utils.message_manager import show

router = Router(name="admin_broadcast")
READ = (P.BROADCAST_VIEW, P.BROADCAST_SEND)


def _svc(session: AsyncSession, rbac: RbacService) -> BroadcastService:
    return BroadcastService(session, rbac)


async def _draft(state: FSMContext) -> dict:
    return dict((await state.get_data()).get("bc") or {})


@router.callback_query(AdmBc.filter(F.a == "o"))
async def open_list(query: CallbackQuery, callback_data: AdmBc, session: AsyncSession, rbac: RbacService,
                    permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, *READ)
    await state.set_state(None)
    svc = _svc(session, rbac)
    items, page, pages = await svc.list_broadcasts(query.from_user.id, callback_data.p)
    await show(query, view.bc_list(items, page, pages, P.BROADCAST_SEND in permissions, await svc.running() is not None))


@router.callback_query(AdmBc.filter(F.a == "v"))
async def open_card(query: CallbackQuery, callback_data: AdmBc, session: AsyncSession, rbac: RbacService,
                    permissions: frozenset[P]) -> None:
    need_any(permissions, *READ)
    p = await _svc(session, rbac).progress(query.from_user.id, callback_data.id)
    await show(query, view.progress_card(p, P.BROADCAST_SEND in permissions, callback_data.p))


@router.callback_query(AdmBc.filter(F.a == "cx"))
async def ask_cancel(query: CallbackQuery, callback_data: AdmBc, session: AsyncSession, rbac: RbacService,
                     permissions: frozenset[P]) -> None:
    need_any(permissions, P.BROADCAST_SEND)
    p = await _svc(session, rbac).progress(query.from_user.id, callback_data.id)
    await show(query, view.confirm_cancel(p.broadcast, callback_data.p))


@router.callback_query(AdmBc.filter(F.a == "cxy"))
async def do_cancel(query: CallbackQuery, callback_data: AdmBc, session: AsyncSession, rbac: RbacService,
                    permissions: frozenset[P]) -> None:
    need_any(permissions, P.BROADCAST_SEND)
    svc = _svc(session, rbac)
    await svc.cancel(query.from_user.id, callback_data.id)
    p = await svc.progress(query.from_user.id, callback_data.id)
    await show(query, view.progress_card(p, True, callback_data.p, "🛑 ارسال لغو شد."))


# ------------------------------------------------------------------ compose

@router.callback_query(AdmBc.filter(F.a == "new"))
async def new(query: CallbackQuery, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, P.BROADCAST_SEND)
    svc = _svc(session, rbac)
    if await svc.running() is not None:
        await query.answer("⚠️ یک پیام همگانی در حال ارسال است.", show_alert=True)
        return
    await state.set_state(None)
    await state.update_data(bc={})
    uid = query.from_user.id
    await show(query, view.pick_audience({"all": await svc.audience_size(uid, "all"), "buyers": await svc.audience_size(uid, "buyers")}))


@router.callback_query(AdmBc.filter(F.a == "au"))
async def audience(query: CallbackQuery, callback_data: AdmBc, permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, P.BROADCAST_SEND)
    await state.update_data(bc={"au": "buyers" if callback_data.id == 1 else "all"})
    await state.set_state(W.text)
    await show(query, view.ask_text())


@router.message(W.text, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def got_text(message: Message, permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, P.BROADCAST_SEND)
    draft = await _draft(state)
    try:
        draft["text"] = clean_text(message.text or "", has_photo=False)
    except DomainError as exc:
        await show(message, view.ask_text(exc.fa))
        return
    await state.update_data(bc=draft)
    await state.set_state(W.photo)
    await show(message, view.ask_photo())


async def _to_preview(target, session, rbac, state, actor: int) -> None:
    draft = await _draft(state)
    if draft.get("photo"):  # the caption limit is stricter than the text limit
        try:
            clean_text(draft["text"], has_photo=True)
        except DomainError as exc:
            await state.set_state(W.text)
            await show(target, view.ask_text(exc.fa))
            return
    await state.set_state(W.preview)
    size = await _svc(session, rbac).audience_size(actor, draft.get("au", "all"))
    await show(target, view.preview(draft, size))


@router.message(W.photo, F.photo)
async def got_photo(message: Message, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, P.BROADCAST_SEND)
    draft = await _draft(state)
    draft["photo"] = message.photo[-1].file_id
    await state.update_data(bc=draft)
    await _to_preview(message, session, rbac, state, message.from_user.id)


@router.message(W.photo, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def photo_expected(message: Message) -> None:
    await show(message, view.ask_photo("⚠️ لطفاً یک عکس بفرست یا «بدون عکس» را بزن."))


@router.callback_query(AdmBc.filter(F.a == "np"), W.photo)
async def no_photo(query: CallbackQuery, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, P.BROADCAST_SEND)
    draft = await _draft(state)
    draft.pop("photo", None)
    await state.update_data(bc=draft)
    await _to_preview(query, session, rbac, state, query.from_user.id)


@router.callback_query(AdmBc.filter(F.a == "ts"), W.preview)
async def test_send(query: CallbackQuery, session: AsyncSession, rbac: RbacService, permissions: frozenset[P],
                    state: FSMContext, bot: Bot) -> None:
    need_any(permissions, P.BROADCAST_SEND)
    from app.db.models import Broadcast
    draft = await _draft(state)
    fake = Broadcast(created_by=query.from_user.id, audience=draft.get("au", "all"), text=draft.get("text", ""),
                     photo_file_id=draft.get("photo"))
    await send_one(bot, query.from_user.id, fake)
    await query.answer("✅ پیام آزمایشی ارسال شد.")


@router.callback_query(AdmBc.filter(F.a == "go"), W.preview)
async def start(query: CallbackQuery, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, P.BROADCAST_SEND)
    draft = await _draft(state)
    svc = _svc(session, rbac)
    b = await svc.create(query.from_user.id, audience=draft.get("au", "all"), body=draft.get("text", ""),
                         photo_file_id=draft.get("photo"))
    await state.set_state(None)
    await state.update_data(bc=None)
    p = await svc.progress(query.from_user.id, b.id)
    await show(query, view.progress_card(p, True, 1, "🚀 ارسال شروع شد؛ برای دیدن پیشرفت «به‌روزرسانی» را بزن."))


@router.callback_query(AdmBc.filter(F.a == "dr"))
async def discard(query: CallbackQuery, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, *READ)
    await state.set_state(None)
    await state.update_data(bc=None)
    svc = _svc(session, rbac)
    items, page, pages = await svc.list_broadcasts(query.from_user.id, 1)
    await show(query, view.bc_list(items, page, pages, P.BROADCAST_SEND in permissions, await svc.running() is not None))

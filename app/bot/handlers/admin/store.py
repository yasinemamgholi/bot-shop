"""Audit log browser (AUDIT_LOG_VIEW, read-only) and store settings (STORE_SETTINGS). Services re-check permissions."""
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import AdmLog, AdmSet
from app.bot.handlers.admin.common import need_any
from app.bot.keyboards.reply.main_menu import MENU_BUTTONS
from app.bot.states.admin import SettingInput
from app.bot.views import staff_store as view
from app.core.exceptions import InvalidInput
from app.core.permissions import Permission as P
from app.core.settings import get_settings
from app.services.audit_view import AuditViewService
from app.services.rbac import RbacService
from app.services.store_settings import KEYS, StoreSettingsService
from app.utils.message_manager import show

router = Router(name="admin_store")


def _tz() -> ZoneInfo:
    return ZoneInfo(get_settings().store_timezone)


def _settings(session: AsyncSession, rbac: RbacService) -> StoreSettingsService:
    return StoreSettingsService(session, rbac, get_settings())


def _key(index: int) -> str:
    if index >= len(KEYS):
        raise InvalidInput(fa="⚠️ تنظیم نامعتبر است.")
    return KEYS[index]


# ------------------------------------------------------------------ audit log

@router.callback_query(AdmLog.filter(F.a == "l"))
async def audit_list(query: CallbackQuery, callback_data: AdmLog, session: AsyncSession, rbac: RbacService,
                     permissions: frozenset[P]) -> None:
    need_any(permissions, P.AUDIT_LOG_VIEW)
    page = await AuditViewService(session, rbac).list(query.from_user.id, cat=callback_data.c, user=callback_data.u, page=callback_data.p)
    await show(query, view.audit_list(page, callback_data.c, callback_data.u, _tz(), P.REPORT_EXPORT in permissions))


@router.callback_query(AdmLog.filter(F.a == "v"))
async def audit_detail(query: CallbackQuery, callback_data: AdmLog, session: AsyncSession, rbac: RbacService,
                       permissions: frozenset[P]) -> None:
    need_any(permissions, P.AUDIT_LOG_VIEW)
    entry = await AuditViewService(session, rbac).get(query.from_user.id, callback_data.id)
    await show(query, view.audit_detail(entry, callback_data.c, callback_data.u, callback_data.p, _tz()))


# ------------------------------------------------------------------ settings

async def _list(session, rbac, actor: int, notice: str | None = None):
    return view.settings_list(await _settings(session, rbac).rows(actor), notice)


@router.callback_query(AdmSet.filter(F.a == "o"))
async def settings_open(query: CallbackQuery, session: AsyncSession, rbac: RbacService, permissions: frozenset[P],
                        state: FSMContext) -> None:
    need_any(permissions, P.STORE_SETTINGS)
    await state.set_state(None)
    await show(query, await _list(session, rbac, query.from_user.id))


@router.callback_query(AdmSet.filter(F.a == "e"))
async def settings_edit(query: CallbackQuery, callback_data: AdmSet, session: AsyncSession, rbac: RbacService,
                        permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, P.STORE_SETTINGS)
    key = _key(callback_data.k)
    row = await _settings(session, rbac).row(query.from_user.id, key)
    if row.spec.kind == "bool":
        raise InvalidInput(fa="⚠️ این گزینه با دکمه تغییر می‌کند.")
    await state.set_state(SettingInput.value)
    await state.update_data(set_key=key)
    await show(query, view.setting_edit(row))


@router.callback_query(AdmSet.filter(F.a == "t"))
async def settings_toggle(query: CallbackQuery, callback_data: AdmSet, session: AsyncSession, rbac: RbacService,
                          permissions: frozenset[P]) -> None:
    need_any(permissions, P.STORE_SETTINGS)
    svc = _settings(session, rbac)
    closed = bool(callback_data.v)
    await svc.set_closed(query.from_user.id, closed)  # no-op (and no audit row) when already in that state
    note = "🔒 فروشگاه بسته شد؛ سفارش جدید پذیرفته نمی‌شود." if closed else "🟢 فروشگاه دوباره سفارش می‌پذیرد."
    await show(query, await _list(session, rbac, query.from_user.id, note))


@router.callback_query(AdmSet.filter(F.a == "r"))
async def settings_reset(query: CallbackQuery, callback_data: AdmSet, session: AsyncSession, rbac: RbacService,
                         permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, P.STORE_SETTINGS)
    await state.set_state(None)
    await _settings(session, rbac).reset(query.from_user.id, _key(callback_data.k))
    await show(query, await _list(session, rbac, query.from_user.id, "↩️ به مقدار پیش‌فرض برگشت."))


@router.message(SettingInput.value, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def settings_value(message: Message, session: AsyncSession, rbac: RbacService, permissions: frozenset[P],
                         state: FSMContext) -> None:
    if P.STORE_SETTINGS not in permissions:  # permission lost while the prompt was open: do not trap the admin
        await state.set_state(None)
    need_any(permissions, P.STORE_SETTINGS)
    key = (await state.get_data()).get("set_key")
    if key not in KEYS:
        await state.set_state(None)
        await show(message, await _list(session, rbac, message.from_user.id))
        return
    svc = _settings(session, rbac)
    await svc.set_value(message.from_user.id, key, message.text or "")  # InvalidInput -> shown, state kept for a retry
    await state.set_state(None)
    await show(message, await _list(session, rbac, message.from_user.id, "✅ ذخیره شد و همین حالا اعمال می‌شود."))

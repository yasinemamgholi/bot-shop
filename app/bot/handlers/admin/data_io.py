"""Data import / export (Excel). Exports need REPORT_EXPORT + the right "view" permission; imports need
IMPORT_MANAGE + the permission of the underlying action. The services re-check everything; this module only
moves files and renders screens.

Import flow: pick a kind -> send .xlsx -> preview (nothing is written) -> confirm -> applied in ONE transaction.
At confirmation the file is downloaded again and its SHA-256 must match the previewed one."""
import hashlib
import io
import re

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import AdmIo
from app.bot.handlers.admin.common import need_any
from app.bot.keyboards.reply.main_menu import MENU_BUTTONS
from app.bot.states.admin import ImportFlow
from app.bot.views import staff_io as view
from app.core.exceptions import InvalidInput, PermissionDenied
from app.core.permissions import Permission as P
from app.core.settings import get_settings
from app.services.admin.imports import KINDS as IMPORT_KINDS, ImportService, can_import
from app.services.exports import KINDS as EXPORT_KINDS, ExportService
from app.services.rbac import RbacService
from app.utils.message_manager import show
from app.utils.xlsx import MAX_FILE_BYTES

router = Router(name="admin_data_io")
BOTH = (P.REPORT_EXPORT, P.IMPORT_MANAGE)
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_IO_KEYS = ("io_kind", "io_file", "io_sha")


def _kind(kinds: tuple[str, ...], index: int) -> str:
    if index >= len(kinds):
        raise InvalidInput(fa="⚠️ گزینهٔ نامعتبر.")
    return kinds[index]


async def _leave(state: FSMContext) -> None:
    """Drop the import state and its data, keep anything unrelated."""
    await state.set_state(None)
    data = await state.get_data()
    for key in _IO_KEYS:
        data.pop(key, None)
    await state.set_data(data)


async def _fetch(bot: Bot, file_id: str) -> bytes:
    buf = io.BytesIO()
    await bot.download(file_id, destination=buf)
    return buf.getvalue()


async def _send_file(bot: Bot, query: CallbackQuery, content: bytes, name: str, caption: str) -> None:
    try:
        await query.answer("در حال ارسال فایل…")
    except TelegramBadRequest:  # an expired callback id must not cost the admin the file
        pass
    await bot.send_document(query.from_user.id, BufferedInputFile(content, filename=name), caption=caption)


def _imports(session: AsyncSession, rbac: RbacService) -> ImportService:
    return ImportService(session, rbac)


# ------------------------------------------------------------------ menu and export

@router.callback_query(AdmIo.filter(F.a == "o"))
async def open_menu(query: CallbackQuery, permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, *BOTH)
    await _leave(state)
    await show(query, view.menu(permissions))


@router.callback_query(AdmIo.filter(F.a == "x"))
async def export(query: CallbackQuery, callback_data: AdmIo, session: AsyncSession, rbac: RbacService,
                 permissions: frozenset[P], bot: Bot) -> None:
    need_any(permissions, P.REPORT_EXPORT)
    kind = _kind(EXPORT_KINDS, callback_data.k)
    result = await ExportService(session, rbac, get_settings().store_timezone).export(query.from_user.id, kind)
    await _send_file(bot, query, result.content, result.filename, view.exported(result))


# ------------------------------------------------------------------ import

@router.callback_query(AdmIo.filter(F.a == "i"))
async def start_import(query: CallbackQuery, callback_data: AdmIo, permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, P.IMPORT_MANAGE)
    kind = _kind(IMPORT_KINDS, callback_data.k)
    if not can_import(kind, permissions):
        raise PermissionDenied("missing permission")
    await _leave(state)
    await state.set_state(ImportFlow.file)
    await state.update_data(io_kind=kind)
    await show(query, view.import_prompt(kind))


@router.callback_query(AdmIo.filter(F.a == "t"))
async def template(query: CallbackQuery, callback_data: AdmIo, session: AsyncSession, rbac: RbacService,
                   permissions: frozenset[P], bot: Bot) -> None:
    need_any(permissions, P.IMPORT_MANAGE)
    kind = _kind(IMPORT_KINDS, callback_data.k)
    if not can_import(kind, permissions):
        raise PermissionDenied("missing permission")
    content, name = _imports(session, rbac).template(kind)
    await _send_file(bot, query, content, name, "📄 قالب خالی؛ ردیف‌ها را زیر عنوان‌ها در برگهٔ «داده» بنویس. راهنما در برگهٔ «راهنما» است.")


@router.message(StateFilter(ImportFlow.file, ImportFlow.confirm), F.document)
async def got_file(message: Message, session: AsyncSession, rbac: RbacService, permissions: frozenset[P],
                   state: FSMContext, bot: Bot) -> None:
    need_any(permissions, P.IMPORT_MANAGE)
    data = await state.get_data()
    kind = data.get("io_kind")
    if kind not in IMPORT_KINDS or not can_import(kind, permissions):
        await _leave(state)
        await show(message, view.stale())
        return
    doc = message.document
    name = (doc.file_name or "").lower()
    if not name.endswith(".xlsx") and doc.mime_type != XLSX_MIME:
        await show(message, view.bad_file(kind, "فقط فایل Excel با پسوند xlsx پذیرفته می‌شود."))
        return
    if doc.file_size is not None and doc.file_size > MAX_FILE_BYTES:
        await show(message, view.bad_file(kind, "فایل بزرگ‌تر از ۲ مگابایت است."))
        return
    content = await _fetch(bot, doc.file_id)
    try:
        report = await _imports(session, rbac).preview(message.from_user.id, kind, content)
    except InvalidInput as exc:  # not an xlsx / no matching columns / too many rows: let the admin retry
        await state.set_state(ImportFlow.file)
        await show(message, view.bad_file(kind, view_text(exc)))
        return
    if report.ok:
        await state.set_state(ImportFlow.confirm)
        await state.update_data(io_kind=kind, io_file=doc.file_id, io_sha=report.sha256)
    else:
        await state.set_state(ImportFlow.file)
    await show(message, view.preview(report))


def view_text(exc: InvalidInput) -> str:
    return re.sub(r"<[^>]+>", "", exc.fa or str(exc)).replace("⚠️", "").strip()


@router.message(StateFilter(ImportFlow.file, ImportFlow.confirm), ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def not_a_file(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    kind = data.get("io_kind")
    if kind in IMPORT_KINDS:
        await show(message, view.bad_file(kind, "فایل Excel (.xlsx) را به‌صورت «فایل» بفرست، نه متن یا عکس."))


@router.callback_query(AdmIo.filter(F.a == "c"), ImportFlow.confirm)
async def confirm(query: CallbackQuery, callback_data: AdmIo, session: AsyncSession, rbac: RbacService,
                  permissions: frozenset[P], state: FSMContext, bot: Bot) -> None:
    need_any(permissions, P.IMPORT_MANAGE)
    data = await state.get_data()
    kind, file_id, sha = data.get("io_kind"), data.get("io_file"), data.get("io_sha")
    # Leave the state FIRST: a second tap (or another device) finds nothing to confirm, so it can never apply twice.
    await _leave(state)
    if kind not in IMPORT_KINDS or IMPORT_KINDS.index(kind) != callback_data.k or not file_id or not sha:
        await show(query, view.stale())
        return
    content = await _fetch(bot, file_id)
    if hashlib.sha256(content).hexdigest() != sha:
        await show(query, view.stale())
        return
    report = await _imports(session, rbac).apply(query.from_user.id, kind, content, sha)
    await show(query, view.done(report))


@router.callback_query(AdmIo.filter(F.a == "c"))
async def confirm_stale(query: CallbackQuery) -> None:
    await show(query, view.stale())

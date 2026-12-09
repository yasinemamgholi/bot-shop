"""Admin and role management in Telegram. Admins need ADMIN_MANAGE, roles ROLE_MANAGE; adding an
administrator is owner-only. Every rule (no self edit, no escalation, owner untouchable, cap) lives in
RbacService and is enforced there again; these handlers only drive the screens."""
from collections.abc import Awaitable, Callable

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import AdmRole, AdmUsr
from app.bot.handlers.admin.common import need_any
from app.bot.keyboards.reply.main_menu import MENU_BUTTONS
from app.bot.states.admin import AdminMgmt, RoleMgmt
from app.bot.views import staff_admin as view
from app.core.exceptions import InvalidInput
from app.core.permissions import Permission as P
from app.core.settings import get_settings
from app.db.models import Admin, User
from app.services.rbac import RbacService
from app.utils.message_manager import show
from app.utils.notify import safe_send

router = Router(name="admin_staff")
AfterCommit = list[Callable[[], Awaitable[None]]]


async def _names(session: AsyncSession, ids: list[int]) -> dict[int, str]:
    if not ids:
        return {}
    rows = (await session.execute(select(User.telegram_id, User.full_name, User.first_name, User.username)
                                  .where(User.telegram_id.in_(ids)))).all()
    return {r[0]: (r[1] or r[2] or (f"@{r[3]}" if r[3] else str(r[0]))) for r in rows}


def _tell(after: AfterCommit, bot: Bot, chat: int, text: str) -> None:
    async def job() -> None:
        await safe_send(bot, chat, text)
    after.append(job)


async def _admins_screen(session, rbac, actor: int, is_owner: bool):
    views = await rbac.list_admins(actor)
    names = await _names(session, [v.admin.telegram_id for v in views])
    return view.admin_list(views, names, is_owner, get_settings().max_admins)


async def _admin_card(session, rbac, actor: int, admin_id: int, notice: str | None = None):
    v = await rbac.get_admin(actor, admin_id)
    name = (await _names(session, [v.admin.telegram_id])).get(v.admin.telegram_id)
    return view.admin_card(v, name, notice), v, name


# ------------------------------------------------------------------ admins

@router.callback_query(AdmUsr.filter(F.a == "o"))
async def open_list(query: CallbackQuery, session: AsyncSession, rbac: RbacService, permissions: frozenset[P],
                    is_owner: bool, state: FSMContext) -> None:
    need_any(permissions, P.ADMIN_MANAGE)
    await state.set_state(None)
    await show(query, await _admins_screen(session, rbac, query.from_user.id, is_owner))


@router.callback_query(AdmUsr.filter(F.a == "v"))
async def open_card(query: CallbackQuery, callback_data: AdmUsr, session: AsyncSession, rbac: RbacService,
                    permissions: frozenset[P]) -> None:
    need_any(permissions, P.ADMIN_MANAGE)
    screen, _, _ = await _admin_card(session, rbac, query.from_user.id, callback_data.id)
    await show(query, screen)


@router.callback_query(AdmUsr.filter(F.a == "tg"))
async def toggle_active(query: CallbackQuery, callback_data: AdmUsr, session: AsyncSession, rbac: RbacService,
                        permissions: frozenset[P], bot: Bot, after_commit: AfterCommit) -> None:
    need_any(permissions, P.ADMIN_MANAGE)
    actor = query.from_user.id
    v = await rbac.get_admin(actor, callback_data.id)
    await rbac.set_admin_active(actor, v.admin.telegram_id, not v.admin.is_active)
    _tell(after_commit, bot, v.admin.telegram_id, view.notify_access_changed(not v.admin.is_active))
    screen, _, _ = await _admin_card(session, rbac, actor, callback_data.id, "✅ انجام شد.")
    await show(query, screen)


@router.callback_query(AdmUsr.filter(F.a == "rm"))
async def ask_remove(query: CallbackQuery, callback_data: AdmUsr, permissions: frozenset[P]) -> None:
    need_any(permissions, P.ADMIN_MANAGE)
    await show(query, view.confirm("🗑 <b>حذف ادمین</b>", "این ادمین حذف شود؟ دسترسی‌هایش فوراً قطع می‌شود.",
                                   "🗑 بله، حذف شود", AdmUsr(a="rmy", id=callback_data.id).pack(),
                                   AdmUsr(a="v", id=callback_data.id).pack()))


@router.callback_query(AdmUsr.filter(F.a == "rmy"))
async def remove(query: CallbackQuery, callback_data: AdmUsr, session: AsyncSession, rbac: RbacService,
                 permissions: frozenset[P], is_owner: bool, bot: Bot, after_commit: AfterCommit) -> None:
    need_any(permissions, P.ADMIN_MANAGE)
    actor = query.from_user.id
    v = await rbac.get_admin(actor, callback_data.id)
    await rbac.remove_admin(actor, v.admin.telegram_id)
    _tell(after_commit, bot, v.admin.telegram_id, view.notify_removed())
    await show(query, await _admins_screen(session, rbac, actor, is_owner))


@router.callback_query(AdmUsr.filter(F.a == "rl"))
async def role_picker(query: CallbackQuery, callback_data: AdmUsr, session: AsyncSession, rbac: RbacService,
                      permissions: frozenset[P]) -> None:
    need_any(permissions, P.ADMIN_MANAGE)
    actor = query.from_user.id
    v = await rbac.get_admin(actor, callback_data.id)
    name = (await _names(session, [v.admin.telegram_id])).get(v.admin.telegram_id)
    await show(query, view.role_picker_for_admin(v, await rbac.list_roles(actor), name))


@router.callback_query(AdmUsr.filter(F.a == "tr"))
async def toggle_role(query: CallbackQuery, callback_data: AdmUsr, session: AsyncSession, rbac: RbacService,
                      permissions: frozenset[P], bot: Bot, after_commit: AfterCommit) -> None:
    need_any(permissions, P.ADMIN_MANAGE)
    actor = query.from_user.id
    await rbac.toggle_admin_role(actor, callback_data.id, callback_data.r)
    v = await rbac.get_admin(actor, callback_data.id)
    _tell(after_commit, bot, v.admin.telegram_id, view.notify_access_changed(v.admin.is_active))
    name = (await _names(session, [v.admin.telegram_id])).get(v.admin.telegram_id)
    await show(query, view.role_picker_for_admin(v, await rbac.list_roles(actor), name))


# ------------------------------------------------------------------ add an admin (owner only)

@router.callback_query(AdmUsr.filter(F.a == "new"))
async def new_admin(query: CallbackQuery, is_owner: bool, state: FSMContext, rbac: RbacService) -> None:
    from app.core.exceptions import PermissionDenied
    if not is_owner:
        raise PermissionDenied("owner only", fa="⛔️ فقط مالک می‌تواند ادمین اضافه کند.")
    await state.set_state(AdminMgmt.tid)
    await state.update_data(tid=0, roles=[])
    await show(query, view.ask_telegram_id())


@router.message(AdminMgmt.tid, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def got_tid(message: Message, session: AsyncSession, rbac: RbacService, is_owner: bool, state: FSMContext) -> None:
    from app.core.exceptions import PermissionDenied
    if not is_owner:
        raise PermissionDenied("owner only", fa="⛔️ فقط مالک می‌تواند ادمین اضافه کند.")
    raw = (message.text or "").strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    if not raw.isdigit() or not 5 <= len(raw) <= 15 or int(raw) <= 0:
        raise InvalidInput(fa="⚠️ آیدی باید فقط عدد باشد (۵ تا ۱۵ رقم).")
    tid = int(raw)
    if rbac.is_owner(tid):
        raise InvalidInput(fa="⚠️ این آیدی خود مالک است.")
    if await session.scalar(select(Admin.id).where(Admin.telegram_id == tid)):
        raise InvalidInput(fa="⚠️ این کاربر قبلاً ادمین شده است.")
    await state.update_data(tid=tid, roles=[])
    await show(message, view.pick_roles_for_new(tid, await rbac.list_roles(message.from_user.id), set()))


@router.callback_query(AdmUsr.filter(F.a == "nr"), AdminMgmt.tid)
async def new_toggle_role(query: CallbackQuery, callback_data: AdmUsr, rbac: RbacService, is_owner: bool, state: FSMContext) -> None:
    if not is_owner:
        return
    data = await state.get_data()
    tid, chosen = int(data.get("tid", 0)), set(data.get("roles", []))
    if not tid:
        return
    chosen ^= {callback_data.r}
    await state.update_data(roles=sorted(chosen))
    await show(query, view.pick_roles_for_new(tid, await rbac.list_roles(query.from_user.id), chosen))


@router.callback_query(AdmUsr.filter(F.a == "nd"), AdminMgmt.tid)
async def new_done(query: CallbackQuery, session: AsyncSession, rbac: RbacService, is_owner: bool, state: FSMContext,
                   bot: Bot, after_commit: AfterCommit) -> None:
    if not is_owner:
        return
    data = await state.get_data()
    tid = int(data.get("tid", 0))
    if not tid:
        return
    await rbac.add_admin(query.from_user.id, tid, data.get("roles", []))
    await state.set_state(None)
    _tell(after_commit, bot, tid, view.notify_admin_added())
    await show(query, await _admins_screen(session, rbac, query.from_user.id, is_owner))


# ------------------------------------------------------------------ roles

async def _role_card(rbac, actor, role_id, permissions, is_owner, notice=None):
    return view.role_card(await rbac.get_role(actor, role_id), permissions, is_owner, notice)


@router.callback_query(AdmRole.filter(F.a == "o"))
async def roles_open(query: CallbackQuery, rbac: RbacService, permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, P.ROLE_MANAGE)
    await state.set_state(None)
    await show(query, view.role_list(await rbac.list_roles(query.from_user.id)))


@router.callback_query(AdmRole.filter(F.a == "v"))
async def role_open(query: CallbackQuery, callback_data: AdmRole, rbac: RbacService, permissions: frozenset[P],
                    is_owner: bool) -> None:
    need_any(permissions, P.ROLE_MANAGE)
    await show(query, await _role_card(rbac, query.from_user.id, callback_data.id, permissions, is_owner))


@router.callback_query(AdmRole.filter(F.a == "tp"))
async def role_toggle(query: CallbackQuery, callback_data: AdmRole, rbac: RbacService, permissions: frozenset[P],
                      is_owner: bool) -> None:
    need_any(permissions, P.ROLE_MANAGE)
    if callback_data.p >= len(view.PERMISSIONS):
        raise InvalidInput(fa="⚠️ دسترسی نامعتبر است.")
    await rbac.toggle_role_permission(query.from_user.id, callback_data.id, view.PERMISSIONS[callback_data.p])
    await show(query, await _role_card(rbac, query.from_user.id, callback_data.id, permissions, is_owner))


@router.callback_query(AdmRole.filter(F.a == "new"))
async def role_new(query: CallbackQuery, permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, P.ROLE_MANAGE)
    await state.set_state(RoleMgmt.name)
    await show(query, view.ask_role_name())


@router.message(RoleMgmt.name, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def role_name(message: Message, rbac: RbacService, permissions: frozenset[P], is_owner: bool, state: FSMContext) -> None:
    need_any(permissions, P.ROLE_MANAGE)
    role = await rbac.create_role(message.from_user.id, message.text or "", [])
    await state.set_state(None)
    await show(message, await _role_card(rbac, message.from_user.id, role.id, permissions, is_owner,
                                         "✅ نقش ساخته شد؛ دسترسی‌ها را روشن کن."))


@router.callback_query(AdmRole.filter(F.a == "dl"))
async def role_ask_delete(query: CallbackQuery, callback_data: AdmRole, permissions: frozenset[P]) -> None:
    need_any(permissions, P.ROLE_MANAGE)
    await show(query, view.confirm("🗑 <b>حذف نقش</b>", "نقش حذف شود؟ ادمین‌هایی که فقط این نقش را دارند بی‌دسترسی می‌شوند.",
                                   "🗑 بله، حذف شود", AdmRole(a="dly", id=callback_data.id).pack(),
                                   AdmRole(a="v", id=callback_data.id).pack()))


@router.callback_query(AdmRole.filter(F.a == "dly"))
async def role_delete(query: CallbackQuery, callback_data: AdmRole, rbac: RbacService, permissions: frozenset[P]) -> None:
    need_any(permissions, P.ROLE_MANAGE)
    await rbac.delete_role(query.from_user.id, callback_data.id)
    await show(query, view.role_list(await rbac.list_roles(query.from_user.id)))

"""Staff coupon handlers. View = COUPON_VIEW or COUPON_MANAGE; create/toggle/delete = COUPON_MANAGE.
The service re-checks permissions and validates every value; the wizard only collects answers."""
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import AdmCoupon
from app.bot.handlers.admin.common import need_any
from app.bot.keyboards.reply.main_menu import MENU_BUTTONS
from app.bot.states.admin import CouponWizard as W
from app.bot.views import staff_coupons as view
from app.core.exceptions import Conflict, DomainError
from app.core.permissions import Permission as P
from app.services.coupons import CODE_RE, CouponService, normalize_code, parse_int
from app.services.rbac import RbacService
from app.utils.message_manager import show

router = Router(name="admin_coupons")
READ = (P.COUPON_VIEW, P.COUPON_MANAGE)
STATE_OF = {"code": W.code, "value": W.value, "cap": W.cap, "minimum": W.minimum,
            "limit": W.limit, "per_user": W.per_user, "days": W.days}
NAME_OF = {s.state: n for n, s in STATE_OF.items()}


def _svc(session: AsyncSession, rbac: RbacService) -> CouponService:
    return CouponService(session, rbac)


async def _card(session, rbac, actor, cid, page, permissions, notice=None):
    coupon, used = await _svc(session, rbac).get(actor, cid)
    return view.coupon_card(coupon, used, P.COUPON_MANAGE in permissions, page, notice)


@router.callback_query(AdmCoupon.filter(F.a == "o"))
async def open_list(query: CallbackQuery, callback_data: AdmCoupon, session: AsyncSession, rbac: RbacService,
                    permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, *READ)
    await state.set_state(None)
    page = await _svc(session, rbac).list(query.from_user.id, callback_data.p)
    await show(query, view.coupon_list(page, P.COUPON_MANAGE in permissions))


@router.callback_query(AdmCoupon.filter(F.a == "v"))
async def open_card(query: CallbackQuery, callback_data: AdmCoupon, session: AsyncSession, rbac: RbacService,
                    permissions: frozenset[P]) -> None:
    need_any(permissions, *READ)
    await show(query, await _card(session, rbac, query.from_user.id, callback_data.id, callback_data.p, permissions))


@router.callback_query(AdmCoupon.filter(F.a == "tg"))
async def toggle(query: CallbackQuery, callback_data: AdmCoupon, session: AsyncSession, rbac: RbacService,
                 permissions: frozenset[P]) -> None:
    need_any(permissions, P.COUPON_MANAGE)
    svc = _svc(session, rbac)
    coupon, _ = await svc.get(query.from_user.id, callback_data.id)
    await svc.set_active(query.from_user.id, coupon.id, not coupon.is_active)
    await show(query, await _card(session, rbac, query.from_user.id, coupon.id, callback_data.p, permissions, "✅ انجام شد."))


@router.callback_query(AdmCoupon.filter(F.a == "dl"))
async def ask_delete(query: CallbackQuery, callback_data: AdmCoupon, session: AsyncSession, rbac: RbacService,
                     permissions: frozenset[P]) -> None:
    need_any(permissions, P.COUPON_MANAGE)
    coupon, _ = await _svc(session, rbac).get(query.from_user.id, callback_data.id)
    await show(query, view.confirm_delete(coupon, callback_data.p))


@router.callback_query(AdmCoupon.filter(F.a == "dly"))
async def delete(query: CallbackQuery, callback_data: AdmCoupon, session: AsyncSession, rbac: RbacService,
                 permissions: frozenset[P]) -> None:
    need_any(permissions, P.COUPON_MANAGE)
    svc = _svc(session, rbac)
    await svc.delete(query.from_user.id, callback_data.id)
    await show(query, view.coupon_list(await svc.list(query.from_user.id, callback_data.p), True))


# ------------------------------------------------------------------ creation wizard

@router.callback_query(AdmCoupon.filter(F.a == "new"))
async def new(query: CallbackQuery, permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, P.COUPON_MANAGE)
    await state.set_state(W.code)
    await state.update_data(cw={})
    await show(query, view.ask_step("code", "percent"))


@router.callback_query(AdmCoupon.filter(F.a == "k"), W.value)
async def pick_kind(query: CallbackQuery, callback_data: AdmCoupon, permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, P.COUPON_MANAGE)
    cw = dict((await state.get_data()).get("cw") or {})
    cw["kind"] = "fixed" if callback_data.id == 1 else "percent"
    await state.update_data(cw=cw)
    await show(query, view.ask_step("value", cw["kind"]))


def _next(name: str, kind: str) -> str | None:
    i = view.ORDER.index(name) + 1
    nxt = view.ORDER[i] if i < len(view.ORDER) else None
    if nxt == "cap" and kind != "percent":
        return _next("cap", kind)  # fixed coupons have no cap step
    return nxt


@router.message(W.code, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def got_code(message: Message, session: AsyncSession, rbac: RbacService, state: FSMContext, permissions: frozenset[P]) -> None:
    need_any(permissions, P.COUPON_MANAGE)
    code = normalize_code(message.text or "")
    if not CODE_RE.match(code):
        await show(message, view.ask_step("code", "percent", "⚠️ کد باید ۳ تا ۲۰ حرف انگلیسی/عدد (با - یا _) باشد."))
        return
    if await _svc(session, rbac).code_exists(code):  # fail at the first step, not after seven answers
        await show(message, view.ask_step("code", "percent", "⚠️ این کد قبلاً ثبت شده است؛ کد دیگری بنویس."))
        return
    await state.update_data(cw={"code": code})
    await state.set_state(W.value)  # the kind button is on the screen shown for this state
    await show(message, view.ask_kind(code))


@router.message(W.value, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def got_step(message: Message, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, P.COUPON_MANAGE)
    await _advance(message, session, rbac, state, "value")


@router.message(W.cap, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
@router.message(W.minimum, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
@router.message(W.limit, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
@router.message(W.per_user, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
@router.message(W.days, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_BUTTONS))
async def got_other(message: Message, session: AsyncSession, rbac: RbacService, permissions: frozenset[P], state: FSMContext) -> None:
    need_any(permissions, P.COUPON_MANAGE)
    name = NAME_OF[await state.get_state()]
    await _advance(message, session, rbac, state, name)


async def _advance(message, session, rbac, state, name: str) -> None:
    cw = dict((await state.get_data()).get("cw") or {})
    kind = cw.get("kind")
    if name == "value" and kind is None:  # typed text before choosing the kind
        await show(message, view.ask_kind(cw.get("code", "")))
        return
    text = message.text or ""
    try:
        if name == "value":
            cw["value"] = parse_int(text, "درصد" if kind == "percent" else "مبلغ", 1, 100 if kind == "percent" else 1_000_000_000)
        elif name == "cap":
            cw["cap"] = parse_int(text, "سقف", 0, 1_000_000_000)
        elif name == "minimum":
            cw["minimum"] = parse_int(text, "حداقل خرید", 0, 1_000_000_000)
        elif name == "limit":
            cw["limit"] = parse_int(text, "سقف استفاده", 0, 10_000_000)
        elif name == "per_user":
            cw["per_user"] = parse_int(text, "سقف هر مشتری", 1, 1000)
        elif name == "days":
            cw["days"] = parse_int(text, "تعداد روز", 0, 3650)
    except DomainError as exc:
        await show(message, view.ask_step(name, kind or "percent", exc.fa))
        return
    await state.update_data(cw=cw)
    nxt = _next(name, kind)
    if nxt is not None:
        await state.set_state(STATE_OF[nxt])
        await show(message, view.ask_step(nxt, kind))
        return
    actor = message.from_user.id
    svc = CouponService(session, rbac)
    try:
        coupon = await svc.create(
            actor, code=cw["code"], kind=kind, value=cw["value"], max_discount=cw.get("cap") or None,
            min_subtotal=cw.get("minimum", 0), usage_limit=cw.get("limit") or None,
            per_user_limit=cw.get("per_user", 1), expires_in_days=cw.get("days") or None,
        )
    except Conflict:  # created by someone else meanwhile: ask for another code, keep nothing stale
        await state.set_state(W.code)
        await state.update_data(cw={})
        await show(message, view.ask_step("code", "percent", "⚠️ این کد همین الان ثبت شد؛ کد دیگری بنویس."))
        return
    await state.set_state(None)
    await state.update_data(cw=None)
    c, used = await svc.get(actor, coupon.id)
    await show(message, view.coupon_card(c, used, True, 1, "✅ کد ساخته شد."))

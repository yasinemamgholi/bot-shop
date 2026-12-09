p="app/services/coupons.py"
s=open(p,encoding="utf-8").read()
old='''    if not text.isdigit() or not lo <= int(text) <= hi:'''
assert old in s
s=s.replace(old,'''    if not (text.isascii() and text.isdigit()) or not lo <= int(text) <= hi:''')
s=s.replace('''    async def redeem(''','''    async def code_exists(self, code: str) -> bool:
        return await self._s.scalar(select(Coupon.id).where(Coupon.code == normalize_code(code))) is not None

    async def redeem(''',1)
open(p,"w",encoding="utf-8").write(s)

p="app/bot/handlers/admin/coupons.py"
s=open(p,encoding="utf-8").read()
old='''async def got_code(message: Message, state: FSMContext, permissions: frozenset[P]) -> None:
    need_any(permissions, P.COUPON_MANAGE)
    code = normalize_code(message.text or "")
    if not CODE_RE.match(code):
        await show(message, view.ask_step("code", "percent", "⚠️ کد باید ۳ تا ۲۰ حرف انگلیسی/عدد (با - یا _) باشد."))
        return'''
new='''async def got_code(message: Message, session: AsyncSession, rbac: RbacService, state: FSMContext, permissions: frozenset[P]) -> None:
    need_any(permissions, P.COUPON_MANAGE)
    code = normalize_code(message.text or "")
    if not CODE_RE.match(code):
        await show(message, view.ask_step("code", "percent", "⚠️ کد باید ۳ تا ۲۰ حرف انگلیسی/عدد (با - یا _) باشد."))
        return
    if await _svc(session, rbac).code_exists(code):  # fail at the first step, not after seven answers
        await show(message, view.ask_step("code", "percent", "⚠️ این کد قبلاً ثبت شده است؛ کد دیگری بنویس."))
        return'''
assert old in s
s=s.replace(old,new)
# a race at the very end still returns the admin to the code step instead of a dead end
old='''    coupon = await svc.create(
        actor, code=cw["code"], kind=kind, value=cw["value"], max_discount=cw.get("cap") or None,
        min_subtotal=cw.get("minimum", 0), usage_limit=cw.get("limit") or None,
        per_user_limit=cw.get("per_user", 1), expires_in_days=cw.get("days") or None,
    )'''
new='''    try:
        coupon = await svc.create(
            actor, code=cw["code"], kind=kind, value=cw["value"], max_discount=cw.get("cap") or None,
            min_subtotal=cw.get("minimum", 0), usage_limit=cw.get("limit") or None,
            per_user_limit=cw.get("per_user", 1), expires_in_days=cw.get("days") or None,
        )
    except Conflict:  # created by someone else meanwhile: ask for another code, keep nothing stale
        await state.set_state(W.code)
        await state.update_data(cw={})
        await show(message, view.ask_step("code", "percent", "⚠️ این کد همین الان ثبت شد؛ کد دیگری بنویس."))
        return'''
assert old in s
s=s.replace(old,new)
s=s.replace("from app.core.exceptions import DomainError","from app.core.exceptions import Conflict, DomainError")
open(p,"w",encoding="utf-8").write(s)

p="app/bot/handlers/checkout.py"
s=open(p,encoding="utf-8").read()
old='''    quote = await CheckoutService(session, cart_policy).quote(
        user.id, method_id=co.get("m", 0), address_id=co.get("a"), lock=False, coupon_code=co.get("c"),
    )
    await _save(state, r=quote.cart.revision)
    await show(target, view.summary(quote, quote.address is not None))'''
new='''    notice = None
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
    await show(target, view.summary(quote, quote.address is not None, notice))'''
assert old in s
s=s.replace(old,new)
open(p,"w",encoding="utf-8").write(s)

p="app/bot/views/checkout.py"
s=open(p,encoding="utf-8").read()
s=s.replace("def summary(q: Quote, with_address: bool) -> Screen:","def summary(q: Quote, with_address: bool, notice: str | None = None) -> Screen:")
s=s.replace('''    lines += [SEPARATOR, f"💰 <b>مبلغ قابل پرداخت: {format_price(q.total)}</b>"]
    kb = InlineKeyboardBuilder()
    kb.row(_b("✅ تأیید و ادامه به پرداخت"''','''    lines += [SEPARATOR, f"💰 <b>مبلغ قابل پرداخت: {format_price(q.total)}</b>"]
    if notice:
        lines += ["", notice]
    kb = InlineKeyboardBuilder()
    kb.row(_b("✅ تأیید و ادامه به پرداخت"''')
open(p,"w",encoding="utf-8").write(s)

p="app/bot/states/checkout.py"
s=open(p,encoding="utf-8").read()
s+='''

class CouponEntry(StatesGroup):
    """Customer typing a discount code during checkout (the chosen code is kept in FSM data `co`)."""

    code = State()
'''
open(p,"w",encoding="utf-8").write(s)

p="app/bot/views/checkout.py"
s=open(p,encoding="utf-8").read()
s=s.replace('''    lines += [SEPARATOR, f"💰 <b>مبلغ قابل پرداخت: {format_price(q.total)}</b>"]
    kb = InlineKeyboardBuilder()
    kb.row(_b("✅ تأیید و ادامه به پرداخت", CoCb(a="pay", r=q.cart.revision).pack()))''','''    if q.coupon is not None:
        lines += [f"🎟 کد تخفیف <code>{esc(q.coupon.code)}</code>: −{format_price(q.discount)}"]
    lines += [SEPARATOR, f"💰 <b>مبلغ قابل پرداخت: {format_price(q.total)}</b>"]
    kb = InlineKeyboardBuilder()
    kb.row(_b("✅ تأیید و ادامه به پرداخت", CoCb(a="pay", r=q.cart.revision).pack()))
    if q.coupon is not None:
        kb.row(_b("🎟 تغییر کد", CoCb(a="cp").pack()), _b("✖️ حذف کد", CoCb(a="cx").pack()))
    else:
        kb.row(_b("🎟 کد تخفیف دارم", CoCb(a="cp").pack()))''')
s=s.replace('''def confirm_delete_address''','''def ask_coupon(error: str | None = None) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("✖️ انصراف", CoCb(a="cc").pack()))
    err = f"{error}\n\n" if error else ""
    return Screen(f"🎟 <b>کد تخفیف</b>\n{SEPARATOR}\n{err}کد را بفرست (مثلاً <code>NOROUZ</code>):", kb.as_markup())


def confirm_delete_address''',1)
open(p,"w",encoding="utf-8").write(s)

p="app/bot/handlers/checkout.py"
s=open(p,encoding="utf-8").read()
s=s.replace('''    quote = await CheckoutService(session, cart_policy).quote(
        user.id, method_id=co.get("m", 0), address_id=co.get("a"), lock=False
    )''','''    quote = await CheckoutService(session, cart_policy).quote(
        user.id, method_id=co.get("m", 0), address_id=co.get("a"), lock=False, coupon_code=co.get("c"),
    )''')
s=s.replace('''        user.id, method_id=co.get("m", 0), address_id=co.get("a"), expected_revision=callback_data.r,
    )''','''        user.id, method_id=co.get("m", 0), address_id=co.get("a"), expected_revision=callback_data.r,
        coupon_code=co.get("c"),
    )''')
s=s.replace('''# ----------------------------------------------------------------------------- confirm
''','''# ----------------------------------------------------------------------------- coupon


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
''')
s=s.replace("from app.bot.states.checkout import AddressWizard as W","from app.bot.states.checkout import AddressWizard as W\nfrom app.bot.states.checkout import CouponEntry\nfrom app.services.coupons import CouponInvalid, normalize_code")
open(p,"w",encoding="utf-8").write(s)

# order screens show the discount
p="app/bot/views/orders.py"
s=open(p,encoding="utf-8").read()
s=s.replace('''             f"💰 مبلغ: <b>{format_price(payment.amount)}</b>"]''','''             f"💰 مبلغ: <b>{format_price(payment.amount)}</b>"]
    if order.discount:
        lines.append(f"🎟 تخفیف ({esc(order.coupon_code or '')}): −{format_price(order.discount)}")''')
open(p,"w",encoding="utf-8").write(s)
p="app/bot/views/staff_orders.py"
s=open(p,encoding="utf-8").read()
s=s.replace('''        f"{o.shipping_icon} {esc(o.shipping_name)}: {format_price(o.shipping_fee)}",''','''        f"{o.shipping_icon} {esc(o.shipping_name)}: {format_price(o.shipping_fee)}",
        *([f"🎟 تخفیف ({esc(o.coupon_code or '')}): −{format_price(o.discount)}"] if o.discount else []),''')
open(p,"w",encoding="utf-8").write(s)

p="app/bot/callbacks.py"
s=open(p,encoding="utf-8").read()
s=s.replace("       ary confirm remove | bk back | ca cancel address entry | pay confirm","       ary confirm remove | bk back | ca cancel address entry | pay confirm\n       cp ask coupon | cc cancel coupon entry | cx remove coupon")
open(p,"w",encoding="utf-8").write(s)

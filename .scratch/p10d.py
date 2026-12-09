p="app/bot/views/checkout.py"
s=open(p,encoding="utf-8").read()
a=s.index("def ask_coupon")
b=s.index("def confirm_delete_address")
new='''def ask_coupon(error: str | None = None) -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(_b("✖️ انصراف", CoCb(a="cc").pack()))
    err = f"{error}\n\n" if error else ""
    return Screen(f"🎟 <b>کد تخفیف</b>\n{SEPARATOR}\n{err}کد را بفرست (مثلاً <code>NOROUZ</code>):", kb.as_markup())


'''
s=s[:a]+new+s[b:]
open(p,"w",encoding="utf-8").write(s)

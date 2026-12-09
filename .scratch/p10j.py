p="tests/test_coupons.py"
s=open(p,encoding="utf-8").read()
old='''    await h.press(btn(h, "کد تخفیف").callback_data)  # opens the entry screen
    await h.press("co:cc:0:0")'''
assert old in s
s=s.replace(old,'''    await h.press(btn(h, "تغییر کد").callback_data)  # opens the entry screen
    await h.press("co:cc:0:0")''')
open(p,"w",encoding="utf-8").write(s)

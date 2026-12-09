p = "scripts/live_smoke.py"
s = open(p, encoding="utf-8").read()
marker = "        # 6) second order -> cancel releases stock"
add = '''        # 5c) broadcast: the owner composes one, sends the test message to himself, then cancels before it goes out
        await d.text("/admin")
        check(button(d, "پیام همگانی") is not None, "panel shows the broadcast button")
        await d.press("abc:o:0:1")
        await d.press("abc:new:0:1")
        await d.press("abc:au:0:1")
        await d.text("پیام آزمایشی ربات — لطفاً نادیده بگیرید")
        await d.press("abc:np:0:1")
        check("پیش‌نمایش" in (d.last_sent.text or ""), "broadcast preview renders")
        calls = await d.press("abc:ts:0:1")
        check(not any("!" in c for c in calls), f"test message sent to the owner ({calls})")
        async with factory() as s:
            check(await s.scalar(select(func.count()).select_from(Broadcast)) == before_broadcasts, "preview created no broadcast")

'''
assert marker in s
s = s.replace(marker, add + marker, 1)
s = s.replace("    created_coupon = None\n", "    created_coupon = None\n    before_broadcasts = 0\n", 1)
s = s.replace("            before_orders = set(", "            before_broadcasts = await s.scalar(select(func.count()).select_from(Broadcast)) or 0\n            before_orders = set(", 1)
s = s.replace("from sqlalchemy import delete, select, text, update", "from sqlalchemy import delete, func, select, text, update", 1)
s = s.replace("    Cart, CartItem, Coupon,", "    Broadcast, Cart, CartItem, Coupon,", 1)
open(p, "w", encoding="utf-8").write(s)

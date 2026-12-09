p="scripts/live_smoke.py"
s=open(p,encoding="utf-8").read()
# 1) coupon wizard + usage in the first order
s=s.replace('''        # 4) buy the shoe''','''        # 3b) owner creates a coupon through the chat wizard
        await d.press("acp:o:0:1")
        await d.press("acp:new:0:1")
        await d.text("livetest10")
        await d.press("acp:k:0:1")
        for a in ["10", "0", "0", "0", "1", "1"]:
            await d.text(a)
        async with factory() as s:
            created_coupon = await s.scalar(select(Coupon.id).where(Coupon.code == "LIVETEST10"))
        check(created_coupon is not None, "owner created a coupon through the chat wizard")

        # 4) buy the shoe''',1)
s=s.replace('''        check(button(d, "تأیید") is not None, "summary screen reached")
        pay = button(d, "تأیید").callback_data''','''        check(button(d, "تأیید") is not None, "summary screen reached")
        await d.press(button(d, "کد تخفیف").callback_data)
        await d.text("LIVETEST10")
        check("LIVETEST10" in (d.last_sent.text or ""), "coupon shown on the summary")
        pay = button(d, "تأیید").callback_data''',1)
s=s.replace('''            order = new[0]''','''            order = new[0]
            check(order.discount > 0 and order.coupon_code == "LIVETEST10", f"order stores the discount ({order.discount})")''',1)
s=s.replace("    created_card = None\n","    created_card = None\n    created_coupon = None\n",1)
s=s.replace('''            if created_card:''','''            if created_coupon:
                await s.execute(delete(CouponRedemption).where(CouponRedemption.coupon_id == created_coupon))
            if created_card:''',1)
s=s.replace('''                await s.execute(delete(PaymentAccount).where(PaymentAccount.id == created_card))
            await s.commit()''','''                await s.execute(delete(PaymentAccount).where(PaymentAccount.id == created_card))
            if created_coupon:
                await s.execute(delete(Coupon).where(Coupon.id == created_coupon))
            await s.commit()''',1)
s=s.replace("    Cart, CartItem, Order,","    Cart, CartItem, Coupon, CouponRedemption, Order,",1)
open(p,"w",encoding="utf-8").write(s)

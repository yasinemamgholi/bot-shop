p="app/bot/handlers/admin/coupons.py"
s=open(p,encoding="utf-8").read()
s=s.replace("@router.message(StateFilter := W.code, F.text","@router.message(W.code, F.text")
open(p,"w",encoding="utf-8").write(s)
p="app/bot/handlers/admin/__init__.py"
s=open(p,encoding="utf-8").read()
s=s.replace("from app.bot.handlers.admin import errors,","from app.bot.handlers.admin import coupons, errors,")
s=s.replace("orders.router, staff.router,","orders.router, staff.router, coupons.router,")
open(p,"w",encoding="utf-8").write(s)
p="app/bot/views/admin.py"
s=open(p,encoding="utf-8").read()
s=s.replace('''    if P.ADMIN_MANAGE in permissions:
        from app.bot.callbacks import AdmUsr''','''    if permissions & {P.COUPON_VIEW, P.COUPON_MANAGE}:
        from app.bot.callbacks import AdmCoupon
        kb.row(_b("🎟 کدهای تخفیف", AdmCoupon(a="o").pack()))
        added = True
    if P.ADMIN_MANAGE in permissions:
        from app.bot.callbacks import AdmUsr''',1)
open(p,"w",encoding="utf-8").write(s)

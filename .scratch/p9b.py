p="app/bot/handlers/admin/__init__.py"
s=open(p,encoding="utf-8").read()
s=s.replace("products, shipping, wizard","products, shipping, staff, wizard")
s=s.replace("payments.router, orders.router, panel.router","payments.router, orders.router, staff.router, panel.router")
open(p,"w",encoding="utf-8").write(s)
p="app/bot/views/admin.py"
s=open(p,encoding="utf-8").read()
s=s.replace('''    if is_owner:  # payment cards: owner only''','''    if P.ADMIN_MANAGE in permissions:
        from app.bot.callbacks import AdmUsr
        kb.row(_b("🛡 ادمین‌ها", AdmUsr(a="o").pack()))
        added = True
    if P.ROLE_MANAGE in permissions:
        from app.bot.callbacks import AdmRole
        kb.row(_b("🎭 نقش‌ها", AdmRole(a="o").pack()))
        added = True
    if is_owner:  # payment cards: owner only''',1)
open(p,"w",encoding="utf-8").write(s)

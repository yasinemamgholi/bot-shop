p = "app/bot/handlers/admin/__init__.py"
s = open(p, encoding="utf-8").read()
s = s.replace("from app.bot.handlers.admin import coupons, errors,", "from app.bot.handlers.admin import broadcast, coupons, errors,")
s = s.replace("staff.router, coupons.router,", "staff.router, coupons.router, broadcast.router,")
open(p, "w", encoding="utf-8").write(s)

p = "app/bot/dispatcher.py"
s = open(p, encoding="utf-8").read()
s = s.replace("from app.bot.handlers import admin, cart,", "from app.bot.handlers import admin, broadcast_optout, cart,")
s = s.replace("    dp.include_router(start.router)\n", "    dp.include_router(start.router)\n    dp.include_router(broadcast_optout.router)\n", 1)
open(p, "w", encoding="utf-8").write(s)

p = "app/bot/views/admin.py"
s = open(p, encoding="utf-8").read()
s = s.replace("    if P.ADMIN_MANAGE in permissions:\n        from app.bot.callbacks import AdmUsr",
              "    if permissions & {P.BROADCAST_VIEW, P.BROADCAST_SEND}:\n        from app.bot.callbacks import AdmBc\n        kb.row(_b(\"📣 پیام همگانی\", AdmBc(a=\"o\").pack()))\n        added = True\n    if P.ADMIN_MANAGE in permissions:\n        from app.bot.callbacks import AdmUsr", 1)
open(p, "w", encoding="utf-8").write(s)

p = "app/main.py"
s = open(p, encoding="utf-8").read()
s = s.replace("from app.services.expiry_worker import run_forever", "from app.services.broadcast_worker import run_forever as broadcast_forever\nfrom app.services.expiry_worker import run_forever")
s = s.replace("    worker = asyncio.create_task(run_forever(session_factory, bot))\n", "    worker = asyncio.create_task(run_forever(session_factory, bot))\n    bc_worker = asyncio.create_task(broadcast_forever(session_factory, bot))\n")
s = s.replace("        worker.cancel()\n        await asyncio.gather(worker, return_exceptions=True)", "        worker.cancel()\n        bc_worker.cancel()\n        await asyncio.gather(worker, bc_worker, return_exceptions=True)")
open(p, "w", encoding="utf-8").write(s)

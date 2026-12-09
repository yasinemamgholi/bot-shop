"""Admin panel handlers (Telegram-side RBAC UI).

All routers here only see staff: `IsStaff` is a router-level filter, so customers (and
forged admin callbacks from customers) fall through silently to the default handlers.
`errors.py` turns domain errors into friendly Persian messages.
"""
from aiogram import F, Router

from app.bot.filters.permission import IsStaff
from app.bot.handlers.admin import broadcast, coupons, data_io, errors, store as store_handlers, orders, panel, payments, products, reports, shipping, staff, wizard
from app.bot.handlers.admin.panel import cmd_admin

router = Router(name="admin")
# Permission details must never be posted into groups.
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.message.chat.type == "private")
router.message.filter(IsStaff())
router.callback_query.filter(IsStaff())

# Order matters: product price confirmation before the wizard's catch-all stale handler.
router.include_routers(products.router, wizard.router, shipping.router, payments.router, orders.router, staff.router, coupons.router, broadcast.router, reports.router, data_io.router, store_handlers.router, panel.router)

errors_router = errors.router

__all__ = ["router", "cmd_admin", "errors_router"]

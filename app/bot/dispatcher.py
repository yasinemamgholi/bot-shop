from aiogram import Dispatcher
from aiogram.fsm.storage.redis import DefaultKeyBuilder, RedisStorage
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bot.handlers import admin, broadcast_optout, cart, catalog, checkout, menu, orders, start
from app.bot.middlewares.admin import AdminMiddleware
from app.bot.middlewares.db import DbSessionMiddleware
from app.bot.middlewares.store import StoreConfigMiddleware
from app.bot.middlewares.user import UserMiddleware
from app.core.settings import Settings
from app.services.cart import CartPolicy


def create_dispatcher(
    redis: Redis, session_factory: async_sessionmaker[AsyncSession], settings: Settings
) -> Dispatcher:
    storage = RedisStorage(redis, key_builder=DefaultKeyBuilder(with_destiny=True))
    # Per-user event lock: albums (several photos at once) and double taps must not interleave
    # read-modify-write cycles on the FSM draft. Tests pass a stand-in instead of real Redis.
    isolation = storage.create_isolation() if isinstance(redis, Redis) else None
    dp = Dispatcher(storage=storage, events_isolation=isolation)
    dp.workflow_data["order_cfg"] = (settings.payment_timeout_minutes, settings.max_open_orders)
    dp.workflow_data["cart_policy"] = CartPolicy(settings.cart_max_lines, settings.cart_max_quantity)

    # Order matters: session -> user (registers/bans) -> admin (permissions).
    dp.update.outer_middleware(DbSessionMiddleware(session_factory))
    dp.update.outer_middleware(StoreConfigMiddleware(settings))
    dp.update.outer_middleware(UserMiddleware())
    dp.update.outer_middleware(
        AdminMiddleware(owner_id=settings.owner_id, max_admins=settings.max_admins)
    )

    dp.include_router(admin.errors_router)
    dp.include_router(start.router)
    dp.include_router(broadcast_optout.router)
    dp.include_router(admin.router)
    dp.include_router(checkout.router)
    dp.include_router(orders.router)
    dp.include_router(cart.router)
    dp.include_router(catalog.router)
    dp.include_router(menu.router)
    return dp

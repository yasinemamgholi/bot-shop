"""Background sweep: cancels unpaid orders past their window and releases the reservation.

One advisory lock (70073) makes it single-instance across processes; each sweep is ONE short
transaction, and customers are told only after the commit."""
import asyncio
import logging

from aiogram import Bot
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bot.views.staff_orders import notify_expired
from app.services.order_admin import OrderAdminService
from app.utils.notify import safe_send

logger = logging.getLogger(__name__)
LOCK_KEY = 70073


class _NoRbac:  # the sweep is a system action: no actor, no permission check
    _owner_id = 0

    async def permissions_of(self, _id):
        return frozenset()


async def sweep_once(factory: async_sessionmaker[AsyncSession], bot: Bot | None = None) -> int:
    async with factory() as session:
        got = await session.scalar(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": LOCK_KEY})
        if not got:
            return 0
        outcomes = await OrderAdminService(session, _NoRbac()).expire_due()
        await session.commit()
    if bot is not None:
        for out in outcomes:
            await safe_send(bot, out.customer_telegram_id, notify_expired(out.order.number))
    return len(outcomes)


async def run_forever(factory: async_sessionmaker[AsyncSession], bot: Bot, interval: int = 60) -> None:
    while True:
        try:
            n = await sweep_once(factory, bot)
            if n:
                logger.info("expired %s unpaid orders", n)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - keep the worker alive
            logger.exception("expiry sweep failed")
        await asyncio.sleep(interval)

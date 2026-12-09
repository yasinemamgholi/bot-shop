import asyncio
import logging

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from redis.asyncio import Redis

from app.bot.dispatcher import create_dispatcher
from app.core.logging import setup_logging
from app.core.settings import get_settings
from app.services.broadcast_worker import run_forever as broadcast_forever
from app.services.expiry_worker import run_forever
from app.db.session import create_engine, create_session_factory

logger = logging.getLogger(__name__)


async def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level)

    engine = create_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    redis = Redis.from_url(settings.redis_url)
    bot = Bot(
        token=settings.bot_token.get_secret_value(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = create_dispatcher(redis, session_factory, settings)

    worker = asyncio.create_task(run_forever(session_factory, bot))
    bc_worker = asyncio.create_task(broadcast_forever(session_factory, bot))
    try:
        await redis.ping()
        logger.info("Starting bot polling")
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        logger.info("Shutting down")
        worker.cancel()
        bc_worker.cancel()
        await asyncio.gather(worker, bc_worker, return_exceptions=True)
        await bot.session.close()
        await redis.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())

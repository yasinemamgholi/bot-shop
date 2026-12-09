import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


class DbSessionMiddleware(BaseMiddleware):
    """One DB session (one transaction) per update.

    Commits when the handler finishes without raising, rolls back otherwise.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        after_commit: list[Callable[[], Awaitable[None]]] = []
        data["after_commit"] = after_commit  # side effects (notifications) that need committed state
        async with self._session_factory() as session:
            data["session"] = session
            try:
                result = await handler(event, data)
                await session.commit()
            except BaseException:
                await session.rollback()
                raise
        for job in after_commit:
            try:
                await job()
            except Exception:  # noqa: BLE001 - a failed notification never undoes committed work
                logger.warning("after-commit job failed", exc_info=True)
        return result

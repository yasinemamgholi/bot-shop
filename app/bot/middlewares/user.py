from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update
from aiogram.types import User as TgUser
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.user import TelegramProfile, register_or_touch


class UserMiddleware(BaseMiddleware):
    """Registers/refreshes the user for every update and drops updates from banned users.

    Registered as an outer middleware on `dp.update`, after aiogram's own
    UserContext middleware, so `event_from_user` is already in `data`.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: Update,
        data: dict[str, Any],
    ) -> Any:
        tg_user: TgUser | None = data.get("event_from_user")
        if tg_user is None or tg_user.is_bot:
            return await handler(event, data)

        session: AsyncSession = data["session"]
        user = await register_or_touch(
            session,
            TelegramProfile(
                telegram_id=tg_user.id,
                first_name=tg_user.first_name,
                last_name=tg_user.last_name,
                username=tg_user.username,
                language_code=tg_user.language_code,
            ),
        )
        if user.is_banned:
            return None
        data["user"] = user
        return await handler(event, data)

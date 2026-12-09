from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject
from aiogram.types import User as TgUser
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Permission
from app.services.rbac import RbacService


class AdminMiddleware(BaseMiddleware):
    """Resolves the caller's effective permissions from the database on every update.

    Injects `permissions` (frozenset) and `is_owner`. Nothing is cached, so revoking a
    permission takes effect on the very next update.
    """

    def __init__(self, owner_id: int, max_admins: int) -> None:
        self._owner_id = owner_id
        self._max_admins = max_admins

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_user: TgUser | None = data.get("event_from_user")
        permissions: frozenset[Permission] = frozenset()
        is_owner = False
        if tg_user is not None:
            session: AsyncSession = data["session"]
            rbac = RbacService(session, owner_id=self._owner_id, max_admins=self._max_admins)
            permissions = await rbac.permissions_of(tg_user.id)
            is_owner = rbac.is_owner(tg_user.id)
            if not is_owner:
                # No-op for customers (the UPDATE matches no admin row); does not depend on
                # permissions, so an admin who has no role yet is still tracked.
                await rbac.touch_activity(tg_user.id)
        data["permissions"] = permissions
        data["is_owner"] = is_owner
        data["rbac"] = (
            RbacService(data["session"], owner_id=self._owner_id, max_admins=self._max_admins)
            if "session" in data
            else None
        )
        return await handler(event, data)

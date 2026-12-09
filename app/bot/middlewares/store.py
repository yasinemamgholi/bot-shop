from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from app.core.settings import Settings
from app.services.store_settings import load_config


class StoreConfigMiddleware(BaseMiddleware):
    """Loads the runtime store settings (DB over env defaults) for this update and exposes them to handlers as
    `store`, `cart_policy` and `order_cfg`, so an admin's change applies to the very next action."""

    def __init__(self, env: Settings) -> None:
        self._env = env

    async def __call__(self, handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
                       event: TelegramObject, data: dict[str, Any]) -> Any:
        config = await load_config(data["session"], self._env)
        data["store"] = config
        data["cart_policy"] = config.cart_policy
        data["order_cfg"] = config.order_cfg
        return await handler(event, data)

"""Notifications sent AFTER the database commit. A failed send (blocked bot, network) never
undoes the committed decision; blocked users are flagged."""
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramAPIError

logger = logging.getLogger(__name__)


async def safe_send(bot: Bot, chat_id: int, text: str, *, photo: str | None = None, document: str | None = None) -> bool:
    try:
        if photo:
            await bot.send_photo(chat_id, photo, caption=text)
        elif document:
            await bot.send_document(chat_id, document, caption=text)
        else:
            await bot.send_message(chat_id, text)
        return True
    except TelegramForbiddenError:
        logger.info("user %s blocked the bot", chat_id)
    except TelegramAPIError:
        logger.warning("could not notify %s", chat_id, exc_info=True)
    return False

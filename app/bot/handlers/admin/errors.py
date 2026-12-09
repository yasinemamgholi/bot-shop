"""Turns domain errors raised inside handlers into a clear Persian message.

The exception reaches here after `DbSessionMiddleware` rolled the transaction back, so a
failed action never leaves partial writes behind.
"""
import logging
import re

from aiogram import Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import ErrorEvent

from app.core.exceptions import DomainError, PermissionDenied

logger = logging.getLogger(__name__)
router = Router(name="domain_errors")

_TAGS = re.compile(r"<[^>]+>")


@router.errors()
async def on_domain_error(event: ErrorEvent) -> bool:
    exc = event.exception
    if not isinstance(exc, DomainError):
        return False  # let other handlers / aiogram's default logging deal with it
    if isinstance(exc, PermissionDenied):
        text = exc.fa or "⛔️ شما به این بخش دسترسی ندارید."
        logger.warning("permission denied: %s", exc)
    else:
        text = exc.fa or "⚠️ درخواست معتبر نیست."
    update = event.update
    try:
        if update.callback_query is not None:
            await update.callback_query.answer(_TAGS.sub("", text)[:190], show_alert=True)
        elif update.message is not None:
            await update.message.answer(text)
    except TelegramBadRequest:
        logger.debug("could not deliver domain error message", exc_info=True)
    return True

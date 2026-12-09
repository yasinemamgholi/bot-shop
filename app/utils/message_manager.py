"""Centralized message presentation.

Navigation screens are *edited in place*; if Telegram refuses (message gone, too old,
different content type) a replacement is sent. Only the specific, expected Telegram
errors are handled here; everything else propagates.
"""
import logging
from dataclasses import dataclass

from aiogram.exceptions import TelegramBadRequest, TelegramNotFound
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    InputRichMessage,
    InputRichMessageMedia,
    Message,
)

logger = logging.getLogger(__name__)

# Substrings of TelegramBadRequest.message for the cases we recover from.
_NOT_MODIFIED = "message is not modified"
_RECOVERABLE = (
    "message to edit not found",
    "message can't be edited",
    "message is not a media message",
    "there is no text in the message to edit",
    "there is no caption in the message to edit",
    "message identifier is not specified",
    "can't be edited",
    "wrong type of the web page content",
    "message to delete not found",
)


class _CannotEdit(Exception):
    """The message kind (text vs photo) cannot be edited into the requested screen."""


@dataclass(frozen=True, slots=True)
class Screen:
    """What to show: text (or caption when `photo` is set) plus a keyboard."""

    text: str
    keyboard: InlineKeyboardMarkup | None = None
    photo: str | None = None  # Telegram file_id
    # Several photos shown as a native swipeable slideshow (Telegram rich message, no Premium
    # needed). `text` is then the caption HTML; `photo` is the single-photo fallback used when
    # Telegram refuses the rich message.
    slideshow: tuple[str, ...] = ()
    # Keyboard used when the slideshow is refused and a single photo is sent instead
    # (e.g. with the arrow gallery so the other photos stay reachable).
    fallback_keyboard: InlineKeyboardMarkup | None = None


def _has_photo(message: Message) -> bool:
    return bool(message.photo)


def _is_rich(message: Message) -> bool:
    return getattr(message, "rich_message", None) is not None


def rich_html(screen: Screen) -> InputRichMessage:
    """Screen text (already Telegram-HTML) -> slideshow of its photos + the text below.
    Lines become paragraphs; the text keeps its <b>/<i>/<code> tags."""
    paragraphs = "".join(f"<p>{line}</p>" if line.strip() else "" for line in screen.text.split("\n"))
    slides = "".join(f'<img src="tg://photo?id=s{i}">' for i in range(len(screen.slideshow)))
    return InputRichMessage(
        html=f"<tg-slideshow>{slides}</tg-slideshow>{paragraphs}",
        media=[
            InputRichMessageMedia(id=f"s{i}", media=InputMediaPhoto(media=fid))
            for i, fid in enumerate(screen.slideshow)
        ],
        is_rtl=True,
    )


async def show(target: CallbackQuery | Message, screen: Screen) -> Message | None:
    """Render `screen` by editing the callback's message, else sending a new one.

    Returns the resulting message (or None when nothing changed). Always answers the
    callback query exactly once so the client's loading spinner stops.
    """
    if isinstance(target, Message):
        return await _send(target, screen)

    message = target.message
    try:
        if not isinstance(message, Message):  # inaccessible/too old
            return await _send_via_chat(target, screen)
        try:
            return await _edit(message, screen)
        except _CannotEdit:
            return await _replace(message, screen)
        except TelegramBadRequest as exc:
            text = (exc.message or "").lower()
            if _NOT_MODIFIED in text:
                return None
            if any(s in text for s in _RECOVERABLE):
                logger.debug("edit impossible (%s); sending replacement", text)
                return await _replace(message, screen)
            raise
    finally:
        await _answer_safely(target)


async def _answer_safely(query: CallbackQuery) -> None:
    """Stop the client spinner. An expired query id (bot was down / slow handler) is normal
    and must not mask the real result or error of the handler."""
    try:
        await query.answer()
    except TelegramBadRequest as exc:
        text = (exc.message or "").lower()
        if "query is too old" in text or "query id is invalid" in text:
            logger.debug("callback query expired before answer")
            return
        raise


async def _edit(message: Message, screen: Screen) -> Message | bool:
    if screen.slideshow:
        if not _is_rich(message):
            raise _CannotEdit  # a plain text/photo message cannot become a rich message
        try:
            return await message.edit_text(rich_message=rich_html(screen), reply_markup=screen.keyboard)
        except TelegramBadRequest as exc:
            if _NOT_MODIFIED in (exc.message or "").lower():
                raise
            raise _CannotEdit from exc  # refused: replace with the single-photo fallback
    if _is_rich(message):
        raise _CannotEdit
    # Editing cannot switch a message between text and photo, so those cases are replaced.
    if bool(screen.photo) != _has_photo(message):
        raise _CannotEdit
    if screen.photo:
        media = InputMediaPhoto(media=screen.photo, caption=screen.text, parse_mode="HTML")
        return await message.edit_media(media=media, reply_markup=screen.keyboard)
    return await message.edit_text(
        screen.text, reply_markup=screen.keyboard, disable_web_page_preview=True
    )


async def _replace(message: Message, screen: Screen) -> Message:
    """Send the new screen first, then best-effort delete the old one (never lose content)."""
    sent = await _send(message, screen)
    try:
        await message.delete()
    except TelegramBadRequest:
        pass  # already gone or older than 48h: harmless
    return sent


CAPTION_LIMIT = 1024
# Anything Telegram answers with a 400/404 for the rich message (old API, unsupported media, bad
# markup, oversize text...) degrades to a normal photo. Rate limits, network errors and
# "bot blocked" are NOT swallowed: they are not a rich-message problem.
_RICH_REFUSED = (TelegramBadRequest, TelegramNotFound, AttributeError, TypeError)


async def _send_photo(message: Message, screen: Screen) -> Message:
    """Single photo with caption; a caption over Telegram's limit goes as a separate message."""
    photo = screen.photo or (screen.slideshow[0] if screen.slideshow else None)
    assert photo is not None
    kb = screen.fallback_keyboard or screen.keyboard
    if len(screen.text) <= CAPTION_LIMIT:
        return await message.answer_photo(photo, caption=screen.text, reply_markup=kb)
    await message.answer_photo(photo)
    return await message.answer(screen.text, reply_markup=kb, disable_web_page_preview=True)


async def _send(message: Message, screen: Screen) -> Message:
    if screen.slideshow:
        try:
            return await message.answer_rich(rich_html(screen), reply_markup=screen.keyboard)
        except _RICH_REFUSED as exc:  # old client/API or refused media: degrade, never fail
            logger.warning("rich slideshow refused (%r); falling back to a single photo", exc)
    if screen.photo or screen.slideshow:
        return await _send_photo(message, screen)
    return await message.answer(
        screen.text, reply_markup=screen.keyboard, disable_web_page_preview=True
    )


async def _send_via_chat(query: CallbackQuery, screen: Screen) -> Message:
    bot = query.bot
    assert bot is not None
    chat_id = query.from_user.id
    if screen.slideshow:
        try:
            return await bot.send_rich_message(chat_id, rich_html(screen), reply_markup=screen.keyboard)
        except _RICH_REFUSED as exc:
            logger.warning("rich slideshow refused (%r); falling back to a single photo", exc)
    photo = screen.photo or (screen.slideshow[0] if screen.slideshow else None)
    if photo:
        kb = (screen.fallback_keyboard if screen.slideshow else None) or screen.keyboard
        if len(screen.text) <= CAPTION_LIMIT:
            return await bot.send_photo(chat_id, photo, caption=screen.text, reply_markup=kb)
        await bot.send_photo(chat_id, photo)
        return await bot.send_message(chat_id, screen.text, reply_markup=kb, disable_web_page_preview=True)
    return await bot.send_message(
        chat_id, screen.text, reply_markup=screen.keyboard, disable_web_page_preview=True
    )

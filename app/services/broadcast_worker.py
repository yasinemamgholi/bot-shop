"""Broadcast delivery worker.

Single sender per process, ~20 messages/second, at-most-once (claim committed before every send).
`TelegramRetryAfter` pauses and retries the same recipient (max 3 attempts); Forbidden / chat-not-found flags the
user as blocked and is never retried; other API errors mark the recipient failed. Cancelling a broadcast stops it
after the batch already claimed. The creator is told when it finishes.
"""
import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import Broadcast
from app.services.broadcast import BroadcastService, Progress
from app.utils.formatters import esc, fa_num

logger = logging.getLogger(__name__)
BATCH = 10
RATE_PER_SEC = 20
MAX_ATTEMPTS = 3
OPT_OUT_DATA = "bc:off"


class _NoRbac:
    _owner_id = 0

    async def permissions_of(self, _id):
        return frozenset()


def message_parts(b: Broadcast) -> tuple[str, InlineKeyboardMarkup]:
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔕 توقف پیام‌های تبلیغاتی", callback_data=OPT_OUT_DATA)]])
    return esc(b.text), kb


async def send_one(bot: Bot, chat_id: int, b: Broadcast) -> None:
    text_html, kb = message_parts(b)
    if b.photo_file_id:
        await bot.send_photo(chat_id, b.photo_file_id, caption=text_html, reply_markup=kb)
    else:
        await bot.send_message(chat_id, text_html, reply_markup=kb, disable_web_page_preview=True)


def _is_gone(exc: TelegramBadRequest) -> bool:
    m = (exc.message or "").lower()
    return "chat not found" in m or "user is deactivated" in m or "bot was blocked" in m


async def pump_once(factory: async_sessionmaker[AsyncSession], bot: Bot, *, rate: float = RATE_PER_SEC,
                    sleep=asyncio.sleep) -> Progress | None:
    """Send one batch of the running broadcast. Returns the final progress when it just finished."""
    return (await pump_cycle(factory, bot, rate=rate, sleep=sleep))[0]


async def pump_cycle(factory: async_sessionmaker[AsyncSession], bot: Bot, *, rate: float = RATE_PER_SEC,
                     sleep=asyncio.sleep) -> tuple[Progress | None, bool]:
    """Like pump_once, but also says whether any message was actually attempted (so the caller can idle)."""
    async with factory() as s:
        got = await s.scalar(text("SELECT pg_try_advisory_xact_lock(70075)"))  # one pump at a time per cluster
        if not got:
            return None, False
        svc = BroadcastService(s, _NoRbac())
        await svc.recover_stale()
        b = await svc.running()
        if b is None:
            await s.commit()
            return None, False
        batch = await svc.claim_batch(b.id, BATCH)
        if not batch:
            final = await svc.finish_if_done(b.id)
            await s.commit()
            return final, False
        work = [(r.id, r.telegram_id, r.attempts) for r in batch]
        await s.commit()  # claims are durable BEFORE any message leaves (at-most-once)

    for rid, chat, attempts in work:
        status, error, blocked = "sent", None, False
        try:
            await send_one(bot, chat, b)
        except TelegramRetryAfter as exc:
            await sleep(min(float(exc.retry_after), 30))
            status = "pending" if attempts < MAX_ATTEMPTS else "failed"
            error = "rate limited"
        except TelegramForbiddenError:
            status, blocked, error = "blocked", True, "forbidden"
        except TelegramBadRequest as exc:
            gone = _is_gone(exc)
            status, blocked, error = ("blocked" if gone else "failed"), gone, (exc.message or "bad request")
        except TelegramAPIError as exc:
            status, error = "failed", f"{type(exc).__name__}"
        except Exception as exc:  # noqa: BLE001 - one bad recipient must never stop the broadcast
            logger.warning("broadcast send crashed for %s", chat, exc_info=True)
            status, error = "failed", type(exc).__name__
        async with factory() as s:
            svc = BroadcastService(s, _NoRbac())
            await svc.mark(rid, status, error)
            if blocked:
                await svc.mark_blocked_user(chat)
            await s.commit()
        await sleep(1 / rate)

    async with factory() as s:
        final = await BroadcastService(s, _NoRbac()).finish_if_done(b.id)
        await s.commit()
    return final, True


def summary_text(p: Progress) -> str:
    return (f"📣 پیام همگانی #{fa_num(p.broadcast.id)} پایان یافت.\n"
            f"✅ ارسال‌شده: {fa_num(p.sent)}\n🚫 بلاک‌کرده: {fa_num(p.blocked)}\n⚠️ ناموفق: {fa_num(p.failed)}")


async def run_forever(factory: async_sessionmaker[AsyncSession], bot: Bot, idle: float = 3.0) -> None:
    from app.utils.notify import safe_send
    while True:
        try:
            final, worked = await pump_cycle(factory, bot)
            if final is not None:
                await safe_send(bot, final.broadcast.created_by, summary_text(final))
            if not worked:  # nothing was sent: no broadcast, another process holds the lock, or stale claims wait
                await asyncio.sleep(idle)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            logger.exception("broadcast worker error")
            await asyncio.sleep(idle)

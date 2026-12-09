"""Customer control over promotional broadcasts: the button under every broadcast and /subscribe.
Order and payment notifications are transactional and are never affected by this."""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.services.broadcast_worker import OPT_OUT_DATA

router = Router(name="broadcast_optout")


@router.callback_query(F.data == OPT_OUT_DATA)
async def opt_out(query: CallbackQuery, user: User, session: AsyncSession) -> None:
    await session.execute(update(User).where(User.id == user.id).values(broadcast_opt_out=True))
    await query.answer("🔕 دیگر پیام تبلیغاتی نمی‌گیری. برای فعال‌سازی دوباره /subscribe را بفرست.", show_alert=True)


@router.message(Command("subscribe"))
async def subscribe(message: Message, user: User, session: AsyncSession) -> None:
    await session.execute(update(User).where(User.id == user.id).values(broadcast_opt_out=False))
    await message.answer("🔔 پیام‌های تبلیغاتی دوباره برایت فعال شد.")


@router.message(Command("unsubscribe"))
async def unsubscribe(message: Message, user: User, session: AsyncSession) -> None:
    await session.execute(update(User).where(User.id == user.id).values(broadcast_opt_out=True))
    await message.answer("🔕 دیگر پیام تبلیغاتی نمی‌گیری. برای فعال‌سازی دوباره /subscribe را بفرست.")

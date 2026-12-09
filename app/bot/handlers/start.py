from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from app.bot.keyboards.reply.main_menu import main_menu
from app.db.models import User
from app.services.store_settings import StoreConfig
from app.utils.formatters import esc

router = Router(name="start")


@router.message(CommandStart())
async def cmd_start(message: Message, user: User, state: FSMContext, store: StoreConfig) -> None:
    # /start always resets any half-finished conversation.
    await state.clear()
    if store.welcome_text:  # admin-written: escaped; {name} is the only placeholder
        text = esc(store.welcome_text).replace("{name}", esc(user.first_name))
    else:
        text = (
            f"سلام {esc(user.first_name)} 👋\nبه {esc(store.store_name)} خوش آمدید.\n"
            "برای شروع از منوی زیر استفاده کنید."
        )
    if store.closed:
        text += f"\n\n{esc(store.closed_message)}"
    await message.answer(text, reply_markup=main_menu())

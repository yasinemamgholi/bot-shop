from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from app.bot.keyboards.reply.main_menu import HELP, ORDERS, PROFILE, SUPPORT
from app.services.store_settings import StoreConfig
from app.utils.formatters import esc

router = Router(name="menu_placeholders")
router.message.filter(F.chat.type == "private")

# Sections that arrive in later phases. Honest notice instead of silently ignoring the tap.
_COMING = {
    PROFILE: "👤 <b>حساب کاربری</b>\nاین بخش به‌زودی فعال می‌شود.",
}

LINE = "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄"


@router.message(F.text.in_(_COMING.keys()))
async def coming_soon(message: Message, state: FSMContext) -> None:
    await state.set_state(None)  # leave search mode if the user switched section
    await message.answer(_COMING[message.text])


@router.message(F.text == SUPPORT)
async def support(message: Message, state: FSMContext, store: StoreConfig) -> None:
    await state.set_state(None)
    body = esc(store.support_text) if store.support_text else "این بخش به‌زودی فعال می‌شود."
    await message.answer(f"💬 <b>پشتیبانی</b>\n{body}")


@router.message(F.text == HELP)
async def help_text(message: Message, state: FSMContext, store: StoreConfig) -> None:
    await state.set_state(None)
    if store.help_text:
        await message.answer(f"ℹ️ <b>راهنما</b>\n{LINE}\n{esc(store.help_text)}")
        return
    await message.answer(
        "ℹ️ <b>راهنما</b>\n"
        f"{LINE}\n"
        "🛍️ <b>فروشگاه</b> را باز کن و دسته‌بندی را انتخاب کن.\n"
        "🔎 با جست‌وجو نام یا کد کالا را مستقیم پیدا کن.\n"
        "⭐ ویژه‌ها و 🔥 پرفروش‌ها از صفحه فروشگاه در دسترس‌اند.\n\n"
        "هر زمان گیر کردی، /start را بفرست."
    )

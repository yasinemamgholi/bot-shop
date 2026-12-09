from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

SHOP = "🛍️ فروشگاه"
CART = "🛒 سبد خرید"
ORDERS = "📦 سفارش‌های من"
PROFILE = "👤 حساب کاربری"
SUPPORT = "💬 پشتیبانی"
HELP = "ℹ️ راهنما"

MENU_BUTTONS = frozenset({SHOP, CART, ORDERS, PROFILE, SUPPORT, HELP})


def main_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=SHOP), KeyboardButton(text=CART)],
            [KeyboardButton(text=ORDERS), KeyboardButton(text=PROFILE)],
            [KeyboardButton(text=SUPPORT), KeyboardButton(text=HELP)],
        ],
        resize_keyboard=True,
    )

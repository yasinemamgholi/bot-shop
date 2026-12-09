"""Input parsing and validation shared by handlers (early, friendly errors) and services
(defense in depth). Raises `InvalidInput` with a Persian message."""
import re

from app.core.exceptions import InvalidInput
from app.utils.formatters import fa_num, format_price, normalize_text

NAME_MIN, NAME_MAX = 2, 200
DESC_MAX = 2000
CATEGORY_NAME_MAX = 100
TITLE_MAX = 100
MAX_PRICE = 10_000_000_000  # 10 billion toman
MAX_STOCK = 1_000_000
MAX_THRESHOLD = 1_000
MAX_VARIANTS = 20
MAX_IMAGES = 7  # per product (the owner asked for at most 7 photos)

_SEPARATORS = re.compile(r"[,٬،\s_‌]")  # , ٬ ، whitespace _ ZWNJ
_UNITS = ("تومان", "ریال")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f​‎‏‪-‮⁦-⁩]")
SKU_RE = re.compile(r"^[A-Z0-9][A-Z0-9._-]{1,63}$")


def parse_int(text: str) -> int | None:
    """'۱٬۲۵۰٬۰۰۰' / '1,250,000 تومان' / ' 12 ' -> int. Decimals and junk -> None."""
    t = normalize_text(text)
    for unit in _UNITS:
        t = t.replace(unit, "")
    t = _SEPARATORS.sub("", t)
    if not re.fullmatch(r"\d{1,15}", t):
        return None
    return int(t)


def parse_amount(text: str) -> int:
    value = parse_int(text)
    if value is None:
        raise InvalidInput(fa="⚠️ فقط عدد وارد کن؛ مثلاً <b>۱٬۲۵۰٬۰۰۰</b>")
    return value


def single_line(text: str) -> str:
    return " ".join(_CONTROL.sub(" ", text).split())


def validate_name(text: str) -> str:
    value = single_line(text)
    if not NAME_MIN <= len(value) <= NAME_MAX:
        raise InvalidInput(fa=f"⚠️ نام باید بین {fa_num(NAME_MIN)} تا {fa_num(NAME_MAX)} حرف باشد.")
    return value


def validate_description(text: str | None) -> str | None:
    if text is None:
        return None
    value = _CONTROL.sub(" ", text.replace("\r\n", "\n").replace("\r", "\n")).strip()
    value = re.sub(r"\n{3,}", "\n\n", value)
    if not value:
        return None
    if len(value) > DESC_MAX:
        raise InvalidInput(fa=f"⚠️ توضیحات حداکثر {fa_num(DESC_MAX)} حرف می‌تواند باشد (الان {fa_num(len(value))}).")
    return value


def validate_price(value: int) -> int:
    if not 1 <= value <= MAX_PRICE:
        raise InvalidInput(fa=f"⚠️ قیمت باید بین ۱ تومان و {format_price(MAX_PRICE)} باشد.")
    return value


def validate_stock(value: int) -> int:
    if not 0 <= value <= MAX_STOCK:
        raise InvalidInput(fa=f"⚠️ تعداد باید بین ۰ و {fa_num(f'{MAX_STOCK:,}')} باشد.")
    return value


def validate_quantity(value: int) -> int:
    """A positive amount to add/remove."""
    if not 1 <= value <= MAX_STOCK:
        raise InvalidInput(fa=f"⚠️ مقدار باید بین ۱ و {fa_num(f'{MAX_STOCK:,}')} باشد.")
    return value


def validate_threshold(value: int) -> int:
    if not 0 <= value <= MAX_THRESHOLD:
        raise InvalidInput(fa=f"⚠️ آستانه باید بین ۰ و {fa_num(MAX_THRESHOLD)} باشد.")
    return value


def validate_sku(text: str) -> str:
    value = single_line(text).upper()
    if not SKU_RE.fullmatch(value):
        raise InvalidInput(
            fa="⚠️ کد کالا (SKU) باید ۲ تا ۶۴ نویسه انگلیسی/عدد باشد و فقط <code>. _ -</code> مجاز است.\nمثال: <code>SH-42-BLK</code>"
        )
    return value


def validate_variant_title(text: str) -> str:
    value = single_line(text)
    if not 1 <= len(value) <= TITLE_MAX:
        raise InvalidInput(fa=f"⚠️ عنوان مدل باید بین ۱ تا {fa_num(TITLE_MAX)} حرف باشد.")
    return value


def validate_category_name(text: str) -> str:
    value = single_line(text)
    if not 1 <= len(value) <= CATEGORY_NAME_MAX:
        raise InvalidInput(fa=f"⚠️ نام دسته باید بین ۱ تا {fa_num(CATEGORY_NAME_MAX)} حرف باشد.")
    return value


def validate_icon(text: str) -> str:
    value = text.strip()
    if not value or len(value) > 8 or any(c.isalnum() or c.isspace() for c in value):
        raise InvalidInput(fa="⚠️ فقط یک ایموجی بفرست؛ مثلاً 👕")
    return value

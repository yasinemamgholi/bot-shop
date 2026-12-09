"""Persian-friendly text helpers shared by services and views. No business rules here."""
import html
import re

_TO_FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

# One mapping used both in Python (query side) and in SQL translate() (column side), so a
# search matches regardless of Arabic/Persian letter variants or digit script.
NORMALIZE_FROM = "يىك" + "۰۱۲۳۴۵۶۷۸۹" + "٠١٢٣٤٥٦٧٨٩"
NORMALIZE_TO = "ییک" + "0123456789" + "0123456789"
assert len(NORMALIZE_FROM) == len(NORMALIZE_TO)
_NORMALIZE = str.maketrans(NORMALIZE_FROM, NORMALIZE_TO)
ZWNJ = "‌"

SEPARATOR = "┄" * 16


def fa_num(value: int | str) -> str:
    """Latin digits -> Persian digits."""
    return str(value).translate(_TO_FA)


def format_price(toman: int) -> str:
    return f"{fa_num(f'{toman:,}'.replace(',', '٬'))} تومان"


def format_price_range(low: int, high: int) -> str:
    return format_price(low) if low == high else f"از {format_price(low)}"


def normalize_text(text: str) -> str:
    """Canonical form for searching: unified letters/digits, no ZWNJ, lowercase, single spaces."""
    text = text.translate(_NORMALIZE).replace(ZWNJ, "").lower()
    return re.sub(r"\s+", " ", text).strip()


def esc(text: str) -> str:
    return html.escape(text, quote=False)


def truncate(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: max(limit - 1, 0)].rstrip() + "…"

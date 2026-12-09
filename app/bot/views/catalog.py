"""Catalog screens: text + keyboard for every step of browsing. Pure rendering, no queries.

Design language
  * one bold title line, then a thin separator, then content; no walls of text
  * prices always Persian digits with ٬ grouping and "تومان"
  * stock shown as a state badge (🟢 / 🟡 / 🔴), never a bare number unless it is scarce
  * every screen ends with the same navigation row: ‹ back  ·  🏠 shop home
"""
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot.callbacks import CartCb, CatCb, ListCb, Nav, ProdCb, SearchCb
from app.services.catalog import (
    CategoryView,
    Page,
    ProductCard,
    ProductDetail,
    Scope,
    VariantView,
)
from app.utils.formatters import SEPARATOR, esc, fa_num, format_price, format_price_range, truncate
from app.utils.message_manager import Screen

NOOP = Nav(to="noop").pack()
# Telegram limits (characters after entity parsing): photo caption 1024, text message 4096.
CAPTION_LIMIT = 1024
TEXT_LIMIT = 4096


def _btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _home_row() -> list[InlineKeyboardButton]:
    return [_btn("🏠 صفحه اصلی فروشگاه", Nav(to="home").pack())]


def _badge(card: ProductCard) -> str:
    return ("⭐" if card.is_featured else "") + ("🔥" if card.is_bestseller else "")


def stock_line(available: int, threshold: int = 3) -> str:
    if available <= 0:
        return "🔴 ناموجود"
    if available <= threshold:
        return f"🟡 فقط {fa_num(available)} عدد باقی مانده"
    return "🟢 موجود"


def _pager(page: int, pages: int, make) -> list[InlineKeyboardButton]:
    """‹ previous · 2/5 · next ›  (inert middle button shows position)."""
    if pages <= 1:
        return []
    row = [
        _btn("‹ قبلی", make(page - 1)) if page > 1 else _btn("·", NOOP),
        _btn(f"{fa_num(page)} / {fa_num(pages)}", NOOP),
        _btn("بعدی ›", make(page + 1)) if page < pages else _btn("·", NOOP),
    ]
    return row


# ---------------------------------------------------------------- shop home / categories


def shop_home(roots: list[CategoryView], has_featured: bool, has_bestsellers: bool) -> Screen:
    text = (
        "🛍️ <b>فروشگاه</b>\n"
        f"{SEPARATOR}\n"
        "دسته‌بندی مورد نظرت را انتخاب کن،\n"
        "یا با 🔎 جست‌وجو مستقیم سراغ محصول برو."
    )
    if not roots:
        text = "🛍️ <b>فروشگاه</b>\n" f"{SEPARATOR}\n" "هنوز محصولی اضافه نشده است.\nبه‌زودی برمی‌گردیم 🌱"
    kb = InlineKeyboardBuilder()
    for c in roots:
        kb.row(_btn(f"{c.icon}  {c.name}", CatCb(id=c.id).pack()))
    shortcuts = []
    if has_featured:
        shortcuts.append(_btn("⭐ ویژه‌ها", ListCb(s=Scope.FEATURED, page=1).pack()))
    if has_bestsellers:
        shortcuts.append(_btn("🔥 پرفروش‌ها", ListCb(s=Scope.BESTSELLER, page=1).pack()))
    if shortcuts:
        kb.row(*shortcuts)
    kb.row(_btn("🔎 جست‌وجوی محصول", Nav(to="search").pack()))
    return Screen(text, kb.as_markup())


def subcategories(path: list[CategoryView], children: list[CategoryView]) -> Screen:
    current = path[-1]
    text = f"{current.icon} <b>{esc(truncate(current.name, 80))}</b>\n{SEPARATOR}\n{_breadcrumb(path)}\nزیردسته را انتخاب کن 👇"
    kb = InlineKeyboardBuilder()
    for c in children:
        kb.row(_btn(f"{c.icon}  {c.name}", CatCb(id=c.id).pack()))
    kb.row(_btn("📦 همه محصولات این بخش", ListCb(s=Scope.CATEGORY, sid=current.id).pack()))
    kb.row(_back_button(path))
    kb.row(*_home_row())
    return Screen(text, kb.as_markup())


def _breadcrumb(path: list[CategoryView]) -> str:
    return "📍 " + " ‹ ".join(esc(truncate(c.name, 40)) for c in path)


def _back_button(path: list[CategoryView]) -> InlineKeyboardButton:
    parent = path[-2] if len(path) > 1 else None
    return _btn("‹ بازگشت", CatCb(id=parent.id).pack() if parent else Nav(to="home").pack())


# ---------------------------------------------------------------- product list


def product_list(
    page: Page,
    scope: Scope,
    scope_id: int,
    title: str,
    path: list[CategoryView] | None = None,
    query_label: str | None = None,
) -> Screen:
    head = f"{title}\n{SEPARATOR}\n"
    if path:
        head += _breadcrumb(path) + "\n"
    if query_label:
        head += f"🔎 «{esc(truncate(query_label, 40))}»\n"
    if page.total == 0:
        body = "😕 محصولی پیدا نشد."
        if scope is Scope.SEARCH:
            body += "\nعبارت دیگری را امتحان کن یا بخشی از نام را بنویس."
        kb = InlineKeyboardBuilder()
        kb.row(*_home_row())
        return Screen(head + body, kb.as_markup())

    lines = [f"{fa_num(page.total)} محصول · صفحه {fa_num(page.page)} از {fa_num(page.pages)}", ""]
    for card in page.items:
        lines.append(f"▫️ <b>{esc(truncate(card.name, 80))}</b> {_badge(card)}".rstrip())
        lines.append(f"    💰 {format_price_range(card.min_price, card.max_price)}   {stock_line(card.available)}")
        lines.append("")
    text = head + "\n".join(lines).rstrip()

    kb = InlineKeyboardBuilder()
    for card in page.items:
        kb.row(
            _btn(
                f"{'🔴' if card.available <= 0 else '🛒'}  {truncate(card.name, 34)}",
                ProdCb(id=card.id, s=scope, sid=scope_id, page=page.page).pack(),
            )
        )
    if scope is Scope.SEARCH:
        pager = _pager(page.page, page.pages, lambda p: SearchCb(page=p).pack())
    else:
        pager = _pager(page.page, page.pages, lambda p: ListCb(s=scope, sid=scope_id, page=p).pack())
    if pager:
        kb.row(*pager)
    kb.row(_list_back(scope, path), _btn("🔎 جست‌وجو", Nav(to="search").pack()))
    kb.row(*_home_row())
    return Screen(text, kb.as_markup())


def _list_back(scope: Scope, path: list[CategoryView] | None) -> InlineKeyboardButton:
    if scope is Scope.CATEGORY and path:
        return _back_button(path) if len(path) > 1 else _btn("‹ بازگشت", Nav(to="home").pack())
    return _btn("‹ بازگشت", Nav(to="home").pack())


# ---------------------------------------------------------------- product detail


def product_detail(
    detail: ProductDetail,
    scope: Scope,
    scope_id: int,
    list_page: int,
    selected_variant: int = 0,
    image_index: int = 0,
    in_cart: int = 0,
    slideshow: bool = True,
) -> Screen:
    """`slideshow=True`: products with several photos use Telegram's native swipeable slideshow
    (rich message, available to every user). The arrow-button gallery stays as the fallback."""
    slideshow = slideshow and len(detail.images) > 1
    multi = len(detail.variants) > 1
    selected = next((v for v in detail.variants if v.id == selected_variant), None)
    if not multi:
        selected = detail.variants[0]

    has_photo = bool(detail.images)
    limit = CAPTION_LIMIT if has_photo else TEXT_LIMIT

    badges = ("  ⭐ ویژه" if detail.is_featured else "") + ("  🔥 پرفروش" if detail.is_bestseller else "")
    head = [f"✨ <b>{esc(truncate(detail.name, 120))}</b>{badges}", SEPARATOR, _breadcrumb(detail.category_path), ""]

    if multi:
        prices = [v.price for v in detail.variants]
        if selected:
            tail = [
                f"🏷 <b>مدل انتخابی:</b> {esc(truncate(selected.title or '—', 60))}",
                f"💰 <b>قیمت:</b> {format_price(selected.price)}",
                stock_line(selected.available, selected.low_stock_threshold),
            ]
        else:
            tail = [
                f"💰 <b>قیمت:</b> {format_price_range(min(prices), max(prices))}",
                "👇 یکی از مدل‌های زیر را انتخاب کن",
            ]
    else:
        tail = [
            f"💰 <b>قیمت:</b> {format_price(selected.price)}",
            stock_line(selected.available, selected.low_stock_threshold),
        ]

    # The description is the only flexible part: it gets whatever room the fixed lines leave
    # (measured on the *escaped* text, since entities like &amp; count toward the limit).
    fixed = len("\n".join(head + tail)) + 2
    room = max(limit - fixed, 0)
    body: list[str] = []
    if detail.description and room >= 20:
        desc = truncate(detail.description, min(600, room))
        while len(esc(desc)) > room and len(desc) > 1:
            desc = truncate(desc, len(desc) - 10)
        body = [esc(desc), ""]
    text = "\n".join(head + body + tail)

    n = len(detail.images)
    can_buy = bool(selected and selected.available > 0)

    def build(arrows: bool):
        kb = InlineKeyboardBuilder()
        if multi:
            for v in detail.variants:
                mark = "✅ " if selected and v.id == selected.id else ("⛔ " if v.available <= 0 else "")
                kb.row(
                    _btn(
                        f"{mark}{v.title or '—'} · {format_price(v.price)}",
                        ProdCb(id=detail.id, s=scope, sid=scope_id, page=list_page, v=v.id, img=image_index).pack(),
                    )
                )
        if arrows and n > 1:  # arrow gallery: the plain mode AND the fallback of the slideshow
            kb.row(
                _btn("‹", ProdCb(id=detail.id, s=scope, sid=scope_id, page=list_page, v=selected_variant, img=(image_index - 1) % n).pack()),
                _btn(f"🖼 {fa_num(image_index + 1)} / {fa_num(n)}", NOOP),
                _btn("›", ProdCb(id=detail.id, s=scope, sid=scope_id, page=list_page, v=selected_variant, img=(image_index + 1) % n).pack()),
            )
        if multi and selected is None:
            kb.row(_btn("👆 ابتدا مدل را انتخاب کن", NOOP))
        elif in_cart:
            kb.row(_btn(f"✅ در سبد شما ({fa_num(in_cart)} عدد) · مشاهده سبد", CartCb(a="v").pack()))
        elif can_buy:
            kb.row(_btn("🛒 افزودن به سبد خرید", ProdCb(
                id=detail.id, s=scope, sid=scope_id, page=list_page, v=selected.id, img=image_index, buy=1).pack()))
        else:
            kb.row(_btn("🔴 ناموجود", NOOP))
        kb.row(_btn("‹ بازگشت به لیست", _list_target(scope, scope_id, list_page)))
        kb.row(*_home_row())
        return kb.as_markup()

    photo = detail.images[image_index % len(detail.images)] if detail.images else None
    return Screen(
        text, build(arrows=not slideshow), photo=photo,
        slideshow=tuple(detail.images[:10]) if slideshow else (),
        fallback_keyboard=build(arrows=True) if slideshow else None,
    )


def _list_target(scope: Scope, scope_id: int, page: int) -> str:
    if scope is Scope.SEARCH:
        return SearchCb(page=page).pack()
    return ListCb(s=scope, sid=scope_id, page=page).pack()


# ---------------------------------------------------------------- search & misc


def search_prompt() -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(*_home_row())
    return Screen(
        "🔎 <b>جست‌وجوی محصول</b>\n"
        f"{SEPARATOR}\n"
        "نام یا بخشی از نام محصول (یا کد کالا) را بنویس و بفرست.\n\n"
        "💡 مثال: <i>کفش</i> · <i>مانتو مشکی</i>",
        kb.as_markup(),
    )


def search_too_short() -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(*_home_row())
    return Screen("✏️ عبارت جست‌وجو باید حداقل ۲ و حداکثر ۵۰ حرف باشد. دوباره بنویس:", kb.as_markup())


def unavailable() -> Screen:
    kb = InlineKeyboardBuilder()
    kb.row(*_home_row())
    return Screen("😕 این مورد دیگر در دسترس نیست.", kb.as_markup())

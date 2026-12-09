"""LIVE smoke test against the real Telegram Bot API and the dev database.

The dispatcher is the real one; incoming updates are SIMULATED as coming from the owner's account,
while every reply is really sent to the owner's chat (so the owner can look at the screens).
It creates test orders, then CLEANS UP everything it created (orders, test card, reservations,
the cart). Usage:  PYTHONPATH=. python -m scripts.live_smoke
Prerequisites: docker services up, `python -m scripts.seed_demo` + `scripts.seed_images` done,
and the owner has pressed /start in the bot once.
"""
import asyncio
import logging
from datetime import datetime
from unittest.mock import MagicMock

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, Chat, Message, PhotoSize, Update
from aiogram.types import User as TgUser
from sqlalchemy import delete, func, select, text, update

from app.bot.dispatcher import create_dispatcher
from app.core.settings import get_settings
from app.db.models import (
    Broadcast, Cart, CartItem, Coupon, CouponRedemption, Order, OrderItem, Payment, PaymentAccount, Product, ProductImage, ProductVariant, ShippingMethod, User,
    UserAddress,
)
from app.db.session import create_engine, create_session_factory

PROBLEMS: list[str] = []
LOG: list[str] = []


class Driver:
    def __init__(self, dp, bot, owner_id):
        self.dp, self.bot, self.id, self.n = dp, bot, owner_id, 10_000_000
        self.chat = Chat(id=owner_id, type="private")
        self.user = TgUser(id=owner_id, is_bot=False, first_name="Owner")
        self.last_sent: Message | None = None
        self.calls: list[str] = []
        orig = bot.session.make_request

        async def spy(b, method, timeout=None):
            name = type(method).__name__
            try:
                result = await orig(b, method, timeout)
                if isinstance(result, Message):
                    self.last_sent = result
                self.calls.append(name)
                return result
            except Exception as exc:  # noqa: BLE001
                self.calls.append(f"{name}!{type(exc).__name__}:{str(exc)[:80]}")
                raise

        bot.session.make_request = spy

    async def text(self, t):
        self.n += 1
        before = len(self.calls)
        await self.dp.feed_update(self.bot, Update(update_id=self.n, message=Message(
            message_id=self.n, date=datetime.now(), chat=self.chat, from_user=self.user, text=t)))
        return self.calls[before:]

    async def photo(self, file_id, unique_id):
        self.n += 1
        before = len(self.calls)
        await self.dp.feed_update(self.bot, Update(update_id=self.n, message=Message(
            message_id=self.n, date=datetime.now(), chat=self.chat, from_user=self.user,
            photo=[PhotoSize(file_id=file_id, file_unique_id=unique_id, width=10, height=10)])))
        return self.calls[before:]

    async def press(self, data):
        self.n += 1
        before = len(self.calls)
        mid = self.last_sent.message_id if self.last_sent else 1
        m = Message(message_id=mid, date=datetime.now(), chat=self.chat, from_user=self.bot_user, text="x")
        await self.dp.feed_update(self.bot, Update(update_id=self.n, callback_query=CallbackQuery(
            id=str(self.n), from_user=self.user, chat_instance="live", data=data, message=m)))
        # fake callback ids always make AnswerCallbackQuery fail ("query is too old"): expected, ignored
        return [c for c in self.calls[before:] if not c.startswith("AnswerCallbackQuery!")]

    @property
    def bot_user(self):
        return TgUser(id=self.bot.id, is_bot=True, first_name="bot")

    def buttons(self):
        kb = getattr(self.last_sent, "reply_markup", None)
        return [b for row in kb.inline_keyboard for b in row] if kb else []


def check(cond, what):
    LOG.append(("OK   " if cond else "FAIL ") + what)
    if not cond:
        PROBLEMS.append(what)


def button(d: Driver, needle):
    return next((b for b in d.buttons() if needle in b.text), None)


async def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    settings = get_settings()
    engine = create_engine(settings.database_url)
    factory = create_session_factory(engine)
    bot = Bot(settings.bot_token.get_secret_value(), default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = create_dispatcher(MagicMock(), factory, settings)
    dp.fsm.storage = MemoryStorage()
    bot.id  # noqa: B018 (token carries the id)
    d = Driver(dp, bot, settings.owner_id)
    created_card = None
    created_coupon = None
    before_broadcasts = 0
    before_orders: set[int] = set()
    stock_before: dict[int, tuple[int, int]] = {}
    had_addresses: set[int] = set()
    try:
        me = await bot.get_me()
        LOG.append(f"bot @{me.username}")
        async with factory() as s:
            owner = await s.scalar(select(User).where(User.telegram_id == settings.owner_id))
            check(owner is not None, "owner pressed /start before (user row exists)")
            if owner is None:
                return
            before_broadcasts = await s.scalar(select(func.count()).select_from(Broadcast)) or 0
            before_orders = set((await s.scalars(select(Order.id).where(Order.user_id == owner.id))).all())
            stock_before = {v.id: (v.stock, v.reserved) for v in (await s.scalars(select(ProductVariant))).all()}
            had_cards = (await s.scalar(select(PaymentAccount.id).limit(1))) is not None
            had_addresses = {a.id for a in (await s.scalars(select(UserAddress).where(UserAddress.user_id == owner.id))).all()}
            book = await s.scalar(select(Product).where(Product.name.like("کتاب%")))
            shoe = await s.scalar(select(Product).where(Product.name.like("کفش%")))
            images = (await s.scalars(select(ProductImage).where(ProductImage.product_id == book.id).order_by(ProductImage.sort_order))).all()
            await s.execute(delete(CartItem).where(CartItem.cart_id.in_(select(Cart.id).where(Cart.user_id == owner.id))))
            await s.commit()

        # 1) start + menu -------------------------------------------------------------------
        calls = await d.text("/start")
        check(not any("!" in c for c in calls), f"/start works ({calls})")
        calls = await d.text("🛍️ فروشگاه")
        check(not any("!" in c for c in calls), f"shop opens ({calls})")

        # 2) product page with slideshow -----------------------------------------------------
        calls = await d.press(f"pr:{book.id}:c:0:1:0:0:0")
        check(any(c.startswith("SendRichMessage") for c in calls), f"book (2 photos) sent as native slideshow ({calls})")
        check(not any("!" in c and "SendRichMessage" not in c for c in calls), "no other API error on product page")
        calls = await d.press(f"pr:{shoe.id}:c:0:1:0:0:0")
        check(any(c.startswith(("SendPhoto", "EditMessageMedia")) for c in calls), f"single-photo product shows one photo ({calls})")

        # 3) owner: payment cards (owner only) ------------------------------------------------
        calls = await d.text("/admin")
        check(button(d, "کارت‌های پرداخت") is not None, "owner sees the payment-cards button")
        await d.press("apy:o:0")
        await d.press("apy:new:0")
        await d.text("بانک تست")
        await d.text("صاحب تست")
        await d.text("6037 9999 8888 7777")
        async with factory() as s:
            created_card = await s.scalar(select(PaymentAccount.id).where(PaymentAccount.card_number == "6037999988887777"))
        check(created_card is not None, "owner added a card through the chat")

        # 3b) owner creates a coupon through the chat wizard
        await d.press("acp:o:0:1")
        await d.press("acp:new:0:1")
        await d.text("livetest10")
        await d.press("acp:k:0:1")
        for a in ["10", "0", "0", "0", "1", "1"]:
            await d.text(a)
        async with factory() as s:
            created_coupon = await s.scalar(select(Coupon.id).where(Coupon.code == "LIVETEST10"))
        check(created_coupon is not None, "owner created a coupon through the chat wizard")

        # 4) buy the shoe: cart -> checkout -> address -> confirm ----------------------------
        async with factory() as s:
            shoe_variant = await s.scalar(select(ProductVariant.id).where(ProductVariant.product_id == shoe.id, ProductVariant.is_active))
        await d.press(f"pr:{shoe.id}:c:0:1:{shoe_variant}:0:1")
        await d.text("🛒 سبد خرید")
        check(button(d, "ثبت سفارش") is not None, "cart shows checkout button")
        await d.press(button(d, "ثبت سفارش").callback_data)
        first_method = d.buttons()[0]
        await d.press(first_method.callback_data)
        if button(d, "آدرس جدید"):
            await d.press(button(d, "آدرس جدید").callback_data)
            for a in ["تست رضایی", "09120000000", "تهران", "تهران", "خیابان تست، پلاک ۱", "1111111111"]:
                await d.text(a)
        check(button(d, "تأیید") is not None, "summary screen reached")
        await d.press(button(d, "کد تخفیف").callback_data)
        await d.text("LIVETEST10")
        check("LIVETEST10" in (d.last_sent.text or ""), "coupon shown on the summary")
        pay = button(d, "تأیید").callback_data
        calls = await d.press(pay)
        check(not any("!" in c for c in calls), f"order created ({calls})")
        await d.press(pay)  # double tap
        async with factory() as s:
            new = [o for o in (await s.scalars(select(Order).where(Order.user_id == owner.id))).all() if o.id not in before_orders]
            check(len(new) == 1, f"double tap created exactly one order (got {len(new)})")
            order = new[0]
            check(order.discount > 0 and order.coupon_code == "LIVETEST10", f"order stores the discount ({order.discount})")
            v = await s.get(ProductVariant, shoe_variant)
            check(v.reserved == stock_before[shoe_variant][1] + 1, "stock reserved once")
        async with factory() as s:
            pay_row = await s.scalar(select(Payment).where(Payment.order_id == order.id))
            check(pay_row.instructions and pay_row.instructions[0]["card"] == "6037999988887777", "card snapshot stored on the payment")

        # 5) receipt -----------------------------------------------------------------------
        await d.press(f"od:rc:{order.number}")
        calls = await d.photo(images[0].file_id, "live-receipt-1")
        check(not any("!" in c for c in calls), f"receipt accepted ({calls})")
        async with factory() as s:
            o = await s.get(Order, order.id)
            p = await s.scalar(select(Payment).where(Payment.order_id == order.id))
            check(o.status == "awaiting_review" and p.status == "submitted", "after receipt: awaiting_review/submitted (not paid)")
        await d.press(f"od:xy:{order.number}")
        async with factory() as s:
            check((await s.get(Order, order.id)).status == "awaiting_review", "cannot cancel after a receipt")

        # 5b) staff side: reject (fresh 24h window) -> resend -> approve -> process -> ship ----
        n = order.number
        await d.text("/admin")
        check(button(d, "سفارش‌ها") is not None, "panel shows the orders button")
        await d.press(f"aor:v:{n}:0:1:0")
        check(button(d, "تأیید پرداخت") is not None, "order card offers approve for awaiting_review")
        await d.press(f"aor:rj:{n}:0:1:0")
        calls = await d.text("عکس رسید خوانا نیست")
        check(not any("!" in c for c in calls), f"reject with reason ({calls})")
        async with factory() as s:
            o = await s.get(Order, order.id)
            check(o.status == "pending_payment" and (o.expires_at - datetime.now(o.expires_at.tzinfo)).total_seconds() > 23 * 3600,
                  "rejected: back to pending_payment with a fresh ~24h window")
        await d.press(f"od:rc:{n}")
        await d.photo(images[0].file_id, "live-receipt-1")  # the same picture is allowed after a rejection
        await d.press(f"aor:apy:{n}:0:1:0")
        async with factory() as s:
            check((await s.get(Order, order.id)).status == "paid", "approved -> paid")
        await d.press(f"aor:sty:{n}:0:1:4")
        await d.press(f"aor:sh:{n}:0:1:5")
        calls = await d.text("LIVE-TRK-1")
        async with factory() as s:
            o = await s.get(Order, order.id)
            v = await s.get(ProductVariant, shoe_variant)
            check(o.status == "shipped" and o.tracking_code == "LIVE-TRK-1", "shipped with tracking code")
            check(v.stock == stock_before[shoe_variant][0] - 1 and v.reserved == stock_before[shoe_variant][1],
                  "stock finalized on shipping (stock-1, reserved back)")
        await d.press(f"aor:l:0:0:1:0")
        check("سفارش" in (d.last_sent.text or ""), "staff order list renders")

        # 5b2) analytics: dashboard, report, Excel file delivered to the owner's chat
        await d.text("/admin")
        check(button(d, "داشبورد") is not None, "panel shows the dashboard button")
        calls = await d.press("arp:d:0")
        check(not any("!" in c for c in calls) and "داشبورد" in (d.last_sent.text or ""), f"dashboard renders ({calls})")
        calls = await d.press("arp:r:1")
        check(not any("!" in c for c in calls) and "گزارش فروش" in (d.last_sent.text or ""), f"7-day report renders ({calls})")
        calls = await d.press("arp:x:1")
        check(any(c.startswith("SendDocument") for c in calls) and not any("!" in c for c in calls),
              f"Excel report delivered as a document on real Telegram ({calls})")
        from app.core.permissions import Permission as _P
        from app.services.rbac import RbacService as _R
        from app.services.reports import ReportService as _RS
        async with factory() as s:
            _, summ, prods, _ = await _RS(s, _R(s, owner_id=settings.owner_id, max_admins=5), settings.store_timezone).report(settings.owner_id, "today")
            check(summ.orders >= 1 and summ.revenue >= order.total, f"today's report includes the shipped live order ({summ.orders} orders)")

        # 5b3) data export / import: real documents delivered; a categories import previewed, confirmed, cleaned up
        import io as _io
        from openpyxl import Workbook as _WB
        from aiogram.types import Document as _Doc
        from app.bot.handlers.admin import data_io as _dio
        from app.db.models import Category as _Cat
        await d.text("/admin")
        check(button(d, "ورود و خروج داده") is not None, "panel shows the import/export button")
        calls = await d.press("aio:o:0")
        check(not any("!" in c for c in calls) and "ورود و خروج داده" in (d.last_sent.text or ""), f"data menu renders ({calls})")
        await asyncio.sleep(16)  # cooldown shared with the sales-report export done just above
        for k, name in ((1, "customers"), (0, "catalog"), (2, "coupons"), (3, "payments")):
            calls = await d.press(f"aio:x:{k}")
            check(any(c.startswith("SendDocument") for c in calls) and not any("!" in c for c in calls), f"{name} export delivered as a document ({calls})")
            await asyncio.sleep(16)  # the per-admin export cooldown
        calls = await d.press("aio:t:2")
        check(any(c.startswith("SendDocument") for c in calls), f"stock template delivered ({calls})")
        wb = _WB()
        wb.active.append(["name", "parent_path", "icon"])
        wb.active.append(["تست ورود زنده", None, "🧪"])
        wb.active.append(["زیردستهٔ تست", "تست ورود زنده", None])
        buf = _io.BytesIO()
        wb.save(buf)
        payload = buf.getvalue()

        async def _fake_fetch(bot_, file_id):
            return payload

        _orig_fetch, _dio._fetch = _dio._fetch, _fake_fetch
        try:
            await d.press("aio:i:0")
            d.n += 1
            before = len(d.calls)
            await dp.feed_update(bot, Update(update_id=d.n, message=Message(
                message_id=d.n, date=datetime.now(), chat=d.chat, from_user=d.user,
                document=_Doc(file_id="live-import", file_unique_id="live-import", file_name="cats.xlsx", file_size=len(payload)))))
            check("فایل معتبر" in (d.last_sent.text or ""), f"import preview renders ({d.calls[before:]})")
            confirm = button(d, "تأیید")
            check(confirm is not None, "preview offers the confirm button")
            if confirm:
                calls = await d.press(confirm.callback_data)
                check("انجام شد" in (d.last_sent.text or ""), f"import applied ({calls})")
                calls = await d.press(confirm.callback_data)
                check("منقضی" in (d.last_sent.text or ""), "second confirm tap is stale")
        finally:
            _dio._fetch = _orig_fetch
        async with factory() as s:
            created = (await s.scalars(select(_Cat).where(_Cat.name.in_(["تست ورود زنده", "زیردستهٔ تست"])))).all()
            check(len(created) == 2, f"imported categories exist ({len(created)})")
            await s.execute(delete(_Cat).where(_Cat.name == "زیردستهٔ تست"))
            await s.execute(delete(_Cat).where(_Cat.name == "تست ورود زنده"))
            await s.commit()

        # 5b4) audit log browser + store settings (closed mode really blocks checkout, then is switched back off)
        from app.services.store_settings import load_config as _load_cfg
        await d.text("/admin")
        check(button(d, "لاگ ممیزی") is not None and button(d, "تنظیمات فروشگاه") is not None, "panel shows audit and settings buttons")
        calls = await d.press("alg:l:0:0:1:0")
        check(not any("!" in c for c in calls) and "لاگ ممیزی" in (d.last_sent.text or ""), f"audit list renders ({calls})")
        rec = next((b for b in d.buttons() if b.callback_data.startswith("alg:v")), None)
        check(rec is not None, "audit list has records")
        if rec:
            calls = await d.press(rec.callback_data)
            check(not any("!" in c for c in calls) and "رکورد" in (d.last_sent.text or ""), f"audit record renders ({calls})")
        await d.press("ast:o:0:0")
        check("تنظیمات فروشگاه" in (d.last_sent.text or ""), "settings list renders")
        await d.press("ast:e:2:0")
        calls = await d.text("فروشگاه آزمایشی")
        async with factory() as s:
            check((await _load_cfg(s, settings)).store_name == "فروشگاه آزمایشی", "store name saved")
        calls = await d.text("/start")
        check("فروشگاه آزمایشی" in (d.last_sent.text or ""), "welcome uses the new store name")
        await d.press("ast:t:0:1")
        async with factory() as s:
            check((await _load_cfg(s, settings)).closed, "closed mode on")
        await d.press("ast:t:0:1")
        await d.press("ast:o:0:0")
        await d.press("ast:r:2:0")
        async with factory() as s:
            cfg = await _load_cfg(s, settings)
            check(not cfg.closed and cfg.store_name == "فروشگاه ما", "settings back to defaults")

        # 5c) broadcast: the owner composes one, sends the test message to himself, then cancels before it goes out
        await d.text("/admin")
        check(button(d, "پیام همگانی") is not None, "panel shows the broadcast button")
        await d.press("abc:o:0:1")
        await d.press("abc:new:0:1")
        await d.press("abc:au:0:1")
        await d.text("پیام آزمایشی ربات — لطفاً نادیده بگیرید")
        await d.press("abc:np:0:1")
        check("پیش‌نمایش" in (d.last_sent.text or ""), "broadcast preview renders")
        calls = await d.press("abc:ts:0:1")
        check(not any("!" in c for c in calls), f"test message sent to the owner ({calls})")
        async with factory() as s:
            check(await s.scalar(select(func.count()).select_from(Broadcast)) == before_broadcasts, "preview created no broadcast")

        # 6) second order -> cancel releases stock -------------------------------------------
        await d.press(f"pr:{shoe.id}:c:0:1:{shoe_variant}:0:1")
        await d.text("🛒 سبد خرید")
        await d.press(button(d, "ثبت سفارش").callback_data)
        await d.press(d.buttons()[0].callback_data)
        if button(d, "آدرس جدید"):
            # use the saved default address from the first order
            pick = next((b for b in d.buttons() if b.callback_data.startswith("co:ad:")), None)
            if pick:
                await d.press(pick.callback_data)
        await d.press(button(d, "تأیید").callback_data)
        async with factory() as s:
            second = [o for o in (await s.scalars(select(Order).where(Order.user_id == owner.id))).all() if o.id not in before_orders and o.id != order.id]
            check(len(second) == 1, "second order created")
        if second:
            await d.press(f"od:xy:{second[0].number}")
            async with factory() as s:
                check((await s.get(Order, second[0].id)).status == "cancelled", "customer cancelled the second order")
                v = await s.get(ProductVariant, shoe_variant)
                check(v.reserved == stock_before[shoe_variant][1], "cancel released exactly its own reservation")
        await d.text("📦 سفارش‌های من")
        check("سفارش" in (d.last_sent.text or ""), "my orders list renders")
    finally:
        # CLEANUP: remove everything this run created, restore stock
        async with factory() as s:
            owner = await s.scalar(select(User).where(User.telegram_id == settings.owner_id))
            if owner:
                ids = [o.id for o in (await s.scalars(select(Order).where(Order.user_id == owner.id))).all() if o.id not in before_orders]
                if ids:
                    await s.execute(delete(Order).where(Order.id.in_(ids)))
                await s.execute(delete(CartItem).where(CartItem.cart_id.in_(select(Cart.id).where(Cart.user_id == owner.id))))
                await s.execute(delete(UserAddress).where(UserAddress.user_id == owner.id, UserAddress.id.notin_(had_addresses or {0})))
            for vid, (st, rs) in stock_before.items():
                await s.execute(update(ProductVariant).where(ProductVariant.id == vid).values(stock=st, reserved=rs))
            if created_coupon:
                await s.execute(delete(CouponRedemption).where(CouponRedemption.coupon_id == created_coupon))
            if created_card:
                await s.execute(delete(PaymentAccount).where(PaymentAccount.id == created_card))
            if created_coupon:
                await s.execute(delete(Coupon).where(Coupon.id == created_coupon))
            await s.commit()
        await bot.session.close()
        await engine.dispose()
        print("\n".join(LOG))
        print("PROBLEMS:", PROBLEMS or "none")


if __name__ == "__main__":
    asyncio.run(main())

"""Dashboard, sales reports and the Excel export (DASHBOARD_VIEW / REPORT_VIEW / REPORT_EXPORT).

Definitions (shown to staff on the report screen and in the workbook):
* A SALE is an order whose payment was approved and that is still alive: status paid, processing, shipped or
  delivered. Time basis is `paid_at`, in the store timezone. Cancelled / expired orders are never sales, even if
  they were paid before (a refund is a manual step).
* Revenue = sum(order.total) = goods + shipping - discount. Goods revenue per product = unit_price * quantity
  (before the coupon, which is an order-level amount).
* "Created orders" are counted by `created_at` and status, regardless of payment.
The numbers are computed by SQL aggregates only; the Excel file is capped so memory stays bounded.
"""
import asyncio
import io
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, InvalidInput, PermissionDenied
from app.core.permissions import Permission as P
from app.db.models import AuditLog, Order, OrderItem, OrderStatus, User
from app.services import audit

SOLD = (OrderStatus.PAID.value, OrderStatus.PROCESSING.value, OrderStatus.SHIPPED.value, OrderStatus.DELIVERED.value)
PERIODS = ("today", "7d", "30d", "all")
PERIOD_FA = {"today": "امروز", "7d": "۷ روز اخیر", "30d": "۳۰ روز اخیر", "all": "از ابتدا"}
MAX_ORDER_ROWS = 20_000
MAX_ITEM_ROWS = 50_000
EXPORT_COOLDOWN = timedelta(seconds=15)


@dataclass(frozen=True)
class Period:
    key: str
    start: datetime | None  # UTC, inclusive; None = from the beginning
    end: datetime  # UTC, inclusive


def period_bounds(key: str, tz: ZoneInfo, now: datetime | None = None) -> Period:
    """Calendar days in the STORE timezone: 'today' starts at local midnight, '7d' is today + 6 earlier days."""
    if key not in PERIODS:
        raise InvalidInput(fa="⚠️ بازهٔ گزارش نامعتبر است.")
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(tz)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    start = {"today": midnight, "7d": midnight - timedelta(days=6), "30d": midnight - timedelta(days=29), "all": None}[key]
    return Period(key, start.astimezone(timezone.utc) if start else None, now)


@dataclass(frozen=True)
class Summary:
    orders: int = 0
    revenue: int = 0
    goods: int = 0
    shipping: int = 0
    discount: int = 0
    buyers: int = 0
    created: dict[str, int] = field(default_factory=dict)
    new_users: int = 0

    @property
    def average(self) -> int:
        return self.revenue // self.orders if self.orders else 0


@dataclass(frozen=True)
class ProductRow:
    name: str
    quantity: int
    revenue: int


@dataclass(frozen=True)
class DailyRow:
    day: date
    orders: int
    revenue: int


@dataclass(frozen=True)
class Dashboard:
    today: Summary
    week: Summary
    month: Summary
    awaiting_review: int
    pending_payment: int
    to_process: int  # paid, not started
    processing: int


@dataclass(frozen=True)
class ReportData:
    period: Period
    tz_name: str
    summary: Summary
    daily: list[DailyRow]
    products: list[ProductRow]
    orders: list[dict]
    items: list[dict]
    truncated: bool


def _sold_in(period: Period) -> list:
    cond = [Order.status.in_(SOLD), Order.paid_at.is_not(None), Order.paid_at <= period.end]
    if period.start is not None:
        cond.append(Order.paid_at >= period.start)
    return cond


def _created_in(period: Period) -> list:
    cond = [Order.created_at <= period.end]
    if period.start is not None:
        cond.append(Order.created_at >= period.start)
    return cond


class ReportService:
    def __init__(self, session: AsyncSession, rbac, tz_name: str = "Asia/Tehran") -> None:
        self._s, self._rbac, self._tz_name = session, rbac, tz_name
        self._tz = ZoneInfo(tz_name)

    async def _need(self, actor_id: int, *perms: P) -> None:
        if not await self._rbac.permissions_of(actor_id) & set(perms):
            raise PermissionDenied("missing permission")

    # ------------------------------------------------------------------ aggregates
    async def _summary(self, period: Period) -> Summary:
        row = (await self._s.execute(
            select(func.count(), func.coalesce(func.sum(Order.total), 0), func.coalesce(func.sum(Order.subtotal), 0),
                   func.coalesce(func.sum(Order.shipping_fee), 0), func.coalesce(func.sum(Order.discount), 0),
                   func.count(func.distinct(Order.user_id))).where(*_sold_in(period)))).one()
        created = dict((await self._s.execute(
            select(Order.status, func.count()).where(*_created_in(period)).group_by(Order.status))).all())
        users_cond = [User.created_at <= period.end] + ([User.created_at >= period.start] if period.start else [])
        new_users = await self._s.scalar(select(func.count()).select_from(User).where(*users_cond)) or 0
        return Summary(int(row[0]), int(row[1]), int(row[2]), int(row[3]), int(row[4]), int(row[5]), created, new_users)

    async def _daily(self, period: Period) -> list[DailyRow]:
        day = func.date(func.timezone(self._tz_name, Order.paid_at))
        rows = (await self._s.execute(
            select(day, func.count(), func.coalesce(func.sum(Order.total), 0)).where(*_sold_in(period))
            .group_by(day).order_by(day))).all()
        by_day = {r[0]: DailyRow(r[0], int(r[1]), int(r[2])) for r in rows}
        if period.start is None or not by_day:
            return list(by_day.values())
        out, d = [], period.start.astimezone(self._tz).date()
        last = period.end.astimezone(self._tz).date()
        while d <= last:  # zero-sales days are part of the picture
            out.append(by_day.get(d, DailyRow(d, 0, 0)))
            d += timedelta(days=1)
        return out

    async def _products(self, period: Period, limit: int) -> list[ProductRow]:
        revenue = func.sum(OrderItem.unit_price * OrderItem.quantity)
        rows = (await self._s.execute(
            select(OrderItem.product_name, func.sum(OrderItem.quantity), revenue)
            .join(Order, Order.id == OrderItem.order_id).where(*_sold_in(period))
            .group_by(OrderItem.product_name).order_by(revenue.desc(), OrderItem.product_name).limit(limit))).all()
        return [ProductRow(r[0], int(r[1]), int(r[2])) for r in rows]

    # ------------------------------------------------------------------ screens
    async def dashboard(self, actor_id: int) -> Dashboard:
        await self._need(actor_id, P.DASHBOARD_VIEW)
        now = datetime.now(timezone.utc)
        counts = dict((await self._s.execute(select(Order.status, func.count()).group_by(Order.status))).all())
        return Dashboard(
            await self._summary(period_bounds("today", self._tz, now)),
            await self._summary(period_bounds("7d", self._tz, now)),
            await self._summary(period_bounds("30d", self._tz, now)),
            counts.get("awaiting_review", 0), counts.get("pending_payment", 0),
            counts.get("paid", 0), counts.get("processing", 0))

    async def report(self, actor_id: int, key: str) -> tuple[Period, Summary, list[ProductRow], list[DailyRow]]:
        await self._need(actor_id, P.REPORT_VIEW)
        period = period_bounds(key, self._tz)
        return period, await self._summary(period), await self._products(period, 10), await self._daily(period)

    # ------------------------------------------------------------------ export
    async def export(self, actor_id: int, key: str) -> tuple[bytes, str, ReportData]:
        await self._need(actor_id, P.REPORT_EXPORT)
        # Serialize exports per actor until this transaction ends (after the file is sent), so the cooldown below
        # also holds for double taps / two devices: the second one waits, then sees the committed audit row.
        await self._s.execute(sql_text("SELECT pg_advisory_xact_lock(70076, hashtext(:k))"), {"k": f"export:{actor_id}"})
        recent = await self._s.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.actor_id == actor_id, AuditLog.action.in_(("report.export", "data.export")),
            AuditLog.created_at > datetime.now(timezone.utc) - EXPORT_COOLDOWN))
        if recent:
            raise Conflict("export cooldown", fa="⚠️ چند ثانیه صبر کن و دوباره خروجی بگیر.")
        period = period_bounds(key, self._tz)
        summary = await self._summary(period)
        order_rows = (await self._s.execute(
            select(Order, User).join(User, User.id == Order.user_id).where(*_created_in(period))
            .order_by(Order.id.desc()).limit(MAX_ORDER_ROWS + 1))).all()
        item_rows = (await self._s.execute(
            select(Order.number, OrderItem).join(OrderItem, OrderItem.order_id == Order.id).where(*_sold_in(period))
            .order_by(Order.id.desc(), OrderItem.id.desc()).limit(MAX_ITEM_ROWS + 1))).all()
        truncated = len(order_rows) > MAX_ORDER_ROWS or len(item_rows) > MAX_ITEM_ROWS
        # the cap keeps the NEWEST rows; present them oldest-first
        order_rows = order_rows[:MAX_ORDER_ROWS][::-1]
        item_rows = item_rows[:MAX_ITEM_ROWS][::-1]
        orders = [self._order_dict(o, u) for o, u in order_rows]
        items = [{"number": n, "product": i.product_name, "variant": i.variant_title or "", "sku": i.sku,
                  "quantity": i.quantity, "unit_price": i.unit_price, "line_total": i.unit_price * i.quantity}
                 for n, i in item_rows]
        data = ReportData(period, self._tz_name, summary, await self._daily(period), await self._products(period, 200),
                          orders, items, truncated)
        content = await asyncio.to_thread(build_workbook, data)
        await audit.record(self._s, actor_id=actor_id, action="report.export", target_type="report", target_id=key,
                           new={"orders": len(orders), "items": len(items), "truncated": truncated})
        stamp = datetime.now(self._tz).strftime("%Y%m%d-%H%M")
        return content, f"report_{key}_{stamp}.xlsx", data

    def _order_dict(self, o: Order, u: User) -> dict:
        def local(dt):
            return dt.astimezone(self._tz).replace(tzinfo=None) if dt else None
        return {
            "number": o.number, "created": local(o.created_at), "status": o.status,
            "customer": u.full_name or u.first_name, "telegram_id": u.telegram_id, "username": u.username or "",
            "phone": o.phone or "", "province": o.province or "", "city": o.city or "", "address": o.address or "",
            "postal_code": o.postal_code or "", "shipping": o.shipping_name, "subtotal": o.subtotal,
            "discount": o.discount, "coupon": o.coupon_code or "", "shipping_fee": o.shipping_fee, "total": o.total,
            "paid": local(o.paid_at), "tracking": o.tracking_code or "",
        }


# ---------------------------------------------------------------------- workbook (pure, runs in a thread)

STATUS_FA = {"pending_payment": "در انتظار پرداخت", "awaiting_review": "در انتظار بررسی رسید", "paid": "پرداخت‌شده",
             "processing": "در حال آماده‌سازی", "shipped": "ارسال‌شده", "delivered": "تحویل‌شده",
             "cancelled": "لغوشده", "expired": "منقضی"}


def build_workbook(data: ReportData) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    wb = Workbook()

    def sheet(title: str, headers: list[str], rows: list[list], money: set[int] = frozenset(), first=False):
        ws = wb.active if first else wb.create_sheet()
        ws.title = title
        ws.sheet_view.rightToLeft = True
        ws.append(headers)
        for c in ws[1]:
            c.font = Font(bold=True)
        for row in rows:
            ws.append(row)
        for r in ws.iter_rows(min_row=2):
            for idx, cell in enumerate(r):
                if isinstance(cell.value, str):
                    cell.data_type = "s"  # never a formula, whatever the text starts with
                elif idx in money and isinstance(cell.value, int):
                    cell.number_format = "#,##0"
        for i, h in enumerate(headers, start=1):
            ws.column_dimensions[get_column_letter(i)].width = max(14, min(40, len(h) + 6))
        ws.freeze_panes = "A2"
        return ws

    s, p = data.summary, data.period
    local = ZoneInfo(data.tz_name)
    span = (f"{p.start.astimezone(local):%Y-%m-%d %H:%M}" if p.start else "ابتدا") + f" تا {p.end.astimezone(local):%Y-%m-%d %H:%M}"
    rows = [
        ["بازه", PERIOD_FA[p.key]], ["از/تا (وقت فروشگاه)", span],
        ["تعریف فروش", "سفارش‌هایی که پرداخت‌شان تأیید شده و لغو/منقضی نشده‌اند؛ مبنا: زمان تأیید پرداخت"],
        ["تعداد سفارش فروش", s.orders], ["مبلغ فروش (تومان)", s.revenue], ["جمع کالاها", s.goods],
        ["هزینهٔ ارسال", s.shipping], ["جمع تخفیف", s.discount], ["میانگین سفارش", s.average],
        ["تعداد خریدار", s.buyers], ["کاربر جدید", s.new_users],
    ] + [[f"سفارش ثبت‌شده · {STATUS_FA.get(k, k)}", v] for k, v in sorted(s.created.items())]
    if data.truncated:
        rows.append(["هشدار", f"داده‌ها به سقف {MAX_ORDER_ROWS} سفارش / {MAX_ITEM_ROWS} قلم محدود شد (جدیدترین‌ها نگه داشته شد؛ خلاصه و محصولات کل بازه را شامل می‌شوند)؛ بازهٔ کوتاه‌تری انتخاب کن"])
    ws = sheet("خلاصه", ["مورد", "مقدار"], rows, first=True)
    for r in ws.iter_rows(min_row=2):
        if isinstance(r[1].value, int):
            r[1].number_format = "#,##0"
    sheet("روزانه", ["تاریخ", "تعداد سفارش", "مبلغ فروش"], [[d.day.isoformat(), d.orders, d.revenue] for d in data.daily], {2})
    sheet("محصولات", ["محصول", "تعداد فروش", "مبلغ فروش (بدون کوپن)"], [[r.name, r.quantity, r.revenue] for r in data.products], {1, 2})
    sheet("اقلام فروش", ["شمارهٔ سفارش", "محصول", "مدل", "SKU", "تعداد", "قیمت واحد", "جمع"],
          [[i["number"], i["product"], i["variant"], i["sku"], i["quantity"], i["unit_price"], i["line_total"]] for i in data.items], {5, 6})
    sheet("سفارش‌ها",
          ["شمارهٔ سفارش", "تاریخ ثبت", "وضعیت", "مشتری", "آیدی تلگرام", "یوزرنیم", "موبایل", "استان", "شهر", "آدرس",
           "کدپستی", "روش ارسال", "جمع کالا", "تخفیف", "کد تخفیف", "هزینهٔ ارسال", "مبلغ کل", "تاریخ پرداخت", "کد رهگیری"],
          [[o["number"], o["created"], STATUS_FA.get(o["status"], o["status"]), o["customer"], str(o["telegram_id"]),
            o["username"], o["phone"], o["province"], o["city"], o["address"], o["postal_code"], o["shipping"],
            o["subtotal"], o["discount"], o["coupon"], o["shipping_fee"], o["total"], o["paid"], o["tracking"]]
           for o in data.orders], {12, 13, 15, 16})
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

"""Data exports to Excel: catalog, customers (with purchase totals), coupons, payments.

Every export needs REPORT_EXPORT plus the permission to SEE that kind of data (a role that cannot view customers
can never download their phone numbers and addresses). Exports are serialised per admin, rate limited, capped in
size, and audited. The sales report workbook lives in `services/reports.py`.

Definitions
* A purchase ("sale") is an order whose payment was approved and that is still alive (paid, processing, shipped,
  delivered) - the same definition as the sales report.
* "Total purchase" of a customer = sum of order totals (goods + shipping - discount) of their sales.
* "Items bought" = sum of quantities on those orders.
"""
import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, InvalidInput, PermissionDenied
from app.core.permissions import Permission as P
from app.db.models import (
    AuditLog, Category, Coupon, CouponRedemption, Order, OrderItem, Payment, Product, ProductVariant, User, UserAddress,
)
from app.services import audit
from app.services.audit_view import action_fa, dumps
from app.services.reports import SOLD, STATUS_FA
from app.utils.xlsx import SheetSpec, write_workbook

MAX_ROWS = 50_000
COOLDOWN = timedelta(seconds=15)
KINDS = ("catalog", "customers", "coupons", "payments", "audit")
KIND_FA = {"catalog": "کاتالوگ و موجودی", "customers": "مشتریان و خریداران", "coupons": "کدهای تخفیف", "payments": "پرداخت‌ها", "audit": "لاگ ممیزی"}
# REPORT_EXPORT is always required; these are the extra permissions that allow seeing the data itself.
VIEW_PERMISSION = {"catalog": P.PRODUCT_VIEW, "customers": P.USER_VIEW, "coupons": P.COUPON_VIEW, "payments": P.PAYMENT_VIEW, "audit": P.AUDIT_LOG_VIEW}
PAYMENT_FA = {"pending": "منتظر رسید", "submitted": "رسید ارسال‌شده", "approved": "تأییدشده", "rejected": "ردشده", "cancelled": "لغوشده"}
COUPON_KIND_FA = {"percent": "درصدی", "fixed": "مبلغ ثابت"}


@dataclass(frozen=True)
class ExportResult:
    content: bytes
    filename: str
    kind: str
    counts: dict[str, int]
    truncated: bool


def can_export(kind: str, permissions: frozenset[P]) -> bool:
    return P.REPORT_EXPORT in permissions and VIEW_PERMISSION[kind] in permissions


class ExportService:
    def __init__(self, session: AsyncSession, rbac, tz_name: str = "Asia/Tehran") -> None:
        self._s, self._rbac, self._tz = session, rbac, ZoneInfo(tz_name)

    def _local(self, dt: datetime | None) -> datetime | None:
        return dt.astimezone(self._tz).replace(tzinfo=None) if dt else None

    async def export(self, actor_id: int, kind: str) -> ExportResult:
        if kind not in KINDS:
            raise InvalidInput(fa="⚠️ نوع خروجی نامعتبر است.")
        granted = await self._rbac.permissions_of(actor_id)
        if not can_export(kind, granted):
            raise PermissionDenied(f"missing permission for export {kind}")
        # Heavy workbooks are built in memory: only one export runs store-wide at a time.
        if not await self._s.scalar(sql_text("SELECT pg_try_advisory_xact_lock(70078)")):
            raise Conflict("export busy", fa="⚠️ خروجی دیگری در حال ساخت است؛ چند ثانیه بعد دوباره تلاش کن.")
        # One export at a time per admin, held until the transaction ends (after the file is sent), so the cooldown
        # below also stops double taps and two devices: the second waits, then sees the committed audit row.
        await self._s.execute(sql_text("SELECT pg_advisory_xact_lock(70076, hashtext(:k))"), {"k": f"export:{actor_id}"})
        recent = await self._s.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.actor_id == actor_id, AuditLog.action.in_(("report.export", "data.export")),
            AuditLog.created_at > datetime.now(timezone.utc) - COOLDOWN))
        if recent:
            raise Conflict("export cooldown", fa="⚠️ چند ثانیه صبر کن و دوباره خروجی بگیر.")
        sheets, truncated = await getattr(self, f"_{kind}")()
        content = await asyncio.to_thread(write_workbook, sheets)
        counts = {s.title: len(s.rows) for s in sheets}
        await audit.record(self._s, actor_id=actor_id, action="data.export", target_type="export", target_id=kind,
                           new={"counts": counts, "truncated": truncated})
        stamp = datetime.now(self._tz).strftime("%Y%m%d-%H%M")
        return ExportResult(content, f"{kind}_{stamp}.xlsx", kind, counts, truncated)

    # ------------------------------------------------------------------ catalog

    async def _category_paths(self) -> tuple[list[Category], dict[int, str]]:
        cats = list((await self._s.scalars(select(Category).order_by(Category.id))).all())
        by_id = {c.id: c for c in cats}

        def path(c: Category) -> str:
            names, seen = [], set()
            while c is not None and c.id not in seen:
                seen.add(c.id)
                names.append(c.name)
                c = by_id.get(c.parent_id)
            return " > ".join(reversed(names))

        return cats, {c.id: path(c) for c in cats}

    async def _catalog(self) -> tuple[list[SheetSpec], bool]:
        cats, paths = await self._category_paths()
        product_counts = dict((await self._s.execute(
            select(Product.category_id, func.count()).group_by(Product.category_id))).all())
        cat_rows = [[c.id, c.parent_id, paths[c.id], c.name, c.icon, c.sort_order, c.is_active,
                     int(product_counts.get(c.id, 0))] for c in cats]

        sold = (select(OrderItem.variant_id.label("vid"), func.sum(OrderItem.quantity).label("qty"),
                       func.sum(OrderItem.unit_price * OrderItem.quantity).label("rev"))
                .join(Order, Order.id == OrderItem.order_id)
                .where(Order.status.in_(SOLD), Order.paid_at.is_not(None), OrderItem.variant_id.is_not(None))
                .group_by(OrderItem.variant_id).subquery())
        products = (await self._s.execute(
            select(Product).order_by(Product.id).limit(MAX_ROWS + 1))).scalars().all()
        variants = (await self._s.execute(
            select(ProductVariant, Product, sold.c.qty, sold.c.rev)
            .join(Product, Product.id == ProductVariant.product_id)
            .outerjoin(sold, sold.c.vid == ProductVariant.id)
            .order_by(ProductVariant.id).limit(MAX_ROWS + 1))).all()
        truncated = len(products) > MAX_ROWS or len(variants) > MAX_ROWS
        products, variants = products[:MAX_ROWS], variants[:MAX_ROWS]
        agg: dict[int, list[int]] = {}
        for v, _p, _q, _r in variants:
            row = agg.setdefault(v.product_id, [0, 0])
            row[0] += 1
            row[1] += v.stock
        prod_rows = [[p.id, p.category_id, paths.get(p.category_id, ""), p.name, p.description or "", p.base_price,
                      p.is_active, p.is_featured, p.is_bestseller, self._local(p.archived_at),
                      agg.get(p.id, [0, 0])[0], agg.get(p.id, [0, 0])[1]] for p in products]
        var_rows = [[v.id, p.id, p.name, paths.get(p.category_id, ""), v.sku, v.title or "",
                     v.price_override or p.base_price, v.price_override, v.stock, v.reserved, v.stock - v.reserved,
                     v.low_stock_threshold, v.is_active, int(qty or 0), int(rev or 0)]
                    for v, p, qty, rev in variants]
        sheets = [
            SheetSpec("دسته‌بندی‌ها", ["شناسه", "شناسهٔ والد", "مسیر", "نام", "آیکون", "ترتیب", "فعال", "تعداد محصول"], cat_rows),
            SheetSpec("محصولات", ["شناسه", "شناسهٔ دسته", "مسیر دسته", "نام", "توضیحات", "قیمت پایه", "فعال", "ویژه",
                                  "پرفروش", "تاریخ بایگانی", "تعداد مدل", "جمع موجودی"], prod_rows, frozenset({5})),
            SheetSpec("مدل‌ها و موجودی", ["شناسهٔ مدل", "شناسهٔ محصول", "محصول", "مسیر دسته", "SKU", "عنوان مدل", "قیمت",
                                          "قیمت اختصاصی", "موجودی", "رزرو", "قابل فروش", "آستانهٔ کمبود", "فعال",
                                          "تعداد فروخته‌شده", "مبلغ فروش"], var_rows, frozenset({6, 7, 14})),
        ]
        return sheets, truncated

    # ------------------------------------------------------------------ customers

    async def _customers(self) -> tuple[list[SheetSpec], bool]:
        sold = (select(Order.user_id.label("uid"), func.count().label("n"), func.sum(Order.total).label("spent"),
                       func.min(Order.paid_at).label("first"), func.max(Order.paid_at).label("last"))
                .where(Order.status.in_(SOLD), Order.paid_at.is_not(None)).group_by(Order.user_id).subquery())
        qty = (select(Order.user_id.label("uid"), func.sum(OrderItem.quantity).label("q"))
               .join(OrderItem, OrderItem.order_id == Order.id)
               .where(Order.status.in_(SOLD), Order.paid_at.is_not(None)).group_by(Order.user_id).subquery())
        created = select(Order.user_id.label("uid"), func.count().label("n")).group_by(Order.user_id).subquery()
        addresses = select(UserAddress.user_id.label("uid"), func.count().label("n")).group_by(UserAddress.user_id).subquery()
        rows = (await self._s.execute(
            select(User, created.c.n, sold.c.n, sold.c.spent, qty.c.q, sold.c.first, sold.c.last, addresses.c.n)
            .outerjoin(created, created.c.uid == User.id).outerjoin(sold, sold.c.uid == User.id)
            .outerjoin(qty, qty.c.uid == User.id).outerjoin(addresses, addresses.c.uid == User.id)
            .order_by(User.id).limit(MAX_ROWS + 1))).all()
        truncated = len(rows) > MAX_ROWS
        rows = rows[:MAX_ROWS]

        def record(u, created_n, sold_n, spent, items, first, last, addr_n) -> list:
            sold_n, spent = int(sold_n or 0), int(spent or 0)
            return [u.id, str(u.telegram_id), u.username or "", u.full_name or " ".join(filter(None, [u.first_name, u.last_name])),
                    u.phone or "", self._local(u.created_at), self._local(u.last_activity_at),
                    int(created_n or 0), sold_n, spent, spent // sold_n if sold_n else 0, int(items or 0),
                    self._local(first), self._local(last), int(addr_n or 0), u.is_banned, u.is_blocked_bot, u.broadcast_opt_out]

        records = [record(*r) for r in rows]
        headers = ["شناسه", "آیدی تلگرام", "یوزرنیم", "نام", "موبایل", "تاریخ عضویت", "آخرین فعالیت", "سفارش ثبت‌شده",
                   "خرید موفق", "مجموع خرید (تومان)", "میانگین هر خرید", "تعداد اقلام خریداری‌شده", "اولین خرید",
                   "آخرین خرید", "آدرس ذخیره‌شده", "مسدود (ban)", "بات را بلاک کرده", "عدم دریافت تبلیغ"]
        money = frozenset({9, 10})
        buyers = sorted((r for r in records if r[8] > 0), key=lambda r: (-r[9], r[0]))
        buyer_rows = [[rank] + r[:2] + r[2:5] + r[8:14] for rank, r in enumerate(buyers, start=1)]
        addr_rows = (await self._s.execute(
            select(User.telegram_id, UserAddress).join(User, User.id == UserAddress.user_id)
            .order_by(UserAddress.id).limit(MAX_ROWS + 1))).all()
        truncated = truncated or len(addr_rows) > MAX_ROWS
        addr_out = [[str(tid), a.recipient_name, a.phone, a.province, a.city, a.address, a.postal_code, a.is_default]
                    for tid, a in addr_rows[:MAX_ROWS]]
        sheets = [
            SheetSpec("مشتریان", headers, records, money),
            SheetSpec("خریداران برتر", ["رتبه", "شناسه", "آیدی تلگرام", "یوزرنیم", "نام", "موبایل", "خرید موفق",
                                        "مجموع خرید (تومان)", "میانگین هر خرید", "تعداد اقلام", "اولین خرید", "آخرین خرید"],
                      buyer_rows, frozenset({7, 8})),
            SheetSpec("آدرس‌ها", ["آیدی تلگرام", "گیرنده", "موبایل", "استان", "شهر", "آدرس", "کدپستی", "پیش‌فرض"], addr_out),
        ]
        return sheets, truncated

    # ------------------------------------------------------------------ coupons

    async def _coupons(self) -> tuple[list[SheetSpec], bool]:
        used = (select(CouponRedemption.coupon_id.label("cid"), func.count().label("n"), func.sum(CouponRedemption.amount).label("amt"))
                .where(CouponRedemption.released_at.is_(None)).group_by(CouponRedemption.coupon_id).subquery())
        coupons = (await self._s.execute(
            select(Coupon, used.c.n, used.c.amt).outerjoin(used, used.c.cid == Coupon.id)
            .order_by(Coupon.id).limit(MAX_ROWS + 1))).all()
        uses = (await self._s.execute(
            select(Coupon.code, Order.number, User.telegram_id, CouponRedemption)
            .join(Coupon, Coupon.id == CouponRedemption.coupon_id).join(Order, Order.id == CouponRedemption.order_id)
            .join(User, User.id == CouponRedemption.user_id).order_by(CouponRedemption.id).limit(MAX_ROWS + 1))).all()
        truncated = len(coupons) > MAX_ROWS or len(uses) > MAX_ROWS
        coupon_rows = [[c.id, c.code, COUPON_KIND_FA.get(c.kind, c.kind), c.value, c.max_discount, c.min_subtotal,
                        c.usage_limit, c.per_user_limit, int(n or 0), int(amt or 0), self._local(c.expires_at),
                        c.is_active, self._local(c.created_at)] for c, n, amt in coupons[:MAX_ROWS]]
        use_rows = [[code, number, str(tid), r.amount, self._local(r.created_at), self._local(r.released_at)]
                    for code, number, tid, r in uses[:MAX_ROWS]]
        sheets = [
            SheetSpec("کدهای تخفیف", ["شناسه", "کد", "نوع", "مقدار", "سقف تخفیف", "حداقل خرید", "سقف کل استفاده",
                                      "سقف هر کاربر", "تعداد استفادهٔ فعال", "مجموع تخفیف", "انقضا", "فعال", "تاریخ ساخت"],
                      coupon_rows, frozenset({3, 4, 5, 9})),
            SheetSpec("استفاده‌ها", ["کد", "شمارهٔ سفارش", "آیدی تلگرام", "مبلغ تخفیف", "تاریخ", "آزادشده در"],
                      use_rows, frozenset({3})),
        ]
        return sheets, truncated

    # ------------------------------------------------------------------ payments

    async def _payments(self) -> tuple[list[SheetSpec], bool]:
        rows = (await self._s.execute(
            select(Payment, Order.number, Order.status, User.telegram_id)
            .join(Order, Order.id == Payment.order_id).join(User, User.id == Order.user_id)
            .order_by(Payment.id.desc()).limit(MAX_ROWS + 1))).all()
        truncated = len(rows) > MAX_ROWS
        out = [[p.id, number, str(tid), p.method, p.amount, PAYMENT_FA.get(p.status, p.status),
                STATUS_FA.get(order_status, order_status), self._local(p.created_at), self._local(p.submitted_at),
                str(p.reviewed_by) if p.reviewed_by else "", self._local(p.reviewed_at), p.reject_reason or ""]
               for p, number, order_status, tid in reversed(rows[:MAX_ROWS])]
        sheets = [SheetSpec("پرداخت‌ها", ["شناسه", "شمارهٔ سفارش", "آیدی تلگرام", "روش", "مبلغ", "وضعیت پرداخت", "وضعیت سفارش",
                                         "تاریخ ایجاد", "تاریخ ارسال رسید", "بررسی‌کننده", "تاریخ بررسی", "دلیل رد"],
                            out, frozenset({4}))]
        return sheets, truncated

    # ------------------------------------------------------------------ audit log

    async def _audit(self) -> tuple[list[SheetSpec], bool]:
        rows = (await self._s.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(MAX_ROWS + 1))).all()
        truncated = len(rows) > MAX_ROWS
        ids = {r.actor_id for r in rows[:MAX_ROWS]}
        names = {tid: (full, first) for tid, full, first in (await self._s.execute(
            select(User.telegram_id, User.full_name, User.first_name).where(User.telegram_id.in_(ids)))).all()} if ids else {}
        out = []
        for r in reversed(rows[:MAX_ROWS]):  # newest kept, shown oldest first
            who = names.get(r.actor_id)
            name = (who[0] or who[1]) if who else ""
            out.append([r.id, self._local(r.created_at), str(r.actor_id), name, r.action, action_fa(r.action),
                        r.target_type or "", r.target_id or "", dumps(r.old_value), dumps(r.new_value), dumps(r.meta)])
        sheets = [SheetSpec("لاگ ممیزی", ["شناسه", "زمان", "آیدی عامل", "نام عامل", "عمل", "شرح", "نوع هدف", "شناسهٔ هدف",
                                         "مقدار قبل", "مقدار بعد", "اطلاعات"], out, widths={8: 40, 9: 40, 10: 40})]
        return sheets, truncated

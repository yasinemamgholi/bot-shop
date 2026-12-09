"""Bulk import from Excel: new categories, new products (with models), stock updates, price updates.

How it stays safe
* Needs IMPORT_MANAGE plus the permission of the underlying action (CATEGORY_MANAGE, PRODUCT_CREATE+PRODUCT_EDIT,
  INVENTORY_MANAGE, PRODUCT_EDIT). Every row goes through `AdminCatalogService`, so all its rules (validation,
  locks, CHECK constraints, audit rows) apply exactly as for a manual edit.
* ONE code path for preview and apply: the preview runs the real logic inside a SAVEPOINT that is always rolled
  back, so what the admin sees is what will happen (up to concurrent changes, which the real run re-checks).
* All or nothing: any row error rolls the whole file back; nothing is half-imported.
* One import at a time store-wide (advisory lock 70077). A stock file (relative changes are not idempotent) cannot
  be applied twice: its SHA-256 is recorded in the audit row and a repeat is refused.
* The file is parsed defensively (see `app.utils.xlsx`): size/zip caps, no formulas, row cap.
"""
import asyncio
import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, DomainError, InvalidInput, PermissionDenied
from app.core.permissions import Permission as P
from app.db.models import AuditLog, Category, Product, ProductVariant
from app.db.models.catalog import MAX_CATEGORY_DEPTH
from app.services import audit
from app.services.admin import validation as val
from app.services.admin.catalog import AdminCatalogService
from app.utils.formatters import normalize_text
from app.utils.xlsx import Column, SheetSpec, Table, read_table, write_workbook

MAX_ROWS = 1000
KINDS = ("categories", "products", "stock", "prices")
KIND_FA = {"categories": "دسته‌بندی‌های جدید", "products": "محصولات جدید", "stock": "به‌روزرسانی موجودی", "prices": "به‌روزرسانی قیمت"}
# IMPORT_MANAGE is always required on top of these.
NEEDS: dict[str, tuple[P, ...]] = {
    "categories": (P.CATEGORY_MANAGE,), "products": (P.PRODUCT_CREATE, P.PRODUCT_EDIT),
    "stock": (P.INVENTORY_MANAGE,), "prices": (P.PRODUCT_EDIT,),
}
BIG_PRICE_CHANGE = 0.5  # a change beyond +-50% is flagged in the preview (not blocked)
SAMPLE_LIMIT = 8

COLUMNS: dict[str, list[Column]] = {
    "categories": [
        Column("name", "نام", ("category", "نام دسته")),
        Column("parent_path", "مسیر والد", ("parent", "والد")),
        Column("icon", "آیکون", ("emoji", "ایموجی")),
        Column("is_active", "فعال", ("active",)),
    ],
    "products": [
        Column("category_path", "مسیر دسته", ("category", "دسته", "دسته‌بندی")),
        Column("name", "نام محصول", ("نام", "product")),
        Column("base_price", "قیمت پایه", ("price", "قیمت")),
        Column("sku", "SKU", ("کد کالا",)),
        Column("stock", "موجودی", ("quantity", "تعداد")),
        Column("description", "توضیحات", ("description",)),
        Column("variant_title", "عنوان مدل", ("variant", "مدل")),
        Column("variant_price", "قیمت مدل", ("price_override", "قیمت اختصاصی")),
        Column("low_stock_threshold", "آستانهٔ کمبود", ("threshold",)),
        Column("is_active", "فعال", ("active",)),
        Column("is_featured", "ویژه", ("featured",)),
        Column("is_bestseller", "پرفروش", ("bestseller",)),
    ],
    "stock": [
        Column("sku", "SKU", ("کد کالا",)),
        Column("adjustment", "تغییر موجودی", ("delta", "افزایش/کاهش")),
        Column("stock", "موجودی", ("quantity", "موجودی جدید")),
        Column("reason", "دلیل", ("note", "توضیح")),
    ],
    "prices": [
        Column("sku", "SKU", ("کد کالا",)),
        Column("price", "قیمت", ("new_price", "قیمت جدید")),
    ],
}
REQUIRED = {"categories": ("name",), "products": ("category_path", "name", "base_price", "sku"), "stock": ("sku",), "prices": ("sku", "price")}
ANY_OF = {"stock": ("adjustment", "stock")}
GUIDE = {
    "categories": {
        "name": ("لازم", "نام دستهٔ جدید", "کفش ورزشی"),
        "parent_path": ("اختیاری", "مسیر دستهٔ والد با > ؛ خالی = دستهٔ اصلی. والد باید وجود داشته باشد یا بالاتر در همین فایل آمده باشد", "کفش > مردانه"),
        "icon": ("اختیاری", "یک ایموجی؛ پیش‌فرض 📁", "👟"),
        "is_active": ("اختیاری", "بله/خیر؛ پیش‌فرض بله", "بله"),
    },
    "products": {
        "category_path": ("لازم", "مسیر دستهٔ نهایی با >؛ دسته باید از قبل وجود داشته باشد", "کفش > مردانه"),
        "name": ("لازم", "نام محصول. چند ردیف با نام و دستهٔ یکسان = مدل‌های یک محصول", "کتانی نایک"),
        "base_price": ("لازم", "قیمت به تومان", "1250000"),
        "sku": ("لازم", "کد یکتای کالا (فقط حروف انگلیسی/عدد و . _ -)", "NIKE-42-BLK"),
        "stock": ("اختیاری", "موجودی اولیه؛ پیش‌فرض ۰", "10"),
        "description": ("اختیاری", "توضیحات محصول", ""),
        "variant_title": ("فقط محصول چندمدلی", "عنوان مدل، مثلاً «قرمز / L». برای محصول تک‌مدلی خالی بگذار", "مشکی / 42"),
        "variant_price": ("اختیاری", "قیمت اختصاصی همین مدل (خالی = قیمت پایه)", ""),
        "low_stock_threshold": ("اختیاری", "آستانهٔ هشدار کمبود؛ پیش‌فرض ۳", "3"),
        "is_active": ("اختیاری", "بله/خیر؛ پیش‌فرض بله", "بله"),
        "is_featured": ("اختیاری", "بله/خیر؛ پیش‌فرض خیر", "خیر"),
        "is_bestseller": ("اختیاری", "بله/خیر؛ پیش‌فرض خیر", "خیر"),
    },
    "stock": {
        "sku": ("لازم", "کد کالای موجود", "NIKE-42-BLK"),
        "adjustment": ("یکی از این دو", "تغییر نسبی با علامت: +10 یا -3", "+10"),
        "stock": ("یکی از این دو", "موجودی جدید (مطلق)", "25"),
        "reason": ("اختیاری", "دلیل، برای ثبت در لاگ", "خرید جدید"),
    },
    "prices": {
        "sku": ("لازم", "کد کالای موجود", "NIKE-42-BLK"),
        "price": ("لازم", "قیمت جدید به تومان. محصول تک‌مدلی: قیمت پایه تغییر می‌کند؛ چندمدلی: قیمت همان مدل", "1350000"),
    },
}


class Bad(Exception):
    """A cell/row problem; the message is shown (with the row number) to the admin."""


@dataclass
class ImportReport:
    kind: str
    sha256: str
    rows: int
    applied: bool
    errors: list[tuple[int, str]] = field(default_factory=list)
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped: int = 0
    samples: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


class _Rollback(Exception):
    pass


def can_import(kind: str, permissions: frozenset[P]) -> bool:
    return P.IMPORT_MANAGE in permissions and set(NEEDS[kind]) <= permissions


# ---------------------------------------------------------------------- cell parsing

_TRUE = {"1", "true", "yes", "y", "بله", "فعال", "هست", "دارد", "✓", "✔"}
_FALSE = {"0", "false", "no", "n", "خیر", "نه", "غیرفعال", "نیست", "ندارد"}
_SIGNED = re.compile(r"[+-]?\d{1,15}")


def _text(value: Any, label: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise Bad(f"«{label}» باید متن باشد.")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value)


def _int(value: Any, label: str, *, signed: bool = False) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise Bad(f"«{label}» باید عدد باشد.")
    if isinstance(value, float):
        if not value.is_integer() or abs(value) > 1e15:
            raise Bad(f"«{label}» باید عدد صحیح باشد (اعشار مجاز نیست).")
        return int(value)
    if isinstance(value, int):
        return value
    text = normalize_text(str(value)).replace("−", "-").replace("–", "-")
    for unit in ("تومان", "ریال"):
        text = text.replace(unit, "")
    text = re.sub(r"[,٬،\s_\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", text)
    if not _SIGNED.fullmatch(text) or (not signed and text[0] in "+-"):
        raise Bad(f"«{label}» باید عدد صحیح باشد؛ «{str(value)[:30]}» معتبر نیست.")
    return int(text)


def _bool(value: Any, label: str, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    text = normalize_text(str(value))
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    raise Bad(f"«{label}» باید «بله» یا «خیر» باشد.")


def _sku(value: Any) -> str:
    text = _text(value, "SKU")
    if not text:
        raise Bad("SKU خالی است.")
    try:
        return val.validate_sku(text)
    except InvalidInput as exc:
        raise Bad("SKU معتبر نیست؛ فقط حروف انگلیسی/عدد و . _ - (۲ تا ۶۴ نویسه).") from exc


def split_path(value: Any, label: str) -> list[str]:
    text = _text(value, label)
    if not text:
        return []
    parts = [val.single_line(p) for p in re.split(r"[>/›»]", text)]
    if any(not p for p in parts):
        raise Bad(f"«{label}» نامعتبر است؛ بخش خالی دارد.")
    if len(parts) > MAX_CATEGORY_DEPTH:
        raise Bad(f"«{label}» بیش از {MAX_CATEGORY_DEPTH} سطح است.")
    return parts


def _plain(message: str) -> str:
    return re.sub(r"<[^>]+>", "", message).replace("⚠️", "").strip()


@dataclass
class _Ctx:
    errors: list[tuple[int, str]] = field(default_factory=list)
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped: int = 0
    samples: list[str] = field(default_factory=list)
    big_changes: list[str] = field(default_factory=list)

    def error(self, row: int, message: str) -> None:
        self.errors.append((row, message))

    def sample(self, line: str) -> None:
        if len(self.samples) < SAMPLE_LIMIT:
            self.samples.append(line)


class ImportService:
    def __init__(self, session: AsyncSession, rbac) -> None:
        self._s, self._rbac = session, rbac
        self._cat = AdminCatalogService(session, rbac)

    # ------------------------------------------------------------------ public

    def template(self, kind: str) -> tuple[bytes, str]:
        """Header-only data sheet plus a guide sheet (examples live in the guide so a forgotten example row can
        never be imported)."""
        self._check_kind(kind)
        cols = COLUMNS[kind]
        guide = [[c.label, c.key, *GUIDE[kind][c.key]] for c in cols]
        content = write_workbook([
            SheetSpec("داده", [c.label for c in cols], []),
            SheetSpec("راهنما", ["ستون", "نام انگلیسی", "وضعیت", "توضیح", "مثال"], guide, widths={3: 60}),
        ])
        return content, f"template_{kind}.xlsx"

    async def preview(self, actor_id: int, kind: str, content: bytes) -> ImportReport:
        return await self._run(actor_id, kind, content, apply=False)

    async def apply(self, actor_id: int, kind: str, content: bytes, expected_sha256: str | None = None) -> ImportReport:
        if expected_sha256 is not None and hashlib.sha256(content).hexdigest() != expected_sha256:
            raise Conflict("file changed", fa="⚠️ فایل با نسخهٔ بررسی‌شده فرق دارد؛ دوباره آن را بفرست.")
        report = await self._run(actor_id, kind, content, apply=True)
        if report.errors:  # nothing was written (rolled back); the caller's transaction ends here as well
            raise InvalidInput(fa=f"⚠️ فایل خطا دارد ({len(report.errors)} مورد)؛ هیچ تغییری اعمال نشد. دوباره پیش‌نمایش بگیر.")
        return report

    # ------------------------------------------------------------------ core

    @staticmethod
    def _check_kind(kind: str) -> None:
        if kind not in KINDS:
            raise InvalidInput(fa="⚠️ نوع ورودی نامعتبر است.")

    async def _run(self, actor_id: int, kind: str, content: bytes, *, apply: bool) -> ImportReport:
        self._check_kind(kind)
        granted = await self._rbac.permissions_of(actor_id)
        if not can_import(kind, granted):
            raise PermissionDenied(f"missing permission for import {kind}")
        sha = hashlib.sha256(content).hexdigest()
        # One import at a time for the whole store; held until the transaction ends.
        await self._s.execute(sql_text("SELECT pg_advisory_xact_lock(70077)"))
        table = await asyncio.to_thread(read_table, content, COLUMNS[kind], REQUIRED[kind], MAX_ROWS, ANY_OF.get(kind, ()))
        ctx = _Ctx()
        ctx.errors.extend(table.errors)
        if kind == "stock" and await self._already_imported(kind, sha):
            ctx.error(0, "این فایل قبلاً اعمال شده است؛ تغییرهای نسبی موجودی دوبار اعمال نمی‌شود. فایل تازه بساز.")
        try:
            async with self._s.begin_nested():
                if not ctx.errors:
                    if kind in ("stock", "prices"):
                        await self._lock_in_global_order(table)
                    await getattr(self, f"_{kind}")(actor_id, table, ctx)
                if not apply or ctx.errors:
                    raise _Rollback
                await audit.record(
                    self._s, actor_id=actor_id, action=f"import.{kind}", target_type="import", target_id=kind,
                    new={"created": ctx.created, "updated": ctx.updated, "unchanged": ctx.unchanged, "skipped": ctx.skipped},
                    meta={"sha256": sha, "rows": len(table.rows)})
        except _Rollback:
            pass
        except DBAPIError as exc:  # e.g. a deadlock/lock timeout against a concurrent checkout: nothing was applied
            raise Conflict("import conflict", fa="⚠️ همزمان با عملیات دیگری تداخل پیدا کرد؛ چند ثانیه بعد دوباره تلاش کن.") from exc
        ctx.errors.sort(key=lambda e: e[0])
        warnings = []
        if ctx.big_changes:
            warnings.append(f"{len(ctx.big_changes)} ردیف تغییر قیمت بیش از ۵۰٪ دارد: " + "، ".join(ctx.big_changes[:3]))
        return ImportReport(kind, sha, len(table.rows), apply and not ctx.errors, ctx.errors, ctx.created, ctx.updated,
                            ctx.unchanged, ctx.skipped, ctx.samples, warnings, table.ignored)

    async def _lock_in_global_order(self, table: Table) -> None:
        """Lock every product, then every variant the file touches, in ascending id order - the same order checkout
        uses - BEFORE any row is applied, so file order can never cause a deadlock with a customer's order."""
        skus = []
        for _row_no, data in table.rows:
            try:
                skus.append(_sku(data.get("sku")))
            except Bad:
                pass  # reported as a row error later
        if not skus:
            return
        found = (await self._s.execute(select(ProductVariant.id, ProductVariant.product_id).where(ProductVariant.sku.in_(skus)))).all()
        products = sorted({p for _v, p in found})
        variants = sorted({v for v, _p in found})
        if products:
            await self._s.execute(select(Product.id).where(Product.id.in_(products)).order_by(Product.id).with_for_update())
            await self._s.execute(select(ProductVariant.id).where(ProductVariant.id.in_(variants)).order_by(ProductVariant.id).with_for_update())

    async def _already_imported(self, kind: str, sha: str) -> bool:
        return bool(await self._s.scalar(select(AuditLog.id).where(
            AuditLog.action == f"import.{kind}", AuditLog.meta["sha256"].astext == sha).limit(1)))

    async def _row(self, ctx: _Ctx, row: int, fn) -> Any:
        """Run one row's work in its own savepoint; a rule violation becomes a row error, not a crash."""
        try:
            async with self._s.begin_nested():
                return await fn()
        except PermissionDenied:
            raise
        except Bad as exc:
            ctx.error(row, str(exc))
        except DomainError as exc:
            ctx.error(row, _plain(exc.fa or str(exc)) or "ردیف نامعتبر است.")
        return None

    async def _find_category(self, parts: list[str]) -> Category | None:
        parent_id, cat = None, None
        for name in parts:
            cat = await self._s.scalar(select(Category).where(
                func.lower(Category.name) == name.lower(),
                Category.parent_id.is_(None) if parent_id is None else Category.parent_id == parent_id))
            if cat is None:
                return None
            parent_id = cat.id
        return cat

    async def _variant_by_sku(self, sku: str) -> ProductVariant | None:
        return await self._s.scalar(select(ProductVariant).where(ProductVariant.sku == sku).execution_options(populate_existing=True))

    # ------------------------------------------------------------------ categories

    async def _categories(self, actor: int, table: Table, ctx: _Ctx) -> None:
        for row, data in table.rows:
            async def work(data=data):
                name = val.validate_category_name(_text(data.get("name"), "نام") or "")
                parts = split_path(data.get("parent_path"), "مسیر والد")
                parent = None
                if parts:
                    parent = await self._find_category(parts)
                    if parent is None:
                        raise Bad("مسیر والد پیدا نشد: " + " > ".join(parts))
                existing = await self._s.scalar(select(Category.id).where(
                    func.lower(Category.name) == name.lower(),
                    Category.parent_id.is_(None) if parent is None else Category.parent_id == parent.id))
                if existing:
                    ctx.skipped += 1  # already there: importing the same file twice is harmless
                    return
                active = _bool(data.get("is_active"), "فعال", True)
                icon = _text(data.get("icon"), "آیکون") or "📁"
                cat = await self._cat.create_category(actor, name, icon, parent.id if parent else None)
                if not active:
                    await self._cat.set_category_active(actor, cat.id, False)
                ctx.created += 1
                ctx.sample(" > ".join([*parts, name]))
            await self._row(ctx, row, work)

    # ------------------------------------------------------------------ products

    async def _products(self, actor: int, table: Table, ctx: _Ctx) -> None:
        seen: dict[str, int] = {}
        parsed: list[tuple[int, dict]] = []
        for row, data in table.rows:  # cell-level checks first, so every bad row is reported at once
            try:
                sku = _sku(data.get("sku"))
                if sku in seen:
                    raise Bad(f"SKU «{sku}» تکراری است (ردیف {seen[sku]}).")
                seen[sku] = row
                name = _text(data.get("name"), "نام محصول")
                if not name:
                    raise Bad("نام محصول خالی است.")
                path = split_path(data.get("category_path"), "مسیر دسته")
                if not path:
                    raise Bad("مسیر دسته خالی است.")
                price = _int(data.get("base_price"), "قیمت پایه")
                if price is None:
                    raise Bad("قیمت پایه خالی است.")
                vprice = _int(data.get("variant_price"), "قیمت مدل")
                stock = _int(data.get("stock"), "موجودی")
                threshold = _int(data.get("low_stock_threshold"), "آستانهٔ کمبود")
                parsed.append((row, {
                    "sku": sku, "name": val.single_line(name), "path": path, "price": val.validate_price(price),
                    "vprice": val.validate_price(vprice) if vprice is not None else None,
                    "stock": val.validate_stock(stock if stock is not None else 0),
                    "threshold": val.validate_threshold(threshold if threshold is not None else 3),
                    "description": _text(data.get("description"), "توضیحات"),
                    "vtitle": val.validate_variant_title(_text(data.get("variant_title"), "عنوان مدل")) if data.get("variant_title") is not None else None,
                    "active": _bool(data.get("is_active"), "فعال", True),
                    "featured": _bool(data.get("is_featured"), "ویژه", False),
                    "bestseller": _bool(data.get("is_bestseller"), "پرفروش", False),
                }))
            except Bad as exc:
                ctx.error(row, str(exc))
            except InvalidInput as exc:
                ctx.error(row, _plain(exc.fa or str(exc)))
        groups: dict[tuple[str, str], list[tuple[int, dict]]] = {}
        for row, d in parsed:
            groups.setdefault((" > ".join(d["path"]).lower(), d["name"].lower()), []).append((row, d))
        for members in groups.values():
            first_row, first = members[0]
            problem = self._group_problem(members)
            if problem:
                ctx.error(first_row, problem)
                continue

            async def work(members=members, first=first, first_row=first_row):
                category = await self._find_category(first["path"])
                if category is None:
                    raise Bad("دسته پیدا نشد: " + " > ".join(first["path"]))
                multi = len(members) > 1 or first["vtitle"] is not None
                if not multi and first["vprice"] is not None and first["vprice"] != first["price"]:
                    raise Bad("«قیمت مدل» فقط برای محصول چندمدلی (همراه «عنوان مدل») معتبر است.")
                variants = [{"title": d["vtitle"], "sku": d["sku"], "stock": d["stock"], "price_override": d["vprice"]}
                            for _r, d in members] if multi else ()
                description = next((d["description"] for _r, d in members if d["description"]), None)
                product = await self._cat.create_product(
                    actor, category_id=category.id, name=first["name"], description=description,
                    base_price=first["price"], sku=None if multi else first["sku"], stock=first["stock"],
                    variants=variants, is_featured=any(d["featured"] for _r, d in members),
                    is_bestseller=any(d["bestseller"] for _r, d in members), low_stock_threshold=first["threshold"])
                if not first["active"]:
                    await self._cat.set_flags(actor, product.id, is_active=False)
                ctx.created += 1
                ctx.sample(f"{first['name']} ← {' > '.join(first['path'])} ({len(members)} مدل)" if multi else f"{first['name']} ← {' > '.join(first['path'])}")
            await self._row(ctx, first_row, work)

    @staticmethod
    def _group_problem(members: list[tuple[int, dict]]) -> str | None:
        """Rows with the same category + name are the models of ONE product; they must agree."""
        if len(members) == 1:
            return None
        rows = "، ".join(str(r) for r, _ in members)
        if len({d["price"] for _r, d in members}) > 1:
            return f"ردیف‌های {rows}: قیمت پایهٔ یک محصول در ردیف‌های مدل‌ها باید یکسان باشد."
        if len({d["active"] for _r, d in members}) > 1 or len({d["threshold"] for _r, d in members}) > 1:
            return f"ردیف‌های {rows}: «فعال» و «آستانهٔ کمبود» باید در ردیف‌های یک محصول یکسان باشد."
        titles = [d["vtitle"] for _r, d in members]
        if any(t is None for t in titles):
            return f"ردیف‌های {rows}: محصول چندمدلی است؛ «عنوان مدل» هر ردیف لازم است."
        if len({t.lower() for t in titles}) != len(titles):
            return f"ردیف‌های {rows}: عنوان مدل‌ها تکراری است."
        return None

    # ------------------------------------------------------------------ stock

    async def _stock(self, actor: int, table: Table, ctx: _Ctx) -> None:
        seen: dict[str, int] = {}
        for row, data in table.rows:
            async def work(row=row, data=data):
                sku = _sku(data.get("sku"))
                if sku in seen:
                    raise Bad(f"SKU «{sku}» تکراری است (ردیف {seen[sku]}).")
                seen[sku] = row
                delta = _int(data.get("adjustment"), "تغییر موجودی", signed=True)
                absolute = _int(data.get("stock"), "موجودی")
                if (delta is None) == (absolute is None):
                    raise Bad("دقیقاً یکی از «تغییر موجودی» یا «موجودی» باید پر باشد.")
                variant = await self._variant_by_sku(sku)
                if variant is None:
                    raise Bad(f"SKU «{sku}» پیدا نشد.")
                reason = val.single_line(_text(data.get("reason"), "دلیل") or "")[:100] or "import"
                before = variant.stock
                if delta is not None:
                    if delta == 0:
                        raise Bad("تغییر موجودی نمی‌تواند صفر باشد.")
                    updated = await self._cat.adjust_stock(actor, variant.id, delta=delta, reason=f"import: {reason}")
                elif absolute == before:
                    ctx.unchanged += 1
                    return
                else:
                    updated = await self._cat.adjust_stock(actor, variant.id, set_to=absolute, reason=f"import: {reason}")
                ctx.updated += 1
                ctx.sample(f"{sku}: {before} ← {updated.stock}")
            await self._row(ctx, row, work)

    # ------------------------------------------------------------------ prices

    async def _prices(self, actor: int, table: Table, ctx: _Ctx) -> None:
        seen: dict[str, int] = {}
        for row, data in table.rows:
            async def work(row=row, data=data):
                sku = _sku(data.get("sku"))
                if sku in seen:
                    raise Bad(f"SKU «{sku}» تکراری است (ردیف {seen[sku]}).")
                seen[sku] = row
                new = _int(data.get("price"), "قیمت")
                if new is None:
                    raise Bad("قیمت خالی است.")
                new = val.validate_price(new)
                variant = await self._variant_by_sku(sku)
                if variant is None:
                    raise Bad(f"SKU «{sku}» پیدا نشد.")
                product = await self._s.get(Product, variant.product_id, populate_existing=True)
                models = await self._s.scalar(select(func.count()).select_from(ProductVariant).where(
                    ProductVariant.product_id == product.id))
                old = variant.price_override or product.base_price
                if new == old:
                    ctx.unchanged += 1
                    return
                if models == 1:  # a single-model product: its base price is the price
                    await self._cat.change_price(actor, product.id, new)
                    if variant.price_override is not None:
                        await self._cat.change_variant_price(actor, variant.id, None)
                else:  # one of several models: that model's own price (None = follow the base price)
                    await self._cat.change_variant_price(actor, variant.id, None if new == product.base_price else new)
                ctx.updated += 1
                ctx.sample(f"{sku}: {old:,} ← {new:,}")
                if abs(new - old) / old > BIG_PRICE_CHANGE:
                    ctx.big_changes.append(sku)
            await self._row(ctx, row, work)

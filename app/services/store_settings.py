"""Runtime store settings (STORE_SETTINGS), stored in `store_settings` and layered over the env defaults.

* `load_config` is read on every update by `StoreConfigMiddleware` (one tiny query), so a change made by an admin
  applies to the very next customer action, on every bot process.
* Writes go through `StoreSettingsService`: permission re-checked, value validated, upsert + audit row (old/new)
  in the caller's transaction. A missing row = the env default, so "reset" just deletes the row.
* Infrastructure values (token, owner, database, redis, timezone, max_admins) are NOT here on purpose.
"""
import html
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import InvalidInput, NotFound
from app.core.permissions import Permission as P
from app.core.settings import Settings
from app.db.models import StoreSetting
from app.services import audit
from app.services.admin.validation import _CONTROL, parse_int
from app.services.cart import CartPolicy
from app.utils.formatters import fa_num

ESCAPED_BUDGET = 1800  # welcome/support/help text after HTML escaping, well inside Telegram's 4096 limit
DEFAULT_STORE_NAME = "فروشگاه ما"
DEFAULT_CLOSED_MESSAGE = "🔒 فروشگاه موقتاً سفارش جدید نمی‌پذیرد. می‌توانی محصولات را ببینی؛ لطفاً بعداً دوباره سر بزن."


@dataclass(frozen=True)
class Spec:
    key: str
    kind: str  # int | text | bool
    label: str
    hint: str
    low: int = 0
    high: int = 0
    max_len: int = 0
    multiline: bool = False


SPEC: tuple[Spec, ...] = (
    Spec("closed", "bool", "🔒 حالت تعطیلی", "با روشن بودن، مشتری می‌تواند بگردد ولی سفارش جدید نمی‌تواند ثبت کند."),
    Spec("closed_message", "text", "💬 پیام تعطیلی", "متنی که هنگام تعطیلی به مشتری نشان داده می‌شود.", max_len=300, multiline=True),
    Spec("store_name", "text", "🏪 نام فروشگاه", "در پیام خوش‌آمد استفاده می‌شود.", max_len=60),
    Spec("welcome_text", "text", "👋 متن خوش‌آمد", "بعد از /start. می‌توانی <code>{name}</code> بنویسی تا نام کاربر جایش بیاید.", max_len=500, multiline=True),
    Spec("support_text", "text", "💬 متن پشتیبانی", "وقتی مشتری «پشتیبانی» را می‌زند. راه تماس را اینجا بنویس.", max_len=1000, multiline=True),
    Spec("help_text", "text", "ℹ️ متن راهنما", "وقتی مشتری «راهنما» را می‌زند.", max_len=1500, multiline=True),
    Spec("payment_timeout_minutes", "int", "⏱ مهلت پرداخت (دقیقه)", "پس از این مدت سفارش پرداخت‌نشده منقضی می‌شود.", 5, 1440),
    Spec("cart_max_lines", "int", "🛒 حداکثر ردیف سبد", "تعداد کالاهای متفاوت در یک سبد.", 1, 20),
    Spec("cart_max_quantity", "int", "🔢 حداکثر تعداد هر کالا", "در سبد خرید.", 1, 1000),
    Spec("max_open_orders", "int", "📦 حداکثر سفارش باز هر کاربر", "سفارش‌های پرداخت‌نشده/در بررسی.", 1, 20),
)
BY_KEY = {s.key: s for s in SPEC}
KEYS = tuple(s.key for s in SPEC)


@dataclass(frozen=True)
class StoreConfig:
    store_name: str
    welcome_text: str | None
    support_text: str | None
    help_text: str | None
    closed: bool
    closed_message: str
    payment_timeout_minutes: int
    cart_max_lines: int
    cart_max_quantity: int
    max_open_orders: int

    @property
    def cart_policy(self) -> CartPolicy:
        return CartPolicy(self.cart_max_lines, self.cart_max_quantity)

    @property
    def order_cfg(self) -> tuple[int, int]:
        return self.payment_timeout_minutes, self.max_open_orders

    @property
    def order_block(self) -> str | None:
        """Persian reason when new orders must be refused, else None."""
        return self.closed_message if self.closed else None


def defaults(env: Settings) -> dict[str, object]:
    return {
        "closed": False, "closed_message": DEFAULT_CLOSED_MESSAGE, "store_name": DEFAULT_STORE_NAME,
        "welcome_text": None, "support_text": None, "help_text": None,
        "payment_timeout_minutes": env.payment_timeout_minutes, "cart_max_lines": env.cart_max_lines,
        "cart_max_quantity": env.cart_max_quantity, "max_open_orders": env.max_open_orders,
    }


def _decode(spec: Spec, raw: str) -> object | None:
    """Stored text -> typed value; a corrupt/out-of-range row is ignored (falls back to the default)."""
    try:
        if spec.kind == "bool":
            return raw == "1"
        if spec.kind == "int":
            value = int(raw)
            return value if spec.low <= value <= spec.high else None
        return raw if 0 < len(raw) <= spec.max_len else None
    except ValueError:
        return None


async def stored(session: AsyncSession) -> dict[str, str]:
    return dict((await session.execute(select(StoreSetting.key, StoreSetting.value))).all())


async def load_config(session: AsyncSession, env: Settings) -> StoreConfig:
    values = defaults(env)
    for key, raw in (await stored(session)).items():
        spec = BY_KEY.get(key)
        if spec is not None and (decoded := _decode(spec, raw)) is not None:
            values[key] = decoded
    return StoreConfig(**values)  # type: ignore[arg-type]


def normalize(spec: Spec, text: str) -> str:
    """Validate one admin answer and return the string to store. Raises InvalidInput (Persian)."""
    if spec.kind == "int":
        value = parse_int(text)
        if value is None or not spec.low <= value <= spec.high:
            raise InvalidInput(fa=f"⚠️ عدد صحیح بین {fa_num(spec.low)} و {fa_num(spec.high)} بنویس.")
        return str(value)
    if spec.kind == "bool":
        raise InvalidInput(fa="⚠️ این گزینه با دکمه تغییر می‌کند.")
    cleaned = _CONTROL.sub(" ", text.replace("\r\n", "\n").replace("\r", "\n"))
    if spec.multiline:
        lines = [" ".join(line.split()) for line in cleaned.split("\n")]
        cleaned = "\n".join(lines).strip()
        while "\n\n\n" in cleaned:
            cleaned = cleaned.replace("\n\n\n", "\n\n")
    else:
        cleaned = " ".join(cleaned.split())
    if not cleaned:
        raise InvalidInput(fa="⚠️ متن خالی است.")
    if len(cleaned) > spec.max_len:
        raise InvalidInput(fa=f"⚠️ حداکثر {fa_num(spec.max_len)} حرف (الان {fa_num(len(cleaned))}).")
    if len(html.escape(cleaned, quote=False)) > ESCAPED_BUDGET:  # what customers receive is the escaped text
        raise InvalidInput(fa="⚠️ متن بیش از حد نویسه‌های خاص (&lt; &gt; &amp;) دارد؛ کوتاه‌ترش کن.")
    return cleaned


@dataclass(frozen=True)
class SettingRow:
    spec: Spec
    value: object
    is_default: bool


class StoreSettingsService:
    def __init__(self, session: AsyncSession, rbac, env: Settings) -> None:
        self._s, self._rbac, self._env = session, rbac, env

    async def _need(self, actor_id: int) -> None:
        await self._rbac.require(actor_id, P.STORE_SETTINGS)

    def _spec(self, key: str) -> Spec:
        spec = BY_KEY.get(key)
        if spec is None:
            raise NotFound("setting", fa="⚠️ تنظیم پیدا نشد.")
        return spec

    async def rows(self, actor_id: int) -> list[SettingRow]:
        await self._need(actor_id)
        config = await load_config(self._s, self._env)
        saved = await stored(self._s)
        return [SettingRow(s, getattr(config, s.key), s.key not in saved or _decode(s, saved[s.key]) is None) for s in SPEC]

    async def row(self, actor_id: int, key: str) -> SettingRow:
        spec = self._spec(key)
        return next(r for r in await self.rows(actor_id) if r.spec.key == spec.key)

    async def _write(self, actor_id: int, spec: Spec, new: str | None) -> None:
        old = (await stored(self._s)).get(spec.key)
        if old == new:
            return
        if new is None:
            await self._s.execute(delete(StoreSetting).where(StoreSetting.key == spec.key))
        else:
            stmt = pg_insert(StoreSetting).values(key=spec.key, value=new, updated_by=actor_id)
            await self._s.execute(stmt.on_conflict_do_update(
                index_elements=[StoreSetting.key],
                set_={"value": new, "updated_by": actor_id, "updated_at": datetime.now(timezone.utc)}))
        await audit.record(self._s, actor_id=actor_id, action="settings.update" if new is not None else "settings.reset",
                           target_type="setting", target_id=spec.key,
                           old={"value": old} if old is not None else None, new={"value": new} if new is not None else None)

    async def set_value(self, actor_id: int, key: str, text: str) -> None:
        await self._need(actor_id)
        spec = self._spec(key)
        await self._write(actor_id, spec, normalize(spec, text))

    async def set_closed(self, actor_id: int, closed: bool) -> None:
        await self._need(actor_id)
        await self._write(actor_id, BY_KEY["closed"], "1" if closed else None)

    async def reset(self, actor_id: int, key: str) -> None:
        await self._need(actor_id)
        await self._write(actor_id, self._spec(key), None)

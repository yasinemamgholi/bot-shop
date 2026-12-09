"""Broadcast service: create/cancel/list (staff) and the delivery primitives used by the worker.

Delivery is AT-MOST-ONCE: a recipient row is claimed (`sending`) and COMMITTED before the Telegram call,
then marked sent/blocked/failed. A crash between claim and result can lose one message, never duplicate it
(stale claims are turned into `failed` by `recover_stale`). Recipients are snapshotted at creation.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, insert, literal, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, InvalidInput, NotFound, PermissionDenied
from app.core.permissions import Permission as P
from app.db.models import Broadcast, BroadcastRecipient, Order, User
from app.services import audit

TEXT_MAX = 3500
CAPTION_MAX = 1000
LOCK_KEY = 70074
STALE_AFTER = timedelta(minutes=5)
PAGE_SIZE = 6
BUYER_STATUSES = ("paid", "processing", "shipped", "delivered")


def clean_text(raw: str, has_photo: bool) -> str:
    value = "\n".join(line.rstrip() for line in (raw or "").replace("\r", "").strip().split("\n"))
    limit = CAPTION_MAX if has_photo else TEXT_MAX
    if len(value) < 3:
        raise InvalidInput(fa="⚠️ متن پیام خیلی کوتاه است.")
    if len(value) > limit:
        raise InvalidInput(fa=f"⚠️ متن حداکثر {limit} نویسه می‌تواند باشد (الان {len(value)}).")
    return value


@dataclass(frozen=True)
class Progress:
    broadcast: Broadcast
    total: int
    pending: int
    sent: int
    blocked: int
    failed: int

    @property
    def done_count(self) -> int:
        return self.sent + self.blocked + self.failed


class BroadcastService:
    def __init__(self, session: AsyncSession, rbac=None) -> None:
        self._s, self._rbac = session, rbac

    async def _need(self, actor_id: int, *perms: P) -> None:
        if not await self._rbac.permissions_of(actor_id) & set(perms):
            raise PermissionDenied("missing permission")

    # ------------------------------------------------------------------ audience
    def _audience_query(self, audience: str):
        q = select(User.telegram_id).where(
            User.is_banned.is_(False), User.is_blocked_bot.is_(False), User.broadcast_opt_out.is_(False))
        if audience == "buyers":
            q = q.where(User.id.in_(select(Order.user_id).where(Order.status.in_(BUYER_STATUSES))))
        return q

    async def audience_size(self, actor_id: int, audience: str) -> int:
        await self._need(actor_id, P.BROADCAST_SEND)
        if audience not in ("all", "buyers"):
            raise InvalidInput(fa="⚠️ مخاطب نامعتبر است.")
        # the creator gets the preview/test message, so they are not counted (matches create())
        q = self._audience_query(audience).where(User.telegram_id != actor_id)
        return await self._s.scalar(select(func.count()).select_from(q.subquery())) or 0

    # ------------------------------------------------------------------ create / cancel
    async def create(self, actor_id: int, *, audience: str, body: str, photo_file_id: str | None) -> Broadcast:
        await self._need(actor_id, P.BROADCAST_SEND)
        if audience not in ("all", "buyers"):
            raise InvalidInput(fa="⚠️ مخاطب نامعتبر است.")
        body = clean_text(body, bool(photo_file_id))
        await self._s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": LOCK_KEY})
        if await self._s.scalar(select(Broadcast.id).where(Broadcast.status == "sending")):
            raise Conflict("a broadcast is running", fa="⚠️ یک پیام همگانی در حال ارسال است؛ صبر کن تمام شود یا لغوش کن.")
        broadcast = Broadcast(created_by=actor_id, audience=audience, text=body, photo_file_id=photo_file_id)
        try:
            async with self._s.begin_nested():
                self._s.add(broadcast)
                await self._s.flush()
        except IntegrityError as exc:
            raise Conflict("a broadcast is running", fa="⚠️ یک پیام همگانی در حال ارسال است.") from exc
        ids = self._audience_query(audience).where(User.telegram_id != actor_id)  # the creator got the preview
        await self._s.execute(insert(BroadcastRecipient).from_select(
            ["broadcast_id", "telegram_id"], ids.add_columns(literal(broadcast.id)).with_only_columns(
                literal(broadcast.id), User.telegram_id)))
        total = await self._s.scalar(select(func.count()).select_from(BroadcastRecipient).where(
            BroadcastRecipient.broadcast_id == broadcast.id)) or 0
        if total == 0:
            raise Conflict("empty audience", fa="⚠️ هیچ مخاطبی برای این پیام پیدا نشد.")
        await audit.record(self._s, actor_id=actor_id, action="broadcast.create", target_type="broadcast",
                           target_id=broadcast.id, new={"audience": audience, "recipients": total,
                                                        "has_photo": bool(photo_file_id)})
        return broadcast

    async def cancel(self, actor_id: int, broadcast_id: int) -> Broadcast:
        await self._need(actor_id, P.BROADCAST_SEND)
        b = await self._s.scalar(select(Broadcast).where(Broadcast.id == broadcast_id).with_for_update())
        if b is None:
            raise NotFound(fa="⚠️ پیام همگانی پیدا نشد.")
        if b.status != "sending":
            raise Conflict("not running", fa="⚠️ این پیام همگانی دیگر در حال ارسال نیست.")
        b.status, b.finished_at = "cancelled", datetime.now(timezone.utc)
        await self._s.execute(update(BroadcastRecipient).where(
            BroadcastRecipient.broadcast_id == b.id, BroadcastRecipient.status == "pending"
        ).values(status="skipped"))
        await self._s.flush()
        await audit.record(self._s, actor_id=actor_id, action="broadcast.cancel", target_type="broadcast", target_id=b.id)
        return b

    # ------------------------------------------------------------------ reads
    async def progress(self, actor_id: int, broadcast_id: int) -> Progress:
        await self._need(actor_id, P.BROADCAST_VIEW, P.BROADCAST_SEND)
        b = await self._s.get(Broadcast, broadcast_id)
        if b is None:
            raise NotFound(fa="⚠️ پیام همگانی پیدا نشد.")
        return await self._progress(b)

    async def _progress(self, b: Broadcast) -> Progress:
        rows = dict((await self._s.execute(
            select(BroadcastRecipient.status, func.count()).where(BroadcastRecipient.broadcast_id == b.id)
            .group_by(BroadcastRecipient.status))).all())
        total = sum(rows.values())
        return Progress(b, total, rows.get("pending", 0) + rows.get("sending", 0), rows.get("sent", 0),
                        rows.get("blocked", 0), rows.get("failed", 0))

    async def list_broadcasts(self, actor_id: int, page: int) -> tuple[list[Broadcast], int, int]:
        await self._need(actor_id, P.BROADCAST_VIEW, P.BROADCAST_SEND)
        total = await self._s.scalar(select(func.count()).select_from(Broadcast)) or 0
        pages = max((total + PAGE_SIZE - 1) // PAGE_SIZE, 1)
        page = min(max(page, 1), pages)
        rows = (await self._s.scalars(select(Broadcast).order_by(Broadcast.id.desc())
                                      .limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE))).all()
        return list(rows), page, pages

    async def running(self) -> Broadcast | None:
        return await self._s.scalar(select(Broadcast).where(Broadcast.status == "sending"))

    # ------------------------------------------------------------------ worker primitives (system)
    async def claim_batch(self, broadcast_id: int, size: int) -> list[BroadcastRecipient]:
        """Claim up to `size` deliverable recipients. Users who opted out, were banned or blocked the bot AFTER
        the snapshot are skipped here (checked at send time), so an opt-out is honoured immediately."""
        for _ in range(50):  # skip whole batches of excluded users without returning an empty batch
            rows = (await self._s.scalars(
                select(BroadcastRecipient).where(BroadcastRecipient.broadcast_id == broadcast_id,
                                                 BroadcastRecipient.status == "pending")
                .order_by(BroadcastRecipient.id).limit(size).with_for_update(skip_locked=True))).all()
            if not rows:
                return []
            flags = {tid: (banned, blocked, opt) for tid, banned, blocked, opt in (await self._s.execute(
                select(User.telegram_id, User.is_banned, User.is_blocked_bot, User.broadcast_opt_out)
                .where(User.telegram_id.in_([r.telegram_id for r in rows])))).all()}
            now = datetime.now(timezone.utc)
            claimed = []
            for r in rows:
                f = flags.get(r.telegram_id)
                if f is None or any(f):
                    r.status, r.error = "skipped", "excluded"
                else:
                    r.status, r.claimed_at, r.attempts = "sending", now, r.attempts + 1
                    claimed.append(r)
            await self._s.flush()
            if claimed:
                return claimed
        return []

    async def mark(self, recipient_id: int, status: str, error: str | None = None) -> bool:
        """Record a delivery result. Only a row still in `sending` is touched (a row already failed by
        recover_stale or skipped by cancel keeps its state); a retry is never queued into a finished broadcast."""
        row = await self._s.scalar(select(BroadcastRecipient).where(
            BroadcastRecipient.id == recipient_id, BroadcastRecipient.status == "sending").with_for_update())
        if row is None:
            return False
        if status == "pending" and await self._s.scalar(
                select(Broadcast.status).where(Broadcast.id == row.broadcast_id)) != "sending":
            status = "skipped"
        row.status = status
        row.error = error[:120] if error else None
        await self._s.flush()
        return True

    async def mark_blocked_user(self, telegram_id: int) -> None:
        await self._s.execute(update(User).where(User.telegram_id == telegram_id).values(is_blocked_bot=True))

    async def recover_stale(self) -> int:
        cutoff = datetime.now(timezone.utc) - STALE_AFTER
        res = await self._s.execute(update(BroadcastRecipient).where(
            BroadcastRecipient.status == "sending", BroadcastRecipient.claimed_at < cutoff
        ).values(status="failed", error="interrupted"))
        return res.rowcount or 0

    async def finish_if_done(self, broadcast_id: int) -> Progress | None:
        b = await self._s.scalar(select(Broadcast).where(Broadcast.id == broadcast_id).with_for_update())
        if b is None or b.status != "sending":
            return None
        p = await self._progress(b)
        if p.pending:
            return None
        b.status, b.finished_at = "done", datetime.now(timezone.utc)
        await self._s.flush()
        return p

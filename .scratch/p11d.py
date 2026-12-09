p = "app/services/broadcast.py"
s = open(p, encoding="utf-8").read()

# 1) claim_batch re-checks the user's flags at send time and skips excluded users
a = s.index("    async def claim_batch")
b = s.index("    async def mark(")
new_claim = '''    async def claim_batch(self, broadcast_id: int, size: int) -> list[BroadcastRecipient]:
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

'''
s = s[:a] + new_claim + s[b:]

# 2) mark() only touches rows still being sent and never re-queues into a finished broadcast
a = s.index("    async def mark(")
b = s.index("    async def mark_blocked_user")
new_mark = '''    async def mark(self, recipient_id: int, status: str, error: str | None = None) -> bool:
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

'''
s = s[:a] + new_mark + s[b:]
open(p, "w", encoding="utf-8").write(s)

p = "app/services/broadcast_worker.py"
s = open(p, encoding="utf-8").read()
s = s.replace('''async def pump_once(factory: async_sessionmaker[AsyncSession], bot: Bot, *, rate: float = RATE_PER_SEC,
                    sleep=asyncio.sleep) -> Progress | None:
    """Send one batch of the running broadcast. Returns the final progress when it just finished."""''',
'''async def pump_once(factory: async_sessionmaker[AsyncSession], bot: Bot, *, rate: float = RATE_PER_SEC,
                    sleep=asyncio.sleep) -> Progress | None:
    """Send one batch of the running broadcast. Returns the final progress when it just finished."""
    return (await pump_cycle(factory, bot, rate=rate, sleep=sleep))[0]


async def pump_cycle(factory: async_sessionmaker[AsyncSession], bot: Bot, *, rate: float = RATE_PER_SEC,
                     sleep=asyncio.sleep) -> tuple[Progress | None, bool]:
    """Like pump_once, but also says whether any message was actually attempted (so the caller can idle)."""''')
# make the body of pump_cycle return tuples
body_start = s.index("    \"\"\"Like pump_once")
body_end = s.index("def summary_text")
body = s[body_start:body_end]
body = body.replace("            return None\n        svc = BroadcastService", "            return None, False\n        svc = BroadcastService")
body = body.replace("        if b is None:\n            await s.commit()\n            return None\n", "        if b is None:\n            await s.commit()\n            return None, False\n")
body = body.replace("            await s.commit()\n            return final\n", "            await s.commit()\n            return final, False\n")
body = body.replace("    return final\n\n\n", "    return final, True\n\n\n")
body = body.replace("        if not got:\n            return None\n", "        if not got:\n            return None, False\n")
s = s[:body_start] + body + s[body_end:]

old_loop = s[s.index("async def run_forever"):]
new_loop = '''async def run_forever(factory: async_sessionmaker[AsyncSession], bot: Bot, idle: float = 3.0) -> None:
    from app.utils.notify import safe_send
    while True:
        try:
            final, worked = await pump_cycle(factory, bot)
            if final is not None:
                await safe_send(bot, final.broadcast.created_by, summary_text(final))
            if not worked:  # nothing was sent: no broadcast, another process holds the lock, or stale claims wait
                await asyncio.sleep(idle)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            logger.exception("broadcast worker error")
            await asyncio.sleep(idle)
'''
s = s.replace(old_loop, new_loop)
open(p, "w", encoding="utf-8").write(s)

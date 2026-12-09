# Phase 11 — Broadcast (mass messages)

Permissions: BROADCAST_VIEW (list/progress), BROADCAST_SEND (create, test, start, cancel). The service re-checks them.

Flow: new -> audience (all | buyers) -> text -> optional photo -> preview (audience count + test message to yourself) -> start.

## Safety rules
* One running broadcast at a time (partial unique index on `status = 'sending'` + advisory lock 70074 at creation).
* Recipients are SNAPSHOTTED when the broadcast starts (INSERT..SELECT): not banned, not blocked, not opted out.
* At-most-once delivery: a recipient is claimed (`sending`) in a committed transaction BEFORE the Telegram call and
  updated afterwards. A crash can lose one message but never duplicates; stale `sending` rows become `failed`.
* Rate ~20 msg/s; `TelegramRetryAfter` is honoured (same recipient retried, max 3); Forbidden marks the user
  `is_blocked_bot` (excluded from later broadcasts, cleared when the user writes again).
* Text is stored plain and HTML-escaped when sent (staff cannot inject markup). Caption <= 1000, text <= 3500.
* Every message carries a "stop promotional messages" button (`users.broadcast_opt_out`); /subscribe turns it back on.
  Order and payment notifications are transactional and never affected.
* Cancel stops pending recipients (an already claimed batch is still sent). Completion notifies the creator.
* Audit: `broadcast.create`, `broadcast.cancel`. Counters are computed from recipient rows (no drifting counters).
* Several worker processes are safe (SKIP LOCKED claims distinct recipients); the rate limit is per process.

## Review fixes
* Opt-out / ban / bot-block are re-checked when a recipient is claimed (an opt-out made after the snapshot is honoured at once; the row becomes `skipped`).
* `mark()` only touches rows still `sending`; a retry is never re-queued into a cancelled/finished broadcast.
* The worker sleeps whenever it sent nothing (no broadcast, lock held by another process, stale claims waiting for `recover_stale`), so it never spins on the database.

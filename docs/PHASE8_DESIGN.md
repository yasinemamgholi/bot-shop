# Phase 8 — Orders admin, payment review, expiry (IMPLEMENTED)

Decisions: rejected receipt = fresh 24h window + new pending payment; notifications only inside the bot chat.
Code: `services/order_admin.py` (state machine `TRANSITIONS` in models), `services/expiry_worker.py` (advisory lock 70073, every 60 s),
`handlers/admin/orders.py`, `views/staff_orders.py`, `utils/notify.py` (sent after commit via `after_commit`), migration 0010.
Stock: reserved at order time; on `shipped` both stock and reserved drop; cancel/expire release reserved once.
Approved-then-cancelled orders keep payment `approved` (refund is a manual step).


## Scope
1. **Payment review (PAYMENT_VERIFY)**: queue of `awaiting_review` orders; view order + receipt photo;
   approve → payment `approved`, order `paid`; reject (with reason) → payment `rejected`, order back to
   `pending_payment` with a fresh expiry so the customer can resend a receipt (new `pending` payment row).
2. **Notifications**: new receipt → every admin holding PAYMENT_VERIFY (+ owner); customer is told the
   result (approved / rejected + reason). Failures to deliver never roll back the decision.
3. **Order status management (ORDER_MANAGE)**: paid → processing → shipped (tracking code) → delivered;
   admin cancel (any pre-shipped state) releases the reservation exactly once.
4. **Stock finalisation**: on approval nothing changes; on `shipped` stock and reserved are both decremented
   by qty (guarded UPDATE), cancel after approval releases `reserved` only.
5. **Expiry worker**: periodic task (asyncio, advisory-lock guarded so only one instance runs) cancels
   `pending_payment` orders past `expires_at`, releases reservations, notifies customer. Uses `ix_orders_pending_expiry`.
6. All transitions go through ONE state machine in `OrderService` (allowed-transition table), each writes
   `order_events` + `audit_log`, takes the order row lock first, and is idempotent (double tap = no-op error message).

## Concurrency
Lock order stays: order FOR UPDATE → payment FOR UPDATE → variants FOR UPDATE (ascending id).
Approve vs customer-cancel vs expiry race: the order row lock + status guard lets exactly one win.

## Migration 0010
`orders.tracking_code`, `payments.reviewed_*` already exist; add `orders.shipped_at/delivered_at/paid_at`, index for review queue.

## Tests
State-machine table tests, race tests (approve vs expiry, double approve), permission tests,
worker test (releases exactly once), notification-failure test, handler flow tests.

## Needs your decision
- Rejected receipt: customer gets a new 24h window (proposed) or order is cancelled?
- Notify via the same bot chat only (proposed), or also a staff group?

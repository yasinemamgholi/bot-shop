# Audit log browser and store settings (Phase 14)

Code: `app/services/audit_view.py`, `app/services/store_settings.py`, `app/bot/middlewares/store.py`,
`app/bot/handlers/admin/store.py`, `app/bot/views/staff_store.py`. Tests: `tests/test_store_audit.py`.
Migration `0013` adds `store_settings`.

## Audit log (`AUDIT_LOG_VIEW`, read only)
Panel button **🧾 لاگ ممیزی**: newest first, 8 per page, local store time. Filter by category (catalog, orders and
payments, coupons, admins and roles, broadcast, data import/export, settings) and by actor (button on a record).
A record shows who, when, action, target and the old / new / meta JSON. Values under keys containing `card`,
`token`, `secret`, `password` are masked to the last 4 characters, in the screens and in the Excel export alike.
**📥 خروجی Excel لاگ** needs `REPORT_EXPORT` too (same lock, cooldown, 50 000-row cap as other exports; newest kept).
The table stays append-only (DB triggers); nothing in this phase writes to it except new `settings.*` rows.

## Store settings (`STORE_SETTINGS`)
Stored in `store_settings` (key/value); a missing row means the env default, so "reset" deletes the row. Read once
per update by `StoreConfigMiddleware` (exposed to handlers as `store`, `cart_policy`, `order_cfg`), so a change
applies to the next customer action on every process. Every write is validated, upserted and audited with old/new.

| Key | Meaning | Range |
|---|---|---|
| closed (button) | store refuses NEW orders, browsing/cart still work | on/off |
| closed_message | text shown when closed | ≤ 300 |
| store_name | used in the default welcome | ≤ 60 |
| welcome_text | after /start, `{name}` = user's first name | ≤ 500 |
| support_text / help_text | the support and help screens | ≤ 1000 / 1500 |
| payment_timeout_minutes | unpaid order expiry | 5–1440 |
| cart_max_lines / cart_max_quantity | cart limits | 1–20 / 1–1000 |
| max_open_orders | unpaid/in-review orders per user | 1–20 |

Admin-written texts are HTML-escaped before they reach customers. Closed mode is enforced twice: when checkout
starts, and inside `OrderService.create_from_cart` (an already created order replays normally on a duplicate tap).
Infrastructure values (token, owner, database, redis, timezone, `max_admins`) are env-only by design.

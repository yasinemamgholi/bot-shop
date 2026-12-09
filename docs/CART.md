# Phase 5 — Persistent cart

Status: design for review. Code in `app/db/models/cart.py`, `app/services/cart.py`,
`app/bot/handlers/cart.py`, `app/bot/views/cart.py`.

## 1. Principles

| # | Principle | Consequence |
|---|---|---|
| 1 | The cart lives in PostgreSQL; FSM/Redis never holds cart data | A restart, a deleted message or a Redis flush loses nothing |
| 2 | **A cart never reserves stock.** Reservation happens inside order creation (Phase 7) | Abandoned carts cannot lock inventory; no cleanup worker needed |
| 3 | The cart always shows **live** price and stock; `unit_price_seen` only detects changes | A price change can never be silently charged — the customer must accept it |
| 4 | Every cart button is **idempotent**: it carries the *target* quantity, not "+1" | Double taps, Telegram retries and stale messages cannot over-add |
| 5 | One lock order everywhere: **cart → products (FOR SHARE, ascending id) → variants (FOR UPDATE, ascending id)** | Checkout and every admin edit (price, stock, variant) follow it, so there are no deadlocks and an admin price change/archive waits for an order in progress |
| 6 | Visibility is one function (`visibility_condition`) shared with browsing | A product the customer cannot see can never be bought |
| 7 | Limits are policy (settings), safety nets are constraints (DB) | Raising "max 10 per line" is a config change; DB ceiling is 1000 |

## 2. Schema (migration 0006)

```
carts        id PK · user_id UNIQUE FK users(id) ON DELETE CASCADE · revision INT >= 0 · created/updated_at
cart_items   id PK · cart_id FK carts ON DELETE CASCADE · variant_id FK product_variants ON DELETE CASCADE
             quantity INT CHECK 1..1000 · unit_price_seen BIGINT CHECK > 0 · created/updated_at
             UNIQUE (cart_id, variant_id)   INDEX (variant_id)
```

* One cart per user (unique `user_id`) — created lazily with `INSERT … ON CONFLICT DO NOTHING`,
  so two simultaneous first taps cannot create two carts.
* `UNIQUE (cart_id, variant_id)` — the same variant can never appear on two lines.
* `revision` is bumped by every real change. Checkout stores the revision the customer confirmed;
  order creation refuses to proceed if it differs (compare-and-swap), so a cart changed in another
  chat window cannot be ordered unseen.
* Money: integer toman only. The cart stores no totals — they are always recomputed.

## 3. Atomicity and concurrency

| Scenario | Protection |
|---|---|
| Double tap / duplicated callback | Target-quantity buttons (idempotent) + per-user FSM event lock (Redis isolation) |
| Two devices change the same cart | `SELECT … FOR UPDATE` on the cart row serialises them; the second sees the first's result |
| Add the same variant twice at once | Unique constraint + cart lock |
| Variant deactivated/hidden/archived while in cart | Line shows "unavailable"; blocks checkout; one tap removes it |
| Last unit bought by someone else | Line shows "only N left" / "out of stock"; ➕ disabled; auto-fix clamps it |
| Price changed by an admin | Line shows old → new price; checkout needs one explicit "accept new prices" tap |
| Stock/price edited by admin during checkout | Checkout holds products FOR SHARE and variants FOR UPDATE; the admin edit waits (tested) |
| "Accept new prices" / "Continue" tapped on a stale screen | Both buttons carry the cart revision they were rendered from; a mismatch is refused |
| Forged variant id on another product's page | Ignored: the variant must belong to the opened product |
| Deleted variant row (maintenance) | FK `ON DELETE CASCADE` removes the line; no dangling reference |
| Tampered callback (huge ids/quantities) | Pydantic bounds on parsing; service re-validates; DB CHECK is the last line |
| Cart of another user | Impossible: every query is scoped by the caller's own `user_id`; callbacks carry no cart/user id |

### Order-creation protocol (contract for Phase 7, already implemented as `lock_for_checkout`)

```
BEGIN (one update = one transaction)
  1. lock cart row FOR UPDATE; if revision != the confirmed one -> Conflict("cart changed")
  2. lock the products FOR SHARE (ORDER BY id), then the variants FOR UPDATE (ORDER BY id)
  3. re-validate: visible, quantity <= stock - reserved, no unaccepted price change
  4. (Phase 7) UPDATE variants SET reserved = reserved + qty        -- CHECK reserved <= stock is the oversell guard
  5. (Phase 7) INSERT order + order_items WITH PRICE/NAME SNAPSHOTS; DELETE cart_items; bump revision
COMMIT   (any failure rolls everything back: no half orders, no leaked reservations)
```

Duplicate order prevention (Phase 7) will add a unique idempotency key per checkout attempt.

## 4. Service API (`CartService`)

Read: `view(user_id)`, `quantities(user_id, variant_ids)`.
Write (each returns the new `CartView`): `ensure_in_cart`, `set_quantity` (0 removes), `remove`,
`clear`, `accept_prices`, `fix_problems`. Checkout seam: `lock_for_checkout`.

`CartView` exposes `lines`, `subtotal`, `total_quantity`, `has_problems`, `has_price_changes`,
`can_checkout`. Phase 10 (coupons) adds a discount stage that consumes `subtotal`; the cart itself
does not change.

## 5. Customer UX

* `🛒 سبد خرید` button, `/cart`, and the product page all open the **same single editable message**.
* Product page: "🛒 افزودن به سبد" → after tapping it becomes "✅ در سبد (N) · مشاهده سبد".
* Each line: name · model, `qty × price = total`, and `➖ qty ➕ 🗑`. Problems are explained inline
  ("🔴 ناموجود", "🟡 فقط ۲ عدد", "💱 قیمت تغییر کرد: A ← B").
* Footer: total quantity, payable amount, `✅ ادامه خرید`, `🧹 اصلاح خودکار` (only when needed),
  `🗑 خالی کردن سبد` (asks confirmation), `🛍 ادامه خرید`.
* `✅ ادامه` re-validates and, until Phase 6, tells the customer checkout is coming.

## 6. Extension points

* New line kinds / bundles: add columns to `cart_items`; `CartLine` is a dataclass built in one place.
* Coupons / shipping fees: computed *after* `CartView.subtotal`, never stored in the cart.
* Limits: `CART_MAX_LINES`, `CART_MAX_QUANTITY` in `.env.example`.
* Notifications ("back in stock"): `ix_cart_items_variant_id` already answers "who holds this variant".

## 7. Out of scope (later phases)

Address/shipping (6), order + reservation + idempotency key (7), reservation expiry worker (8),
coupons (10).

# Phase 7 — Orders, stock reservation, manual payment, receipts

## Flow
cart → shipping → address → summary → **confirm** → `OrderService.create_from_cart` (ONE transaction)
→ order `pending_payment` + payment `pending` (card snapshot) → customer pays card-to-card →
sends receipt → payment `submitted`, order `awaiting_review` → (Phase 8) admin approves/rejects.
A receipt is **never** "paid". Approval is a separate permission-checked action (PAYMENT_VERIFY, Phase 8).

## Tables (migration 0008)
| table | purpose |
|---|---|
| `orders` | totals, status, `idempotency_key` (= cart revision, unique per user), shipping + address **snapshot**, `expires_at`, human `number` from `order_number_seq` (starts 100001) |
| `order_items` | variant, name/title/sku/unit_price/quantity **snapshot** |
| `payments` | method (`card_to_card`; gateway-ready), amount, status, card snapshot (JSONB), receipt ids |
| `order_events` | append-only status history |
| `payment_accounts` | cards the owner receives money on (owner managed, STORE_SETTINGS) |

DB guards: `reserved <= stock`; `total = subtotal + shipping_fee`; status CHECKs; payment
`submitted/approved` requires a receipt; partial unique index = one open payment per order and
one use per `receipt_file_unique_id` (screenshot cannot back two orders).

## Atomicity protocol (order creation)
Lock order (global): cart FOR UPDATE → products FOR SHARE → variants FOR UPDATE (ascending id) → shipping method FOR SHARE.
1. lock cart; if an order with this `(user, revision)` exists → return it (**double tap = same order**)
2. open-order limit (`MAX_OPEN_ORDERS`)
3. `CheckoutService.quote(lock=True)` re-validates cart, prices, stock, method, address ownership
4. insert order/items/payment, `UPDATE variants SET reserved = reserved + qty WHERE stock-reserved >= qty` (0 rows → Conflict)
5. delete cart items, bump cart revision. Any error rolls back all of it.

## Cancellation / release
Customer may cancel only while `pending_payment` with no receipt; reservation is released once
(status guard + row lock). After a receipt only an admin can cancel (Phase 8).

## Extension points
`Payment.method` + `instructions` allow gateways; `OrderStatus`/`order_events` allow new states;
expiry worker (Phase 8) uses partial index `ix_orders_pending_expiry`.

## Left for Phase 8
Admin review UI (approve/reject, notification to PAYMENT_VERIFY holders), expiry worker that
cancels expired `pending_payment` orders and releases reservations, order status changes.

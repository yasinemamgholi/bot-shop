# Phase 6 — Checkout preparation: shipping methods, addresses, summary

Status: implemented. Nothing here creates an order (Phase 7); it prepares and validates the choices
and shows the exact amounts the order will snapshot.

## Flow

`سبد خرید → ✅ ادامه` → **روش ارسال** → **آدرس** (skipped for in-store pickup) → **مرور نهایی** → `تأیید` → (Phase 7: order + payment)

* FSM `co` holds only the CHOICES (method id, address id, cart revision). Every step re-validates
  in PostgreSQL: the method is active, the address belongs to the caller, the cart revision is unchanged.
* Steps on a stale or restarted conversation show a "⌛️ منقضی شده" screen with a way back to the cart.

## Shipping methods (owner-managed)

Table `shipping_methods`: name (unique, case-insensitive), icon, description, `fee` (toman, 0 = free),
`free_above` (optional threshold), `requires_address` (false = in-store pickup), `is_active`, `sort_order`.
Migration 0007 seeds **Post (60,000)** and **Tipax (90,000)**; the owner changes everything in Telegram:

`/admin → 🚚 روش‌های ارسال` : add a method (Mahex, pickup, courier...), change name / fee / emoji /
description / free-shipping threshold, toggle "needs address", hide (e.g. stop offering Tipax) or delete.
Permission `STORE_SETTINGS`, re-checked in the service, audited (`shipping.*`).
Guards: at least one method must stay active; max 12 methods; names are unique; fee ≤ 100M toman.

## Addresses

Table `user_addresses` (max 5 per user, one default enforced by a partial unique index, phone and postal
code format enforced by CHECK constraints). Phone accepts `09…`, `+98…`, Persian digits; postal code is
10 digits. Address changes of one user are serialised with a row lock on the user (limit + default switch
cannot race). Another user's address id behaves like "not found".

## Quote (the contract with Phase 7)

`CheckoutService.quote(user_id, method_id, address_id, expected_revision, lock=True)` takes the global
lock order **cart → products (FOR SHARE) → variants (FOR UPDATE) → shipping method (FOR SHARE)**,
re-validates everything and returns subtotal, shipping fee and total. Phase 7 calls it as the first
statement of the order transaction and snapshots these exact numbers (plus the address text and the
method name/fee) into the order, so later edits of methods, addresses or prices never change history.

## Product photos: native slideshow

Products with 2+ photos are sent as a Telegram **rich message** with a native swipeable `<tg-slideshow>`
(Bot API 10.2+, no Premium needed — verified live). It is edited in place like every other screen. If
Telegram refuses it the bot degrades to a normal photo (single photo products always use a normal photo).
Demo photos: `python -m scripts.seed_images` (Wikimedia Commons, credits in the script).

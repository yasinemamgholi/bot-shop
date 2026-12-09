p="docs/DEVELOPMENT_ROADMAP.md"
s=open(p,encoding="utf-8").read()
s=s.replace("| 10 | Coupons | |","| 10 | Coupons | implemented (333 tests pass); live Telegram run pending (network) — see docs/COUPONS.md |")
open(p,"w",encoding="utf-8").write(s)
open("docs/COUPONS.md","w",encoding="utf-8").write("""# Phase 10 — Coupons

Tables (migration 0011): `coupons` (code unique/upper-case, kind percent|fixed, value, optional cap, minimum, total limit,
per-user limit, expiry, active), `coupon_redemptions` (one per order, `released_at` when the order is cancelled/expired),
`orders.discount/coupon_id/coupon_code` (snapshot) and CHECK `total = subtotal + shipping_fee - discount`, `discount < subtotal`.

Rules: discount applies to goods only (shipping excluded; shipping fee is computed on the pre-discount subtotal); goods can never
become free (>= 1 toman remains); percent coupons may have a cap.
Atomicity: the coupon row is locked FOR UPDATE inside the order-creation transaction (last in the lock order), usage counts
are re-checked under that lock and the redemption row is inserted in the same transaction, so the last use cannot be won twice.
The summary screen validates without locking (preview); the authoritative check is at order creation.
Release: customer cancel, staff cancel and the expiry worker call `release_coupon` (idempotent).
Staff: `/admin` -> کدهای تخفیف (COUPON_VIEW to see, COUPON_MANAGE to create/toggle/delete); used coupons cannot be deleted, only deactivated.
Customer: checkout summary -> «کد تخفیف دارم».
""")

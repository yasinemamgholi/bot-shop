# Admin catalog management (Phase 4)

Entry: `/admin` (staff only; customers get no reply). All screens edit one message in place.

| Area | Permission | Notes |
|---|---|---|
| List / search / filter by category | PRODUCT_VIEW (or any catalog permission) | search by name or SKU, 6 per page |
| Create product (wizard) | PRODUCT_CREATE | category, name, description, price, variants, photos, preview; written in one transaction; publish or save as hidden draft |
| **Change price** | PRODUCT_EDIT | base price or per-variant price (write `0` to follow the base price); confirmation screen with before/after and a warning for changes of 5x or more; audited as `product.price` / `variant.price`; past orders keep their own price snapshot |
| Edit name / description, flags, move category, images, add variant | PRODUCT_EDIT | |
| Delete | PRODUCT_DELETE | soft delete (archive), confirmation, restorable; restored products stay hidden until re-enabled |
| Stock add / remove / set / threshold, variant toggle | INVENTORY_MANAGE | atomic UPDATE guarded by CHECK constraints (never negative, never below reserved) |
| Categories (create, rename, hide, delete empty) | CATEGORY_MANAGE | max depth 3, unique name per parent, products only in leaf categories |
| Low stock | PRODUCT_VIEW / INVENTORY_MANAGE | |

Security: handlers gate on permissions for UX, and `AdminCatalogService` re-checks them against the
database for every write. Router filters keep customers (and forged callbacks) out silently.
`DomainError`s are shown as Persian alerts by `handlers/admin/errors.py`; the transaction is rolled back first.

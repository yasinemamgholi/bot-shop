# Import / Export (Phase 13)

Panel button: **💾 ورود و خروج داده** (shown only when the role can use at least one export or import).
Code: `app/services/exports.py`, `app/services/admin/imports.py`, `app/utils/xlsx.py`,
`app/bot/handlers/admin/data_io.py`, `app/bot/views/staff_io.py`. Tests: `tests/test_import_export.py`.

## Exports (Excel, sent into the bot chat)

Every export needs `REPORT_EXPORT` **plus** the permission to see that data. Both are re-checked in `ExportService`.

| Export | Extra permission | Sheets |
|---|---|---|
| کاتالوگ و موجودی | `PRODUCT_VIEW` | categories (path, product count) · products · models/stock (reserved, available, units and revenue sold) |
| مشتریان و خریداران | `USER_VIEW` | all customers (orders placed, purchases, total spent, average, items bought, first/last purchase, flags) · top buyers ranked by total purchase · saved addresses |
| کدهای تخفیف | `COUPON_VIEW` | coupons with active uses and total discount · every use |
| پرداخت‌ها | `PAYMENT_VIEW` | every payment with order status and reviewer |

The sales report workbook (Phase 12, `docs/REPORTS.md`) is unchanged.

Definitions: a *purchase* is an order that is paid, processing, shipped or delivered (same as the sales report).
*Total purchase* = sum of order totals (goods + shipping − discount). Cancelled, expired and unpaid orders are
counted only under "orders placed".

Safety: one export at a time per admin (advisory lock 70076) and a 15 s cooldown shared with the sales report
export; at most 50 000 rows per sheet (the caption warns when truncated); every string cell is written as text so a
value like `=HYPERLINK(...)` can never become a formula; each export is audited (`data.export`).

## Imports (`IMPORT_MANAGE` + the permission of the underlying action)

| Import | Also needs | Columns (English or Persian header) |
|---|---|---|
| دسته‌بندی‌های جدید | `CATEGORY_MANAGE` | `name`*, `parent_path`, `icon`, `is_active` |
| محصولات جدید | `PRODUCT_CREATE`, `PRODUCT_EDIT` | `category_path`*, `name`*, `base_price`*, `sku`*, `stock`, `description`, `variant_title`, `variant_price`, `low_stock_threshold`, `is_active`, `is_featured`, `is_bestseller` |
| به‌روزرسانی موجودی | `INVENTORY_MANAGE` | `sku`*, `adjustment` (+5 / -3) **or** `stock` (absolute), `reason` |
| به‌روزرسانی قیمت | `PRODUCT_EDIT` | `sku`*, `price`* |

Each import type has a **template** button (empty data sheet + a guide sheet; an untouched template is rejected as
"no data"). Category/product paths use `>`; products go into leaf categories only. Several rows with the same
category and name are the models of one product (each needs `variant_title`; base price must agree). Prices: for a
single-model product the base price changes, for a multi-model product that model's own price changes (a price equal
to the base price clears the override). Stock changes use the same guarded UPDATE as manual adjustments, so stock can
never go negative or below units reserved by unpaid orders. Images and variant attributes are not imported.

### Flow
1. Pick an import → send an `.xlsx` (≤ 2 MB, ≤ 1000 data rows).
2. **Preview**: the real logic runs inside a SAVEPOINT that is always rolled back. The screen lists every row error
   with its Excel row number (first 12), or a summary with samples and warnings (a price change over 50 % is
   flagged, not blocked).
3. **Confirm**: the state is left first (a second tap does nothing), the file is downloaded again, its SHA-256 must
   equal the previewed one, then everything is applied in ONE transaction. Any row error → nothing is written.
4. Audit rows: per-row (`product.create`, `inventory.adjust`, `variant.price`, …) plus `import.<kind>` with the file
   hash and counts.

### Guards
* One import at a time store-wide (advisory lock 70077).
* A stock file cannot be applied twice (its hash is in the audit log); the other kinds are idempotent by design
  (existing categories are skipped, existing SKUs are rejected, equal prices are "unchanged").
* File parsing: zip size/member limits, `defusedxml` installed (openpyxl then parses XML safely), read-only mode,
  formula cells rejected, unknown columns reported, duplicate columns rejected.

## Known limits
* Importing new models for an existing product, images and variant attributes are out of scope.
* The row cap (1000 per file) and the 2 MB limit are fixed constants in `imports.py` / `xlsx.py`.

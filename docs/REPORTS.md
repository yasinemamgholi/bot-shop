# Phase 12 — Dashboard, reports, Excel export

Permissions: DASHBOARD_VIEW (dashboard), REPORT_VIEW (report screen), REPORT_EXPORT (xlsx). Each action is re-checked in `ReportService`.

## Definitions
* **Sale** = order with status paid / processing / shipped / delivered. Time basis is `paid_at` in the store timezone
  (`STORE_TIMEZONE`). Cancelled / expired orders are never sales (refunds are manual).
* Revenue = sum(total) = goods + shipping − discount. Per-product revenue = unit price × quantity (before the order-level coupon).
* "Created orders" are counted by `created_at` and status. Periods: today, 7d, 30d, all — calendar days from store-local midnight.

## Behaviour
* All numbers are SQL aggregates; zero-sale days are filled in the daily list.
* Export: workbook sheets خلاصه / روزانه / محصولات / اقلام فروش / سفارش‌ها (RTL, `#,##0`), built in a worker thread.
  Capped at 20 000 orders / 50 000 item rows; truncation is announced in the summary sheet and the caption.
* Text cells are forced to string type, so values like `=HYPERLINK(...)` never become formulas.
* Rate limit: one export per 15 s per actor (checked from audit rows); every export is audited (`report.export`).
* The document is still sent if the callback answer has expired (found by the live run).

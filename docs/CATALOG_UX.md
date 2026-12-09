# Catalog and UX (Phase 3)

## Customer journey

```
🛍️ Shop home ─► Category ─► (Sub-category) ─► Product list ─► Product detail
      │                                              ▲               │
      ├─ ⭐ Featured ───────────────────────────────┤               ├─ variant select
      ├─ 🔥 Bestsellers ────────────────────────────┤               └─ image gallery
      └─ 🔎 Search (FSM) ───────────────────────────┘
```

Every screen ends with the same navigation: **‹ بازگشت** (to the exact previous screen, same page) and **🏠 صفحه اصلی فروشگاه**.

## Screens

| Screen | Message | Keyboard | Behaviour |
|---|---|---|---|
| Shop home | text | one button per root category, ⭐/🔥 shortcuts (only if they have products), 🔎 | sent on 🛍️ tap; edited on navigation |
| Sub-categories | text | children, "all products here", back, home | edited |
| Product list | text | one button per product, pager `‹ قبلی · ۲/۵ · بعدی ›`, back, search, home | edited; 5 per page |
| Product detail | text, or photo + caption when images exist | variant buttons (✅ selected, ⛔ out of stock), gallery arrows, add-to-cart, back-to-list, home | edited in place; text↔photo switch sends a replacement and deletes the old message |
| Search prompt / results | text | results use the list layout, pager uses `SearchCb` | the typed query stays as a user message; results are a new message |

## Visual language

- Bold title, thin separator `┄┄┄`, breadcrumb `📍 پوشاک ‹ کفش`.
- Prices: Persian digits, `٬` grouping, "تومان". Multi-variant products show "از X تومان".
- Stock is a state, not a number: 🟢 موجود · 🟡 فقط N عدد باقی مانده · 🔴 ناموجود. Out-of-stock products stay visible but cannot be bought.
- Badges: ⭐ featured, 🔥 bestseller. Featured products sort first, then newest.

## Rules

- **Visibility (single rule, used by lists, search and detail):** product active, not archived, has an active variant, and its category and all ancestors are active. A forged callback for a hidden product shows "no longer available".
- **Search:** Arabic/Persian letter variants (ي/ی, ك/ک), Persian/Arabic/Latin digits and ZWNJ are normalized on both the query and the database column. Matches name, description and SKU. Up to 5 words, all must match. LIKE wildcards in the query are escaped. 2 to 50 characters.
- **Callbacks:** `CallbackData` factories only (`nv`, `ct`, `ls`, `pr`, `se`), each payload under 64 bytes (tested at maximum field values). Ids are bounded to PostgreSQL INTEGER range, so forged or overflowing values fail to parse and never reach the database. Every callback is answered exactly once by `show()`; an expired query id is tolerated and never masks the real result.
- **Length limits:** photo captions are capped at 1024 characters and text screens at 4096. Fixed lines (title, breadcrumb, price, stock) always fit; the description gets the remaining room, measured after HTML escaping. All user-controlled names are HTML-escaped and truncated.
- **Message lifecycle:** `app/utils/message_manager.show()` edits in place; "message is not modified" is ignored; deleted or uneditable messages are replaced; only the known recoverable Telegram errors are handled, anything else propagates.
- **Search state:** the raw query is kept in FSM data (callbacks stay tiny); the search *mode* ends after the first valid query so later text is never mistaken for a query. If FSM data is lost (Redis expiry), pagination asks for the query again.

## Not in this phase

Add-to-cart is real since Phase 5 (see docs/CART.md). Product, category and image management is the admin wizard in Phase 4; until then use `python -m scripts.seed_demo` for sample data (development only).

## Data model

`categories` (tree, max depth 3 enforced by the admin service), `products`, `product_variants` (stock, reserved, `CHECK reserved <= stock`, `CHECK stock >= 0`), `product_images` (Telegram `file_id`). Prices are integer tomans. Deleting a category that has products or children is blocked (`RESTRICT`); archive instead.

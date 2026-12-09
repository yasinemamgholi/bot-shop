# Development Roadmap

Each phase ends with tests, a report, and a wait for approval.

| Phase | Scope | Status |
|---|---|---|
| 0 | Repo setup: git, .gitignore, dependencies, docker-compose | done |
| 1 | Infrastructure: settings, logging, DB session, Alembic, Redis FSM, dispatcher, middlewares, /start, user registration | done, awaiting approval (13 tests pass; live polling not yet run) |
| 2 | RBAC and admin core (owner, roles, permissions, audit base) | implemented and reviewed, awaiting approval (54 tests pass) |
| 3 | Catalog: categories, products, variants, images, pagination, search, MessageManager | implemented and reviewed, awaiting approval (141 tests pass) |
| 4 | Admin product/category management, inventory, price change | implemented, implemented and reviewed, awaiting approval (183 tests pass) |
| 5 | Persistent cart | implemented and reviewed, awaiting approval (225 tests pass) |
| 6 | Checkout FSM, addresses, shipping (owner-managed methods), native photo slideshow | implemented and reviewed (findings fixed) |
| 7 | Transactional order creation, manual payment, receipts | implemented and reviewed (292 tests pass) — see docs/ORDERS_PAYMENTS.md |
| 8 | Admin orders/payments, reservation expiry worker | implemented (309 tests + live Telegram smoke pass) — see docs/PHASE8_DESIGN.md; awaiting your review |
| 9 | Admin management UI | implemented (319 tests pass) — see docs/RBAC.md; awaiting your review |
| 10 | Coupons | implemented and reviewed (336 tests pass); live Telegram run passed — see docs/COUPONS.md |
| 11 | Broadcast | implemented and reviewed (356 tests pass); live Telegram run passed — see docs/BROADCAST.md |
| 12 | Analytics and Excel reports | implemented and reviewed (369 tests pass); live Telegram run passed (dashboard, report, xlsx delivered) — see docs/REPORTS.md |
| 13 | Import/Export | implemented and reviewed (411 tests pass); live Telegram run passed (exports delivered, import preview/confirm) — see docs/IMPORT_EXPORT.md |
| 14 | Audit log UI, store settings | |
| 15 | Production readiness | |

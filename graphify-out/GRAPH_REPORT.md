# Graph Report - shop  (2026-12-08)

## Corpus Check
- 189 files · ~93,750 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 6 file(s) not represented in the graph (top: .ini 2, .example 1, (none) 1)

## Summary
- 2262 nodes · 8776 edges · 99 communities (66 shown, 33 thin omitted)
- Extraction: 92% EXTRACTED · 8% INFERRED · 0% AMBIGUOUS · INFERRED: 677 edges (avg confidence: 0.89)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- Admin Management Module — Architecture & Engineering Specification
- handlers/orders.py
- Conflict
- postgres
- SKILL.md
- Settings
- register_or_touch
- RbacService
- handlers/cart.py
- payments.py
- pytest
- prompt.md
- Permission
- Architecture
- CLAUDE.md
- .claude/CLAUDE.md
- DEVELOPMENT_ROADMAP.md
- views/admin.py
- .press
- need_any
- test_import_export.py
- handlers/checkout.py
- test_broadcast.py
- test_shipping_service.py
- xlsx.py
- AdminCatalogService
- get_settings
- staff_io.py
- staff_admin.py
- admin/orders.py
- sqlalchemy
- CatalogService
- views/catalog.py
- test_orders.py
- fa_num
- conftest.py
- InvalidInput
- views/checkout.py
- handlers/catalog.py
- Phase 6 — Checkout preparation: shipping methods, addresses, summary
- setup_order
- test_catalog_views.py
- aiogram_types
- states/admin.py
- models/__init__.py
- test_admin_middleware.py
- expiry_worker.py
- admin/coupons.py
- services/reports.py
- env.py
- Phase 7 — Orders, stock reservation, manual payment, receipts
- wizard.py
- Phase 5 — Persistent cart
- Phase 8 — Orders admin, payment review, expiry (IMPLEMENTED)
- test_rbac_review_fixes.py
- products.py
- broadcast_optout.py
- ImportService
- services/catalog.py
- live_smoke.py
- CartPolicy
- ._products
- InvalidInput
- show
- states/checkout.py
- product_list
- AdmShip
- ProductVariant
- t_rob.py
- RBAC and Admin Core (Phase 2)
- open_list
- .list_roles
- on_domain_error

## God Nodes (most connected - your core abstractions)
1. `RbacService` - 199 edges
2. `show()` - 185 edges
3. `Screen` - 134 edges
4. `InvalidInput` - 95 edges
5. `fa_num()` - 95 edges
6. `need_any()` - 92 edges
7. `AdminCatalogService` - 72 edges
8. `Conflict` - 69 edges
9. `esc()` - 67 edges
10. `Permission` - 62 edges

## Surprising Connections (you probably didn't know these)
- `Screens` --references--> `SearchCb`  [INFERRED]
  docs/CATALOG_UX.md → app/bot/callbacks.py
- `Audit log` --references--> `remove()`  [INFERRED]
  docs/RBAC.md → app/bot/handlers/admin/staff.py
- `Scope` --references--> `OrderService`  [INFERRED]
  docs/PHASE8_DESIGN.md → app/services/orders.py
- `Extension points` --references--> `OrderStatus`  [INFERRED]
  docs/ORDERS_PAYMENTS.md → app/db/models/order.py
- `1. Principles` --references--> `visibility_condition()`  [INFERRED]
  docs/CART.md → app/services/catalog.py

## Import Cycles
- None detected.

## Communities (99 total, 33 thin omitted)

### Community 0 - "Admin Management Module — Architecture & Engineering Specification"
Cohesion: 0.04
Nodes (46): 10. ANALYTICS AND DASHBOARD, 11. IMPORT / EXPORT, 12. AUDIT LOGGING, 13. UX RULES, 14. DATABASE ARCHITECTURE, 15. SECURITY, 16. TESTING, 17. DOCUMENTATION (+38 more)

### Community 1 - "handlers/orders.py"
Cohesion: 0.20
Nodes (20): OrdCb, _accept(), ask_cancel(), ask_receipt(), _card(), do_cancel(), got_document(), got_photo() (+12 more)

### Community 2 - "Conflict"
Cohesion: 0.13
Nodes (7): view_text(), DomainError, LimitReached, NotFound, PermissionDenied, Permission, _Rollback

### Community 3 - "postgres"
Cohesion: 0.08
Nodes (27): POSTGRES_DB, POSTGRES_PASSWORD, POSTGRES_USER, interval, retries, test, timeout, container_name (+19 more)

### Community 4 - "SKILL.md"
Cohesion: 0.05
Nodes (43): 10. PAYMENT ARCHITECTURE, 11. ADMIN PANEL, 12. PROPOSED PROJECT STRUCTURE, 13. ERROR HANDLING AND RELIABILITY, 14. TESTING STRATEGY, 15. PROJECT DOCUMENTATION, 16. IMPLEMENTATION PHASES, 17. INTERACTION PROTOCOL WITH THE USER (+35 more)

### Community 5 - "Settings"
Cohesion: 0.17
Nodes (9): Settings, _keys(), test_committed_example_holds_no_secrets(), test_env_files_share_no_variables(), test_settings_reads_both_files_in_order(), test_invalid_owner_rejected(), test_missing_owner_fails(), test_settings_load_from_aliases_and_defaults() (+1 more)

### Community 6 - "register_or_touch"
Cohesion: 0.15
Nodes (15): UserMiddleware, register_or_touch(), TelegramProfile, test_middleware_drops_banned_users(), test_middleware_ignores_bots(), test_middleware_passes_through_without_user(), test_middleware_registers_user_and_injects_it(), tg_user() (+7 more)

### Community 7 - "RbacService"
Cohesion: 0.23
Nodes (21): AdmCat, ask_search(), _awaiting(), cat_ask(), cat_ask_delete(), cat_delete(), cat_open(), _cat_screen() (+13 more)

### Community 8 - "handlers/cart.py"
Cohesion: 0.14
Nodes (4): Cart, CartService, CartView, 4. Service API (`CartService`)

### Community 9 - "payments.py"
Cohesion: 0.11
Nodes (17): AdmPay, _ask(), ask_delete(), _b(), delete(), got_value(), _list(), need_owner() (+9 more)

### Community 10 - "pytest"
Cohesion: 0.05
Nodes (94): LineStatus, audits(), basic(), make_staff(), svc_for(), test_archive_hides_from_customers_and_restore_keeps_hidden(), test_archived_listed_for_admin_only(), test_base_price_change_keeps_variant_override() (+86 more)

### Community 11 - "prompt.md"
Cohesion: 0.22
Nodes (8): Current Stage: Architecture and Planning Only, Development Workflow, Expected Deliverable, Important Engineering Rules, Language Requirement — Very Important, Non-Negotiable Constraints, Required Technology Stack, Your Role

### Community 12 - "Permission"
Cohesion: 0.11
Nodes (8): Admin, AdminView, _coerce(), RbacService, test_admin_permissions_loaded_each_update_and_revocation_is_immediate(), test_permissions(), test_reviewers_are_owner_plus_active_verifiers(), test_only_store_settings_permission_can_manage()

### Community 14 - "Architecture"
Cohesion: 0.33
Nodes (5): Approved decisions, Architecture, Customer cancellation policy, Environment, Layers

### Community 18 - "views/admin.py"
Cohesion: 0.16
Nodes (36): AdmNav, AdmPick, AdmProd, AdmWiz, _render(), ask_price(), _b(), categories_manage() (+28 more)

### Community 23 - ".press"
Cohesion: 0.06
Nodes (98): Harness, grant(), make_product(), price_of(), rbac_for(), test_admin_changes_price_end_to_end(), test_archive_requires_confirmation(), test_archived_product_is_read_only_for_editors() (+90 more)

### Community 25 - "need_any"
Cohesion: 0.14
Nodes (33): AdmRole, AdmUsr, _admin_card(), _admins_screen(), ask_remove(), got_tid(), _names(), new_admin() (+25 more)

### Community 26 - "test_import_export.py"
Cohesion: 0.15
Nodes (35): test_nul_icon(), test_numbers(), test_vprice(), audits(), book(), category(), doc_update(), imp() (+27 more)

### Community 28 - "handlers/checkout.py"
Cohesion: 0.27
Nodes (22): ask_coupon(), ask_remove(), back(), cancel_address(), cancel_coupon(), _co(), confirm(), drop_coupon() (+14 more)

### Community 29 - "test_broadcast.py"
Cohesion: 0.06
Nodes (35): BroadcastService, Progress, _is_gone(), _NoRbac, pump_cycle(), pump_once(), run_forever(), summary_text() (+27 more)

### Community 30 - "test_shipping_service.py"
Cohesion: 0.12
Nodes (29): CheckoutService, AddressData, AddressService, clean_address_text(), clean_field(), normalize_phone(), normalize_postal(), data() (+21 more)

### Community 31 - "xlsx.py"
Cohesion: 0.09
Nodes (22): ExportService, record(), _cell(), _check_zip(), Column, normalize_header(), _read_sheet(), read_table() (+14 more)

### Community 32 - "AdminCatalogService"
Cohesion: 0.11
Nodes (6): Conflict, Product, AdminCatalogService, record(), Admin catalog management (Phase 4), Safety rules

### Community 33 - "get_settings"
Cohesion: 0.21
Nodes (8): setup_logging(), get_settings(), create_engine(), create_session_factory(), main(), main(), download(), main()

### Community 34 - "staff_io.py"
Cohesion: 0.13
Nodes (28): AdmIo, confirm(), confirm_stale(), export(), _fetch(), got_file(), _imports(), _kind() (+20 more)

### Community 35 - "staff_admin.py"
Cohesion: 0.29
Nodes (9): admin_card(), admin_list(), ask_telegram_id(), _b(), _home(), notify_admin_added(), notify_removed(), perm_summary() (+1 more)

### Community 36 - "admin/orders.py"
Cohesion: 0.09
Nodes (23): AdmOrd, approve(), ask_approve(), ask_step(), ask_value(), _card(), do_step(), _flt() (+15 more)

### Community 38 - "sqlalchemy"
Cohesion: 0.09
Nodes (15): upgrade(), upgrade(), upgrade(), upgrade(), upgrade(), upgrade(), downgrade(), upgrade() (+7 more)

### Community 39 - "CatalogService"
Cohesion: 0.15
Nodes (29): ProductImage, CatalogService, clean_search_query(), Scope, test_hidden_product_detail_is_not_reachable_by_forged_callback(), add_product(), seed(), test_category_with_products_cannot_be_deleted() (+21 more)

### Community 40 - "views/catalog.py"
Cohesion: 0.16
Nodes (19): CatCb, ListCb, Nav, ProdCb, SearchCb, _back_button(), _breadcrumb(), _btn() (+11 more)

### Community 43 - "test_orders.py"
Cohesion: 0.19
Nodes (18): _cart_line_by_variant(), OrderService, test_double_submit_with_coupon_uses_it_once(), test_last_use_race_only_one_order_wins(), go(), ready(), test_cancel_releases_reservation_once_and_not_after_receipt(), test_create_order_reserves_stock_snapshots_and_clears_cart() (+10 more)

### Community 45 - "fa_num"
Cohesion: 0.10
Nodes (25): exported(), ask_text(), _b(), _home(), notify_approved(), notify_cancelled(), notify_rejected(), notify_review() (+17 more)

### Community 47 - "conftest.py"
Cohesion: 0.10
Nodes (7): create_dispatcher(), engine(), h(), session(), session_factory(), shared_dp(), FakeSession

### Community 48 - "InvalidInput"
Cohesion: 0.17
Nodes (7): ShippingMethod, _line(), ShippingService, test_deactivating_last_two_methods_concurrently_keeps_one(), off(), test_shipping_icon_with_html_is_rejected(), test_customer_sees_only_active_methods()

### Community 49 - "views/checkout.py"
Cohesion: 0.16
Nodes (15): CoCb, ask_address_field(), ask_coupon(), _b(), choose_address(), choose_shipping(), confirm_delete_address(), method_fee_text() (+7 more)

### Community 50 - "handlers/catalog.py"
Cohesion: 0.23
Nodes (13): ask_search(), _home(), nav_home(), nav_noop(), open_category(), open_list(), open_product(), open_shop() (+5 more)

### Community 51 - "Phase 6 — Checkout preparation: shipping methods, addresses, summary"
Cohesion: 0.29
Nodes (6): Addresses, Flow, Phase 6 — Checkout preparation: shipping methods, addresses, summary, Product photos: native slideshow, Quote (the contract with Phase 7), Shipping methods (owner-managed)

### Community 52 - "setup_order"
Cohesion: 0.15
Nodes (31): buy(), test_database_guards_on_totals_and_codes(), test_order_gets_discount_snapshot_and_totals_balance(), test_staff_cancel_and_expiry_release_the_coupon(), cells(), exp(), test_catalog_export_has_paths_stock_and_sales(), test_concurrent_data_exports_are_serialized() (+23 more)

### Community 53 - "test_catalog_views.py"
Cohesion: 0.20
Nodes (20): product_detail(), stock_line(), ProductDetail, VariantView, all_texts(), callback_values(), detail(), test_back_from_product_returns_to_same_list_page() (+12 more)

### Community 54 - "aiogram_types"
Cohesion: 0.09
Nodes (5): coming_soon(), help_text(), cmd_start(), main_menu(), DbSessionMiddleware

### Community 55 - "states/admin.py"
Cohesion: 0.25
Nodes (5): AdminMgmt, ImportFlow, ProductSearch, ProductWizard, RoleMgmt

### Community 56 - "models/__init__.py"
Cohesion: 0.14
Nodes (19): _fmt_cards(), order_card(), Base, TimestampMixin, AdminRole, AuditLog, Role, RolePermission (+11 more)

### Community 57 - "test_admin_middleware.py"
Cohesion: 0.11
Nodes (10): HasPermission, IsStaff, AdminMiddleware, Rules (all enforced in `RbacService`, server side, on every call), run(), test_filter_requires_all_permissions(), test_middleware_records_admin_activity(), test_owner_gets_all_permissions() (+2 more)

### Community 61 - "expiry_worker.py"
Cohesion: 0.14
Nodes (23): notify_expired(), _NoRbac, run_forever(), sweep_once(), admin_svc(), make_expired(), order_for_admin(), reserved() (+15 more)

### Community 62 - "admin/coupons.py"
Cohesion: 0.09
Nodes (38): AdmCoupon, _advance(), ask_delete(), _card(), delete(), got_code(), got_other(), got_step() (+30 more)

### Community 63 - "services/reports.py"
Cohesion: 0.09
Nodes (24): AdmRep, dashboard(), export(), _key(), report(), _svc(), _b(), dashboard() (+16 more)

### Community 64 - "env.py"
Cohesion: 0.31
Nodes (4): do_run_migrations(), get_url(), run_migrations_offline(), run_migrations_online()

### Community 65 - "Phase 7 — Orders, stock reservation, manual payment, receipts"
Cohesion: 0.25
Nodes (7): Atomicity protocol (order creation), Cancellation / release, Extension points, Flow, Left for Phase 8, Phase 7 — Orders, stock reservation, manual payment, receipts, Tables (migration 0008)

### Community 66 - "wizard.py"
Cohesion: 0.32
Nodes (18): catalog(), back(), cancel(), done(), enter_step(), got_photo(), _guard(), more() (+10 more)

### Community 67 - "Phase 5 — Persistent cart"
Cohesion: 0.18
Nodes (8): 1. Principles, 2. Schema (migration 0006), 3. Atomicity and concurrency, 5. Customer UX, 6. Extension points, 7. Out of scope (later phases), Order-creation protocol (contract for Phase 7, already implemented as `lock_for_checkout`), Phase 5 — Persistent cart

### Community 68 - "Phase 8 — Orders admin, payment review, expiry (IMPLEMENTED)"
Cohesion: 0.29
Nodes (6): Concurrency, Migration 0010, Needs your decision, Phase 8 — Orders admin, payment review, expiry (IMPLEMENTED), Scope, Tests

### Community 69 - "test_rbac_review_fixes.py"
Cohesion: 0.26
Nodes (9): svc(), test_assign_after_widen_is_rejected(), test_assign_role_cannot_escalate_via_concurrent_permission_edit(), test_audit_log_cannot_be_truncated(), test_concurrent_role_create_differing_only_by_case(), attempt(), test_concurrent_role_edits_do_not_raise_integrity_errors(), edit() (+1 more)

### Community 70 - "products.py"
Cohesion: 0.11
Nodes (29): leave_input(), variant_of(), _archive(), _ask_archive(), _clear_desc(), _confirm_price(), confirm_with_buttons(), Ctx (+21 more)

### Community 71 - "broadcast_optout.py"
Cohesion: 0.27
Nodes (3): opt_out(), subscribe(), unsubscribe()

### Community 81 - "ImportService"
Cohesion: 0.15
Nodes (6): _Ctx, ImportReport, ImportService, _plain(), Table, test_import_permissions()

### Community 82 - "services/catalog.py"
Cohesion: 0.12
Nodes (7): Category, category_chain(), join_category_chain(), _norm(), visibility_condition(), test_category_cannot_be_its_own_parent(), test_root_and_child_categories_ordered_and_active_only()

### Community 83 - "live_smoke.py"
Cohesion: 0.19
Nodes (4): button(), check(), Driver, main()

### Community 84 - "CartPolicy"
Cohesion: 0.14
Nodes (20): CartCb, accept_prices(), ask_clear(), clear(), fix_cart(), open_cart(), remove_line(), set_quantity() (+12 more)

### Community 85 - "._products"
Cohesion: 0.29
Nodes (10): Bad, _bool(), work(), work(), work(), work(), _int(), _sku() (+2 more)

### Community 86 - "InvalidInput"
Cohesion: 0.19
Nodes (15): _after_price_input(), _apply(), InvalidInput, parse_amount(), single_line(), validate_category_name(), validate_description(), validate_icon() (+7 more)

### Community 88 - "show"
Cohesion: 0.06
Nodes (77): AdmBc, ask_cancel(), audience(), discard(), do_cancel(), _draft(), got_photo(), got_text() (+69 more)

### Community 91 - "product_list"
Cohesion: 0.33
Nodes (12): _badge(), product_list(), Page, ProductCard, card(), test_empty_search_gives_hint_and_escapes_query(), test_first_page_has_no_previous_action(), test_product_list_shows_price_stock_pager_and_navigation() (+4 more)

### Community 92 - "AdmShip"
Cohesion: 0.25
Nodes (13): AdmShip, need_any(), ask_delete(), ask_field(), delete(), got_value(), _list(), new_method() (+5 more)

### Community 94 - "t_rob.py"
Cohesion: 0.33
Nodes (9): run(), test_cat_long(), test_icon_misc(), test_icon_nul(), test_numbers(), test_stock_big(), test_surrogates(), test_vprice_single() (+1 more)

### Community 95 - "RBAC and Admin Core (Phase 2)"
Cohesion: 0.29
Nodes (6): Admin UI (Phase 9), Audit log, Concurrency, Identity, Permissions, RBAC and Admin Core (Phase 2)

### Community 97 - "open_list"
Cohesion: 0.27
Nodes (7): AdmList, product_card(), back_to_list(), got_photo(), got_value(), open_list(), product_action()

## Knowledge Gaps
- **33 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `RbacService` connect `Permission` to `handlers/orders.py`, `Conflict`, `RbacService`, `payments.py`, `pytest`, `.press`, `need_any`, `test_import_export.py`, `test_broadcast.py`, `test_shipping_service.py`, `AdminCatalogService`, `staff_io.py`, `admin/orders.py`, `test_orders.py`, `InvalidInput`, `setup_order`, `test_admin_middleware.py`, `expiry_worker.py`, `admin/coupons.py`, `services/reports.py`, `wizard.py`, `test_rbac_review_fixes.py`, `products.py`, `live_smoke.py`, `show`, `AdmShip`, `ProductVariant`, `open_list`, `.list_roles`?**
  _High betweenness centrality (0.148) - this node is a cross-community bridge._
- **Are the 102 inferred relationships involving `RbacService` (e.g. with `ask_cancel()` and `discard()`) actually correct?**
  _`RbacService` has 102 INFERRED edges - model-reasoned connections that need verification._
- **Should `Admin Management Module — Architecture & Engineering Specification` be split into smaller, more focused modules?**
  _Cohesion score 0.0425531914893617 - nodes in this community are weakly interconnected._
- **Why does `show()` connect `show` to `open_list`, `Conflict`, `staff_io.py`, `admin/orders.py`, `wizard.py`, `products.py`, `RbacService`, `handlers/orders.py`, `payments.py`, `handlers/checkout.py`, `handlers/catalog.py`, `CartPolicy`, `InvalidInput`, `need_any`, `AdmShip`, `admin/coupons.py`, `services/reports.py`?**
  _High betweenness centrality (0.084) - this node is a cross-community bridge._
- **Should `Conflict` be split into smaller, more focused modules?**
  _Cohesion score 0.12627450980392158 - nodes in this community are weakly interconnected._
- **Why does `InvalidInput` connect `InvalidInput` to `Conflict`, `RbacService`, `handlers/cart.py`, `payments.py`, `pytest`, `.press`, `need_any`, `test_import_export.py`, `handlers/checkout.py`, `test_broadcast.py`, `test_shipping_service.py`, `xlsx.py`, `AdminCatalogService`, `staff_io.py`, `admin/orders.py`, `test_orders.py`, `InvalidInput`, `views/checkout.py`, `setup_order`, `models/__init__.py`, `expiry_worker.py`, `admin/coupons.py`, `services/reports.py`, `products.py`, `ImportService`, `show`, `AdmShip`, `ProductVariant`, `open_list`?**
  _High betweenness centrality (0.038) - this node is a cross-community bridge._
- **Should `postgres` be split into smaller, more focused modules?**
  _Cohesion score 0.082010582010582 - nodes in this community are weakly interconnected._
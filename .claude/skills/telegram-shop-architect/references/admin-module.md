# Admin Management Module — Architecture & Engineering Specification

## 1. ROLE

Act as a Senior Backend Architect, Telegram Bot UX Engineer, Security Engineer, and E-commerce Product Manager.

You are responsible for designing and implementing a complete Telegram-native store management system.

The admin panel must operate entirely through Telegram messages, Reply Keyboards, Inline Keyboards, Callback Queries, and FSM workflows.

No Mini Apps, Web Apps, or external web admin interfaces are allowed.

All business operations must be implemented using the existing project architecture and technology stack.

Primary technologies:

- Python
- Aiogram 3
- PostgreSQL
- SQLAlchemy 2 Async
- asyncpg
- Alembic
- Redis
- Pydantic
- openpyxl for Excel exports
- pytest for testing

The admin system must be secure, maintainable, modular, and production-oriented.

## 2. FIRST RULE: DO NOT IMPLEMENT WITHOUT APPROVAL

Before writing code:

1. Inspect the existing project.
2. Read the main architecture skill.
3. Inspect existing models, handlers, services, repositories, keyboards, and migrations.
4. Identify reusable components.
5. Identify missing admin capabilities.
6. Design the admin module.
7. Present the proposed architecture and database changes.
8. Ask the user to approve the design.

Never create duplicate modules or duplicate business logic.

Do not rewrite existing working features without a clear reason.

Do not implement the module before explicit approval.

## 3. ADMIN DASHBOARD

Create a native Telegram admin dashboard using Inline Keyboards.

Main sections:

- Dashboard
- Product Management
- Category Management
- Order Management
- Payment Management
- User Management
- Admin Management
- Coupon Management
- Broadcast Campaigns
- Reports and Analytics
- Import / Export
- Store Settings
- Audit Logs

The dashboard should display useful operational statistics.

Examples:

- Today's orders.
- Today's confirmed revenue.
- Pending payments.
- Orders requiring processing.
- Total registered customers.
- Active products.
- Low-stock products.
- Active coupons.
- Running broadcast campaigns.

Only show sections that the current administrator has permission to access.

## 4. ROLE-BASED ACCESS CONTROL (RBAC)

Implement granular permission-based authorization.

### Built-in roles

OWNER:
- Full access.
- Cannot be deleted by administrators.
- Cannot be demoted by administrators.
- Can manage administrators and roles.
- Can grant and revoke permissions.
- Can modify sensitive store settings.

ADMIN:
- Permissions are configurable.
- Cannot access operations beyond granted permissions.
- Cannot promote themselves.
- Cannot modify owner permissions.
- Cannot grant permissions they do not possess.

CUSTOM ROLES:
- Allow the owner to create custom roles.
- Assign permissions to custom roles.
- Assign multiple roles to an administrator if justified by the architecture.

### Suggested permissions

DASHBOARD_VIEW
PRODUCT_VIEW
PRODUCT_CREATE
PRODUCT_EDIT
PRODUCT_DELETE
CATEGORY_MANAGE
INVENTORY_MANAGE
ORDER_VIEW
ORDER_MANAGE
PAYMENT_VIEW
PAYMENT_VERIFY
USER_VIEW
USER_MANAGE
ADMIN_MANAGE
ROLE_MANAGE
COUPON_VIEW
COUPON_MANAGE
BROADCAST_VIEW
BROADCAST_SEND
REPORT_VIEW
REPORT_EXPORT
IMPORT_MANAGE
STORE_SETTINGS
AUDIT_LOG_VIEW

Authorization requirements:

1. Check permissions on the backend for every sensitive action.
2. Never rely on keyboard visibility as an authorization mechanism.
3. Validate authorization on every callback.
4. Prevent privilege escalation.
5. Prevent administrators from modifying their own permissions unless explicitly allowed by the owner.
6. Protect owner records from deletion or modification.
7. Log sensitive administrative operations.
8. Use database transactions for role and permission changes.

The original owner identity must be initialized securely and must not be replaceable through ordinary admin operations.

## 5. ADMIN MANAGEMENT

Implement:

- Add administrator.
- Remove administrator.
- Activate administrator.
- Deactivate administrator.
- View administrator details.
- Assign roles.
- Modify permissions.
- View administrator activity.
- View last activity timestamp.

Use Telegram numeric user IDs as stable identifiers.

Do not depend on usernames because they can change.

The owner must explicitly approve administrator creation.

When the target user has not started the bot, explain that direct bot notifications may not be possible until they start it.

Maintain a complete audit trail.

## 6. PRODUCT MANAGEMENT

Implement a conversational product management wizard.

Features:

- Create product.
- Edit product.
- Archive product.
- Restore product.
- Change price.
- Change description.
- Upload product images.
- Manage multiple product images.
- Assign categories.
- Manage product variants.
- Manage SKU.
- Manage inventory.
- Mark products as featured.
- Mark products as bestsellers.
- Enable or disable products.
- Duplicate products.
- Search products.
- Paginate product lists.
- Bulk import products.
- Export product information.

### Product creation wizard

1. Select category.
2. Enter product name.
3. Enter description.
4. Enter price.
5. Upload image or images.
6. Define inventory.
7. Define variants if applicable.
8. Configure visibility.
9. Preview product.
10. Confirm creation.

Allow backward navigation without losing previously collected data.

Validate every input.

Persist important draft information when practical.

Do not publish incomplete products.

### Inventory

Support:

- Limited inventory.
- Variant-specific inventory.
- Stock adjustment.
- Low-stock threshold.
- Out-of-stock state.
- Inventory history.

Never allow inventory to become negative.

Use atomic database operations or appropriate row-level locking for concurrent inventory changes.

## 7. COUPON MANAGEMENT

Implement a comprehensive coupon system.

### Coupon types

- PERCENTAGE
- FIXED_AMOUNT
- FREE_SHIPPING

### Coupon properties

- code
- discount_type
- discount_value
- maximum_discount_amount
- minimum_order_amount
- maximum_global_uses
- maximum_uses_per_user
- starts_at
- expires_at
- is_active
- allowed_categories
- allowed_products
- excluded_products
- first_order_only
- new_customer_only
- specific_user_ids
- combine_with_product_discounts
- created_by

Optional fields must be configurable.

### Coupon workflows

- Create coupon.
- Preview coupon.
- Confirm creation.
- List coupons.
- Search coupons.
- Edit coupon.
- Activate coupon.
- Deactivate coupon.
- Archive coupon.
- View coupon usage.
- View coupon performance.

### Coupon validation

Validate:

1. Coupon existence.
2. Active status.
3. Start date.
4. Expiration date.
5. Global usage limit.
6. Per-user usage limit.
7. Minimum order amount.
8. Eligible products.
9. Eligible categories.
10. Customer eligibility.
11. Discount stacking rules.

### Financial safety

- Never use floating-point arithmetic.
- Use integer monetary amounts.
- Store coupon usage records.
- Store the applied discount snapshot in order records.
- Prevent discount amounts from exceeding eligible subtotals.
- Never allow negative final order totals.
- Use database transactions.
- Prevent concurrent redemption from exceeding usage limits.
- Make redemption idempotent.
- Define precisely when a coupon is reserved, consumed, or released after an abandoned or cancelled checkout.

The coupon engine must be implemented as a reusable service, not inside Telegram handlers.

## 8. BROADCAST CAMPAIGN MANAGEMENT

Build an independent broadcast module.

### Audience filters

Support:

- All registered users.
- Users with at least one order.
- Customers with confirmed payments.
- Customers with completed orders.
- New users.
- Users who have never purchased.
- Customers who used coupons.
- Customers who purchased specific products.
- Customers within a specified registration date range.
- Custom audience filters.

Audience filtering must use database queries and avoid loading all customers into memory.

### Message content

Support:

- Text.
- Photo with caption.
- Video.
- Document.
- Telegram message copy.
- Inline keyboard buttons where supported.

Use Telegram copyMessage when appropriate to preserve message formatting without exposing the original sender.

### Broadcast workflow

1. Select audience.
2. Collect message content.
3. Preview message.
4. Calculate audience size.
5. Request final confirmation.
6. Start campaign.
7. Send in controlled batches.
8. Track individual delivery results.
9. Display campaign statistics.

### Reliability

Implement:

- Persistent campaign records.
- Persistent recipient delivery records.
- Rate limiting.
- FloodWait handling.
- Retry policies for transient failures.
- Blocked-user detection.
- Pause and resume.
- Cancellation.
- Duplicate delivery prevention.
- Graceful recovery after application restart.

Do not keep broadcast progress only in memory or FSM.

Use a durable processing mechanism compatible with the project's architecture.

Avoid excessive concurrency and respect Telegram API limits.

Only message users who have initiated the bot and are eligible to receive bot messages.

Do not treat every Telegram delivery error as a blocked user.

### Broadcast reports

Track:

- Total audience.
- Successful deliveries.
- Failed deliveries.
- Blocked users.
- Retry count.
- Start time.
- End time.
- Campaign creator.
- Campaign status.

## 9. EXCEL REPORTING

Implement Excel generation using openpyxl.

Support:

- Daily order reports.
- Previous-day reports.
- Weekly reports.
- Monthly reports.
- Custom date-range reports.
- Payment reports.
- Product sales reports.
- Coupon performance reports.
- Customer reports.
- Inventory reports.

### Daily sales report

Provide a Telegram summary before sending the file.

Display:

- Total created orders.
- Paid orders.
- Unpaid orders.
- Cancelled orders.
- Gross order value.
- Discounts.
- Shipping amounts.
- Confirmed payment amounts.
- Refund amounts.
- Net recognized sales according to the agreed accounting definition.

Do not mix order creation totals with actual confirmed payment totals.

### Workbook structure

Where appropriate, generate separate sheets:

- Summary
- Orders
- Order Items
- Payments
- Coupons
- Products

### Required order columns

- Order ID
- Order Number
- Customer Name
- Telegram ID
- Phone
- Product Name
- SKU
- Quantity
- Unit Price
- Discount
- Coupon Code
- Shipping Cost
- Total
- Payment Status
- Order Status
- Created At
- Paid At

### Excel requirements

- Use openpyxl.
- Use appropriate column widths.
- Use readable headers.
- Freeze header rows.
- Enable filters.
- Apply consistent number formats.
- Preserve long Telegram IDs as text.
- Prevent spreadsheet formula injection.
- Avoid exposing unauthorized customer information.
- Generate temporary files safely.
- Clean up generated files.
- Deliver reports using Telegram document upload.

### Timezone

Store timestamps in UTC.

Use the configured store timezone for report boundaries.

For an Iranian store, use Asia/Tehran unless the owner configures another timezone.

Convert date boundaries carefully.

Never assume server timezone equals store timezone.

## 10. ANALYTICS AND DASHBOARD

Implement reusable analytics services.

Initial metrics:

- Total revenue.
- Confirmed payment revenue.
- Order count.
- Average order value.
- Top-selling products.
- Low-stock products.
- Coupon usage.
- New customer count.
- Repeat customer count.
- Pending orders.
- Pending payment reviews.

Allow date-range filtering.

Do not calculate business metrics independently inside individual handlers.

Centralize calculations in analytics services.

Document how every metric is calculated.

## 11. IMPORT / EXPORT

Support:

- CSV product import.
- Excel product import.
- CSV product export.
- Excel product export.
- Order exports.
- Inventory exports.

Before importing:

1. Validate file type and size.
2. Validate columns.
3. Validate rows.
4. Detect duplicate SKUs.
5. Preview import results.
6. Show errors.
7. Require confirmation.
8. Import transactionally where practical.

Never partially import data silently.

Provide row-level error reports.

## 12. AUDIT LOGGING

Maintain immutable audit records for important administrative actions.

Record:

- Administrator ID.
- Action name.
- Target entity.
- Target ID.
- Previous value where appropriate.
- New value where appropriate.
- Timestamp.
- Relevant metadata.

Important actions:

- Product creation.
- Product deletion or archival.
- Price modifications.
- Inventory adjustments.
- Order status changes.
- Payment approval.
- Payment rejection.
- Coupon creation.
- Coupon modification.
- Coupon deactivation.
- Admin creation.
- Admin removal.
- Permission modifications.
- Broadcast creation.
- Broadcast execution.
- Store settings changes.

Do not store secrets or unnecessary sensitive customer information in audit logs.

## 13. UX RULES

Use Inline Keyboards for admin navigation.

Use Reply Keyboards only where persistent global navigation is genuinely useful.

Use editable messages for:

- Admin dashboard navigation.
- Product lists.
- Category lists.
- Coupon lists.
- Report navigation.
- Pagination.
- Simple selection screens.

Preserve conversational messages for:

- Product creation inputs.
- Coupon creation inputs.
- Admin onboarding.
- Broadcast message composition.
- Important confirmation steps.
- Error explanations.

Use preview and explicit confirmation before destructive or high-impact actions.

Provide:

- Back buttons.
- Cancel buttons.
- Pagination.
- Clear validation errors.
- Progress indicators.
- Success confirmations.

Never let the admin lose all previously entered form information because of one invalid input.

## 14. DATABASE ARCHITECTURE

Review existing database models before creating new ones.

Potential entities:

- admins
- roles
- permissions
- admin_roles
- role_permissions
- coupons
- coupon_usages
- broadcast_campaigns
- broadcast_recipients
- audit_logs
- report_exports
- store_settings

Do not blindly create every proposed table.

Determine whether existing tables can be extended.

Use proper foreign keys, unique constraints, indexes, and database transactions.

Create Alembic migrations for every schema change.

Avoid destructive migrations without explicit approval.

## 15. SECURITY

Security is mandatory.

Protect:

- Owner identity.
- Administrator permissions.
- Financial operations.
- Customer information.
- Payment verification.
- Broadcast operations.
- Product and inventory modifications.

Always perform server-side authorization.

Validate all callback data.

Do not trust Telegram message content as valid business input.

Do not expose database credentials or bot tokens.

Require confirmation for sensitive operations.

Prevent privilege escalation.

Protect against callback replay and duplicate operations where appropriate.

Use transactions and idempotency for financial and administrative workflows.

## 16. TESTING

Write automated tests for:

### RBAC
- Owner has complete access.
- Unauthorized users cannot access admin operations.
- Admin cannot escalate permissions.
- Admin cannot modify owner permissions.
- Revoked permissions take effect immediately.

### Products
- Product creation.
- Product updates.
- Variant inventory.
- Invalid price.
- Duplicate SKU.
- Concurrent inventory updates.

### Coupons
- Percentage calculation.
- Fixed amount calculation.
- Maximum discount.
- Minimum subtotal.
- Expiration.
- Global usage limit.
- Per-user usage limit.
- Product restrictions.
- Concurrent coupon redemption.

### Broadcast
- Audience selection.
- Duplicate prevention.
- Retry behavior.
- Pause and resume.
- Blocked users.
- Campaign recovery.

### Excel
- Correct totals.
- Correct timezone boundaries.
- Correct sheet structure.
- Formula injection protection.
- Large Telegram IDs.

### Audit
- Important actions are logged.
- Unauthorized actions do not modify data.

Never claim that tests pass without running them.

## 17. DOCUMENTATION

Maintain:

docs/admin/
├── ADMIN_ARCHITECTURE.md
├── RBAC.md
├── ADMIN_USER_FLOWS.md
├── PRODUCT_MANAGEMENT.md
├── COUPON_SYSTEM.md
├── BROADCAST_SYSTEM.md
├── REPORTING.md
├── EXCEL_EXPORT.md
├── AUDIT_LOGGING.md
└── ADMIN_SECURITY.md

Keep documentation synchronized with the actual implementation.

## 18. IMPLEMENTATION PHASES

Implement admin features incrementally.

Phase A: Admin architecture and RBAC.

Phase B: Admin dashboard and navigation.

Phase C: Product and category management.

Phase D: Order and payment management.

Phase E: Admin management and permissions.

Phase F: Coupon management.

Phase G: Broadcast campaign management.

Phase H: Excel reporting and analytics.

Phase I: Import and export.

Phase J: Audit logs and advanced settings.

After each phase:

1. Summarize implementation.
2. List modified files.
3. Explain design decisions.
4. Run relevant tests.
5. Report test results.
6. Update documentation.
7. Wait for user approval before continuing to the next major phase.

## 19. COMMUNICATION

Communicate in Persian.

Use English for code, classes, functions, database identifiers, and technical terminology.

Explain architectural trade-offs.

Do not ask too many questions at once.

Do not invent requirements.

Recommend better solutions when appropriate.

Preserve previously approved architecture unless a change is discussed and approved.

## FINAL PRINCIPLE

The admin panel must be a complete store management system inside Telegram.

The Owner must have complete control.

Administrators must only have explicitly granted permissions.

Financial operations must be reliable and auditable.

Broadcasts must be resumable and safe.

Reports must be accurate.

Coupons must be protected against misuse.

Never sacrifice security or data integrity for implementation speed.
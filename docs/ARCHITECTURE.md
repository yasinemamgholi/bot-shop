# Architecture

Telegram online store: Python 3.13, Aiogram 3, PostgreSQL 17, SQLAlchemy 2 (async, asyncpg), Alembic, Redis (FSM only).

## Layers

```
Telegram -> handlers (thin) -> services (business rules) -> repositories/ORM -> PostgreSQL
                 |                                  
              views/keyboards                      Redis: FSM state, throttling
```

- Handlers parse input, call a service, render the result. No SQL, no money math.
- Services own business rules and transaction boundaries (one transaction per use case).
- Views build message text and keyboards from plain data.
- Redis never holds business data. Cart, drafts that matter, orders and payments live in PostgreSQL.

## Approved decisions

| Topic | Decision |
|---|---|
| Currency | Toman, stored as BigInteger. No floats anywhere. |
| Products | Physical. Every product has at least one variant (default variant), so stock/cart/order always reference `variant_id`. |
| Payment window | 2 hours (`PAYMENT_TIMEOUT_MINUTES=120`). Then the order becomes `expired` and reservations are released. |
| Shipping | Post and Tipax (rows in `shipping_methods`). |
| Admins | Owner plus up to 5 admins (`MAX_ADMINS=5`, enforced in the admin service). |
| Owner | `OWNER` env value (Telegram numeric id). Not changeable through bot operations. |
| Timezone | Stored UTC (`timestamptz`). Reports use `Asia/Tehran` boundaries. |
| Background jobs | asyncio tasks in the bot process, queue state in PostgreSQL (`FOR UPDATE SKIP LOCKED`). No Celery. |
| Updates | Long polling first. |

## Customer cancellation policy

- `pending_payment` (no receipt yet): customer may cancel. Reservations and coupon are released.
- Receipt uploaded, payment `pending_review`: customer cannot cancel (admin may approve at any moment). They contact support.
- `confirmed` and later: only an admin cancels, with a recorded reason. If already paid, payment becomes `refunded` (manual refund).
- Every cancellation writes `order_status_history` and an audit record.

## Environment

`.env.local` holds `TOKEN` and `OWNER` (never committed, never read into logs). Other settings have defaults, see `.env.example`.
Local services: `docker compose up -d` (PostgreSQL on host port 5435, Redis on 6379).

# RBAC and Admin Core (Phase 2)

## Identity

- **Owner**: the Telegram id in `OWNER` (env). It has **no row** in `admins`, so no bot operation can create, edit, demote, deactivate or delete it. It always holds every permission.
- **Admins**: rows in `admins` keyed by Telegram numeric id (never username). At most `MAX_ADMINS` (5) rows. Only the owner can add admins.
- **Roles**: named sets of permissions (`roles`, `role_permissions`). An admin can hold several roles (`admin_roles`). Effective permissions = union over all roles of an **active** admin.
- Role names `owner` and `admin` are reserved. Names are unique case-insensitively.

## Rules (all enforced in `RbacService`, server side, on every call)

1. Permissions are read from the database on every update (`AdminMiddleware`). Nothing is cached, so deactivation, role removal or permission edits apply on the very next update.
2. Nobody can grant a permission they do not hold. For role edits the actor must hold the union of old and new permissions, so a weaker admin cannot strip or delete a stronger role.
3. Nobody can modify their own admin record.
4. Nobody can modify the owner.
5. A non-owner can only manage an admin whose permissions are a subset of their own.
6. Only the owner adds admins (owner approval); the cap is enforced under a PostgreSQL advisory lock, so concurrent adds cannot exceed it.
7. Every change writes an audit row **in the same transaction** as the change.
8. Keyboard visibility is never an authorization mechanism. `HasPermission` is only a convenience filter; services re-check.

## Audit log

`audit_logs` is append-only: a database trigger rejects `UPDATE` and `DELETE`. `actor_id` is a Telegram id (not a foreign key) so history survives admin removal. Old and new values are JSON; do not put secrets or unnecessary customer data in them.

Actions recorded now: `admin.add`, `admin.remove`, `admin.activate`, `admin.deactivate`, `admin.role.assign`, `admin.role.revoke`, `role.create`, `role.permissions.update`, `role.delete`.

## Permissions

Defined in `app/core/permissions.py` (24 values, as in the admin-module spec). Permissions are stored as strings, not a DB enum, so adding one needs no migration. Unknown strings in the DB are ignored when loading.

## Concurrency

- Adding admins takes a PostgreSQL advisory lock, so the cap cannot be exceeded.
- Assigning a role takes a **shared** row lock on the role. Editing or deleting it takes an **exclusive** lock. The grantability check therefore always sees the permissions that will be committed, and a role cannot be widened between check and write.
- Role names are unique case-insensitively through a unique index on `lower(name)`.
- `audit_logs` has row-level triggers (UPDATE/DELETE) and a statement-level trigger (TRUNCATE). A database superuser can still disable triggers, so in production the application role should also lack `UPDATE`, `DELETE` and `TRUNCATE` on that table (Phase 15).

## Admin UI (Phase 9)

`/admin` -> "ادمین‌ها" (ADMIN_MANAGE) and "نقش‌ها" (ROLE_MANAGE); handlers in `handlers/admin/staff.py`, screens in `views/staff_admin.py`.
- Admins: list, card (roles + effective permissions), activate/deactivate, remove (with confirmation), per-admin role toggles.
- Adding an admin is OWNER only, by NUMERIC Telegram id (Persian digits accepted), roles chosen with toggles, cap enforced.
- Roles: create (name), per-permission toggle (grouped two per row; permissions the actor lacks are shown locked and the service refuses them anyway), delete with confirmation.
- Affected admins get a bot message AFTER the commit (added / access changed / removed); a failed send never rolls back the change.
- UI visibility is a hint only: every action re-runs the RbacService rules (no self edit, no escalation, owner untouchable, subset rule, advisory-locked cap).

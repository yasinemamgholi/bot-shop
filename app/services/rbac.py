"""Role-based access control.

Rules enforced here (server side, on every call, never via keyboard visibility):

* The owner is the Telegram id in settings (`OWNER`). It has no row in `admins`, so no
  bot operation can create, edit, demote or delete it.
* Only the owner may add administrators (owner approval is mandatory) and the number of
  administrators is capped (`MAX_ADMINS`).
* Effective permissions are the union of the permissions of all roles of an *active*
  admin, read from the database on every call so a revocation is effective immediately.
* Anti-escalation: nobody can grant a permission they do not hold, nobody can modify
  themselves, and a non-owner can only touch admins/roles whose permissions are a subset
  of their own.
"""
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, LimitReached, NotFound, PermissionDenied
from app.core.permissions import ALL_PERMISSIONS, Permission
from app.db.models import Admin, AdminRole, Role, RolePermission
from app.services import audit

RESERVED_ROLE_NAMES = frozenset({"owner", "admin"})
ROLE_NAME_MAX = 64
# Serialises add_admin so the MAX_ADMINS cap cannot be exceeded by concurrent requests.
_ADMIN_LIMIT_LOCK_KEY = 7_201_001


def _coerce(perms: Iterable[Permission | str]) -> frozenset[Permission]:
    try:
        return frozenset(Permission(p) for p in perms)
    except ValueError as exc:
        raise Conflict(f"Unknown permission: {exc}") from exc


@dataclass(frozen=True)
class AdminView:
    admin: Admin
    roles: list[Role]
    permissions: frozenset[Permission]


@dataclass(frozen=True)
class RoleView:
    role: Role
    permissions: frozenset[Permission]
    members: int


class RbacService:
    def __init__(self, session: AsyncSession, *, owner_id: int, max_admins: int) -> None:
        self._s = session
        self._owner_id = owner_id
        self._max_admins = max_admins

    # ---------- reads ----------

    def is_owner(self, telegram_id: int) -> bool:
        return telegram_id == self._owner_id

    async def permissions_of(self, telegram_id: int) -> frozenset[Permission]:
        if self.is_owner(telegram_id):
            return ALL_PERMISSIONS
        stmt = (
            select(RolePermission.permission)
            .distinct()
            .join(AdminRole, AdminRole.role_id == RolePermission.role_id)
            .join(Admin, Admin.id == AdminRole.admin_id)
            .where(Admin.telegram_id == telegram_id, Admin.is_active.is_(True))
        )
        known = {p.value for p in Permission}
        return frozenset(Permission(p) for p in (await self._s.scalars(stmt)).all() if p in known)

    async def require(self, telegram_id: int, permission: Permission) -> None:
        if permission not in await self.permissions_of(telegram_id):
            raise PermissionDenied(f"Missing permission {permission.value}")

    async def touch_activity(self, telegram_id: int) -> None:
        """Record last activity (at most once a minute per admin)."""
        await self._s.execute(
            update(Admin)
            .where(
                Admin.telegram_id == telegram_id,
                Admin.is_active.is_(True),
                (Admin.last_active_at.is_(None))
                | (Admin.last_active_at < func.now() - text("interval '1 minute'")),
            )
            .values(last_active_at=func.now())
        )

    # ---------- admins ----------

    async def add_admin(
        self, actor_id: int, target_id: int, role_ids: Iterable[int] = ()
    ) -> Admin:
        if not self.is_owner(actor_id):
            raise PermissionDenied("Only the owner can add administrators", fa="⛔️ فقط مالک می‌تواند ادمین اضافه کند.")
        if self.is_owner(target_id):
            raise Conflict("The owner cannot be added as an administrator", fa="⚠️ مالک نیازی به افزودن به‌عنوان ادمین ندارد.")
        role_ids = set(role_ids)

        await self._s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _ADMIN_LIMIT_LOCK_KEY})
        if await self._s.scalar(select(Admin.id).where(Admin.telegram_id == target_id)):
            raise Conflict("This user is already an administrator", fa="⚠️ این کاربر قبلاً ادمین شده است.")
        count = await self._s.scalar(select(func.count()).select_from(Admin))
        if count >= self._max_admins:
            raise LimitReached(f"At most {self._max_admins} administrators are allowed", fa=f"⚠️ حداکثر {self._max_admins} ادمین مجاز است.")
        await self._assert_roles_exist(role_ids)

        admin = Admin(telegram_id=target_id, added_by=actor_id)
        self._s.add(admin)
        await self._s.flush()
        for rid in sorted(role_ids):
            self._s.add(AdminRole(admin_id=admin.id, role_id=rid, assigned_by=actor_id))
        await self._s.flush()
        await audit.record(
            self._s,
            actor_id=actor_id,
            action="admin.add",
            target_type="admin",
            target_id=target_id,
            new={"role_ids": sorted(role_ids)},
        )
        return admin

    async def set_admin_active(self, actor_id: int, target_id: int, active: bool) -> Admin:
        admin = await self._manageable_admin(actor_id, target_id)
        if admin.is_active != active:
            old = admin.is_active
            admin.is_active = active
            await self._s.flush()
            await audit.record(
                self._s,
                actor_id=actor_id,
                action="admin.activate" if active else "admin.deactivate",
                target_type="admin",
                target_id=target_id,
                old={"is_active": old},
                new={"is_active": active},
            )
        return admin

    async def remove_admin(self, actor_id: int, target_id: int) -> None:
        admin = await self._manageable_admin(actor_id, target_id)
        await self._s.delete(admin)
        await self._s.flush()
        await audit.record(
            self._s, actor_id=actor_id, action="admin.remove", target_type="admin", target_id=target_id
        )

    async def assign_role(self, actor_id: int, target_id: int, role_id: int) -> None:
        admin = await self._manageable_admin(actor_id, target_id)
        role_perms = await self._role_permissions(role_id)
        await self._assert_grantable(actor_id, role_perms)
        exists = await self._s.scalar(
            select(AdminRole.role_id).where(AdminRole.admin_id == admin.id, AdminRole.role_id == role_id)
        )
        if exists is not None:
            return
        self._s.add(AdminRole(admin_id=admin.id, role_id=role_id, assigned_by=actor_id))
        await self._s.flush()
        await audit.record(
            self._s,
            actor_id=actor_id,
            action="admin.role.assign",
            target_type="admin",
            target_id=target_id,
            new={"role_id": role_id},
        )

    async def revoke_role(self, actor_id: int, target_id: int, role_id: int) -> None:
        admin = await self._manageable_admin(actor_id, target_id)
        result = await self._s.execute(
            delete(AdminRole).where(AdminRole.admin_id == admin.id, AdminRole.role_id == role_id)
        )
        if result.rowcount:
            await audit.record(
                self._s,
                actor_id=actor_id,
                action="admin.role.revoke",
                target_type="admin",
                target_id=target_id,
                old={"role_id": role_id},
            )

    # ---------- roles ----------

    async def create_role(
        self, actor_id: int, name: str, permissions: Iterable[Permission | str]
    ) -> Role:
        await self.require(actor_id, Permission.ROLE_MANAGE)
        name = self._clean_role_name(name)
        perms = _coerce(permissions)
        await self._assert_grantable(actor_id, perms)
        if await self._s.scalar(select(Role.id).where(func.lower(Role.name) == name.lower())):
            raise Conflict("A role with this name already exists", fa="⚠️ نقشی با این نام وجود دارد.")
        role = Role(name=name, created_by=actor_id)
        self._s.add(role)
        try:
            await self._s.flush()
        except IntegrityError as exc:  # lost a race against a concurrent create
            raise Conflict("A role with this name already exists", fa="⚠️ نقشی با این نام وجود دارد.") from exc
        self._s.add_all(RolePermission(role_id=role.id, permission=p.value) for p in perms)
        await self._s.flush()
        await audit.record(
            self._s,
            actor_id=actor_id,
            action="role.create",
            target_type="role",
            target_id=role.id,
            new={"name": name, "permissions": sorted(p.value for p in perms)},
        )
        return role

    async def set_role_permissions(
        self, actor_id: int, role_id: int, permissions: Iterable[Permission | str]
    ) -> None:
        await self.require(actor_id, Permission.ROLE_MANAGE)
        new_perms = _coerce(permissions)
        old_perms = await self._role_permissions(role_id, exclusive=True)
        # The actor must hold everything being added AND everything already in the role,
        # otherwise they could strip permissions from a role more powerful than themselves.
        await self._assert_grantable(actor_id, new_perms | old_perms)
        if new_perms == old_perms:
            return
        await self._s.execute(delete(RolePermission).where(RolePermission.role_id == role_id))
        self._s.add_all(RolePermission(role_id=role_id, permission=p.value) for p in new_perms)
        await self._s.flush()
        await audit.record(
            self._s,
            actor_id=actor_id,
            action="role.permissions.update",
            target_type="role",
            target_id=role_id,
            old={"permissions": sorted(p.value for p in old_perms)},
            new={"permissions": sorted(p.value for p in new_perms)},
        )

    async def delete_role(self, actor_id: int, role_id: int) -> None:
        await self.require(actor_id, Permission.ROLE_MANAGE)
        old_perms = await self._role_permissions(role_id, exclusive=True)
        await self._assert_grantable(actor_id, old_perms)
        await self._s.execute(delete(Role).where(Role.id == role_id))
        await self._s.flush()
        await audit.record(
            self._s,
            actor_id=actor_id,
            action="role.delete",
            target_type="role",
            target_id=role_id,
            old={"permissions": sorted(p.value for p in old_perms)},
        )

    # ---------- read models for the admin UI ----------

    async def list_admins(self, actor_id: int) -> list[AdminView]:
        await self.require(actor_id, Permission.ADMIN_MANAGE)
        admins = (await self._s.scalars(select(Admin).order_by(Admin.id))).all()
        return [await self._admin_view(a) for a in admins]

    async def get_admin(self, actor_id: int, admin_id: int) -> AdminView:
        await self.require(actor_id, Permission.ADMIN_MANAGE)
        admin = await self._s.get(Admin, admin_id)
        if admin is None:
            raise NotFound("Administrator not found", fa="⚠️ ادمین پیدا نشد.")
        return await self._admin_view(admin)

    async def _admin_view(self, admin: Admin) -> AdminView:
        roles = (await self._s.scalars(
            select(Role).join(AdminRole, AdminRole.role_id == Role.id)
            .where(AdminRole.admin_id == admin.id).order_by(Role.name))).all()
        return AdminView(admin, list(roles), await self._admin_role_permissions(admin.id))

    async def list_roles(self, actor_id: int) -> list[RoleView]:
        """Roles for the role screen (ROLE_MANAGE) or for assigning to admins (ADMIN_MANAGE)."""
        have = await self.permissions_of(actor_id)
        if not have & {Permission.ROLE_MANAGE, Permission.ADMIN_MANAGE}:
            raise PermissionDenied("missing permission")
        roles = (await self._s.scalars(select(Role).order_by(Role.name))).all()
        return [await self._role_view(r) for r in roles]

    async def get_role(self, actor_id: int, role_id: int) -> RoleView:
        await self.require(actor_id, Permission.ROLE_MANAGE)
        role = await self._s.get(Role, role_id)
        if role is None:
            raise NotFound("Role not found", fa="⚠️ نقش پیدا نشد.")
        return await self._role_view(role)

    async def _role_view(self, role: Role) -> RoleView:
        known = {p.value for p in Permission}
        perms = frozenset(Permission(p) for p in (await self._s.scalars(
            select(RolePermission.permission).where(RolePermission.role_id == role.id))).all() if p in known)
        members = await self._s.scalar(
            select(func.count()).select_from(AdminRole).where(AdminRole.role_id == role.id)) or 0
        return RoleView(role, perms, members)

    async def toggle_role_permission(self, actor_id: int, role_id: int, permission: Permission) -> frozenset[Permission]:
        """Flip one permission of a role, using the full check/lock protocol of set_role_permissions."""
        await self.require(actor_id, Permission.ROLE_MANAGE)
        current = await self._role_permissions(role_id, exclusive=True)
        wanted = current - {permission} if permission in current else current | {permission}
        await self.set_role_permissions(actor_id, role_id, wanted)
        return wanted

    async def toggle_admin_role(self, actor_id: int, admin_id: int, role_id: int) -> bool:
        """Assign the role if missing, revoke it if present. Returns True when it is now assigned."""
        await self.require(actor_id, Permission.ADMIN_MANAGE)
        admin = await self._s.get(Admin, admin_id)
        if admin is None:
            raise NotFound("Administrator not found", fa="⚠️ ادمین پیدا نشد.")
        has = await self._s.scalar(select(AdminRole.role_id).where(
            AdminRole.admin_id == admin.id, AdminRole.role_id == role_id))
        if has is None:
            await self.assign_role(actor_id, admin.telegram_id, role_id)
            return True
        await self.revoke_role(actor_id, admin.telegram_id, role_id)
        return False

    # ---------- internals ----------

    @staticmethod
    def _clean_role_name(name: str) -> str:
        name = " ".join(name.split())
        if not name or len(name) > ROLE_NAME_MAX:
            raise Conflict(f"Role name must be 1-{ROLE_NAME_MAX} characters", fa=f"⚠️ نام نقش باید ۱ تا {ROLE_NAME_MAX} حرف باشد.")
        if name.lower() in RESERVED_ROLE_NAMES:
            raise Conflict("This role name is reserved", fa="⚠️ این نام رزرو شده است.")
        return name

    async def _role_permissions(self, role_id: int, *, exclusive: bool = False) -> frozenset[Permission]:
        """Load a role's permissions while holding a row lock on the role.

        The lock closes the check-then-write window: assigning a role takes a shared lock,
        editing/deleting it takes an exclusive one, so they serialize and the grantability
        check always sees the permissions that will actually be committed.
        """
        locked = await self._s.scalar(
            select(Role.id).where(Role.id == role_id).with_for_update(read=not exclusive)
        )
        if locked is None:
            raise NotFound("Role not found", fa="⚠️ نقش پیدا نشد.")
        rows = await self._s.scalars(
            select(RolePermission.permission).where(RolePermission.role_id == role_id)
        )
        known = {p.value for p in Permission}
        return frozenset(Permission(p) for p in rows.all() if p in known)

    async def _assert_roles_exist(self, role_ids: set[int]) -> None:
        if not role_ids:
            return
        found = set(
            (
                await self._s.scalars(
                    select(Role.id).where(Role.id.in_(role_ids)).order_by(Role.id).with_for_update(read=True)
                )
            ).all()
        )
        if found != role_ids:
            raise NotFound("Role not found", fa="⚠️ نقش پیدا نشد.")

    async def _assert_grantable(self, actor_id: int, wanted: frozenset[Permission]) -> None:
        if self.is_owner(actor_id):
            return
        missing = wanted - await self.permissions_of(actor_id)
        if missing:
            raise PermissionDenied(
                "Cannot grant permissions you do not hold: " + ", ".join(sorted(p.value for p in missing)),
                fa="⛔️ نمی‌توانی دسترسی‌ای را بدهی که خودت نداری.",
            )

    async def _manageable_admin(self, actor_id: int, target_id: int) -> Admin:
        """Load the target admin after checking the actor may manage it."""
        await self.require(actor_id, Permission.ADMIN_MANAGE)
        if actor_id == target_id:
            raise PermissionDenied("You cannot modify your own administrator record", fa="⛔️ نمی‌توانی حساب خودت را تغییر بدهی.")
        if self.is_owner(target_id):
            raise PermissionDenied("The owner cannot be modified", fa="⛔️ مالک قابل تغییر نیست.")
        admin = await self._s.scalar(select(Admin).where(Admin.telegram_id == target_id))
        if admin is None:
            raise NotFound("Administrator not found", fa="⚠️ ادمین پیدا نشد.")
        if not self.is_owner(actor_id):
            target_perms = await self._admin_role_permissions(admin.id)
            if not target_perms <= await self.permissions_of(actor_id):
                raise PermissionDenied("Target has permissions you do not hold", fa="⛔️ این ادمین دسترسی‌هایی دارد که خودت نداری؛ نمی‌توانی او را مدیریت کنی.")
        return admin

    async def _admin_role_permissions(self, admin_id: int) -> frozenset[Permission]:
        """Permissions of an admin from roles, regardless of is_active (hierarchy check)."""
        stmt = (
            select(RolePermission.permission)
            .distinct()
            .join(AdminRole, AdminRole.role_id == RolePermission.role_id)
            .where(AdminRole.admin_id == admin_id)
        )
        known = {p.value for p in Permission}
        return frozenset(Permission(p) for p in (await self._s.scalars(stmt)).all() if p in known)

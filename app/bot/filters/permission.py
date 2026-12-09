from aiogram.filters import BaseFilter
from aiogram.types import TelegramObject

from app.core.permissions import Permission


class HasPermission(BaseFilter):
    """Passes only if the caller holds ALL given permissions.

    This is a convenience gate for handlers. Services re-check permissions themselves,
    so a missing filter can never open a privileged operation.
    """

    def __init__(self, *permissions: Permission) -> None:
        self.permissions = frozenset(permissions)

    async def __call__(
        self, event: TelegramObject, permissions: frozenset[Permission] = frozenset()
    ) -> bool:
        return self.permissions <= permissions


class IsStaff(BaseFilter):
    """Passes for the owner and for active admins holding at least one permission.
    Everyone else falls through silently, so admin screens are invisible to customers."""

    async def __call__(
        self, event: TelegramObject, permissions: frozenset[Permission] = frozenset()
    ) -> bool:
        return bool(permissions)

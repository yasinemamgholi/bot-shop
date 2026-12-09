"""Helpers shared by the admin handler modules."""
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.views import admin as view
from app.core.exceptions import NotFound, PermissionDenied
from app.core.permissions import Permission as P
from app.db.models import ProductVariant
from app.services.admin.catalog import AdminCatalogService
from app.services.rbac import RbacService
from app.utils.message_manager import Screen

CATALOG_READ = frozenset(
    {P.PRODUCT_VIEW, P.PRODUCT_EDIT, P.PRODUCT_CREATE, P.PRODUCT_DELETE, P.INVENTORY_MANAGE}
)


def catalog(session: AsyncSession, rbac: RbacService) -> AdminCatalogService:
    return AdminCatalogService(session, rbac)


def need_any(permissions: frozenset[P], *needed: P) -> None:
    """Cheap UI-level gate. Services re-check against the database on every write."""
    if not permissions & set(needed):
        raise PermissionDenied("missing permission")


async def product_card(
    svc: AdminCatalogService, pid: int, permissions: frozenset[P], notice: str | None = None
) -> Screen:
    product, variants, images = await svc.get_product(pid)
    path = await svc.category_path_names(product.category_id)
    return view.product_card(product, variants, images, path, permissions, notice)


async def variant_of(svc: AdminCatalogService, pid: int, vid: int) -> ProductVariant:
    variant = await svc.get_variant(vid)
    if variant.product_id != pid:
        raise NotFound("variant mismatch", fa="⚠️ مدل پیدا نشد.")
    return variant


async def leave_input(state: FSMContext) -> None:
    """Leave any input/wizard state but keep unrelated data (last list, search query)."""
    await state.set_state(None)
    data = await state.get_data()
    for key in ("wiz", "k", "pid", "vid", "new"):
        data.pop(key, None)
    await state.set_data(data)

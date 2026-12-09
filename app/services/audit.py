from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog


async def record(
    session: AsyncSession,
    *,
    actor_id: int,
    action: str,
    target_type: str | None = None,
    target_id: int | str | None = None,
    old: dict[str, Any] | None = None,
    new: dict[str, Any] | None = None,
    meta: dict[str, Any] | None = None,
) -> None:
    """Append an audit row inside the caller's transaction, so the audit entry and
    the audited change commit or roll back together."""
    session.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=None if target_id is None else str(target_id),
            old_value=old,
            new_value=new,
            meta=meta,
        )
    )
    await session.flush()

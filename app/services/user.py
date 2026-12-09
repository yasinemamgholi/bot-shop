from dataclasses import dataclass

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User


@dataclass(frozen=True, slots=True)
class TelegramProfile:
    telegram_id: int
    first_name: str
    last_name: str | None = None
    username: str | None = None
    language_code: str | None = None


async def register_or_touch(session: AsyncSession, profile: TelegramProfile) -> User:
    """Create the user on first contact, otherwise refresh profile + last activity.

    Single INSERT ... ON CONFLICT statement, so two simultaneous first messages
    cannot create duplicates or raise IntegrityError.
    """
    stmt = insert(User).values(
        telegram_id=profile.telegram_id,
        first_name=profile.first_name,
        last_name=profile.last_name,
        username=profile.username,
        language_code=profile.language_code,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[User.telegram_id],
        set_={
            "first_name": stmt.excluded.first_name,
            "last_name": stmt.excluded.last_name,
            "username": stmt.excluded.username,
            "language_code": stmt.excluded.language_code,
            "last_activity_at": func.now(),
            # The user is writing to us, so the bot is not blocked.
            "is_blocked_bot": False,
        },
    ).returning(User)
    result = await session.execute(stmt, execution_options={"populate_existing": True})
    return result.scalar_one()

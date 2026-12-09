from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    username: Mapped[str | None] = mapped_column(String(64))
    first_name: Mapped[str] = mapped_column(String(256), nullable=False)
    last_name: Mapped[str | None] = mapped_column(String(256))
    # Verified/checkout data, filled later and reused to avoid re-asking.
    full_name: Mapped[str | None] = mapped_column(String(256))
    phone: Mapped[str | None] = mapped_column(String(20))
    language_code: Mapped[str | None] = mapped_column(String(16))
    # Set when Telegram answers Forbidden (user blocked the bot).
    is_blocked_bot: Mapped[bool] = mapped_column(
        Boolean, server_default="false", nullable=False
    )
    # Customer pressed 'stop promotional messages'; order/payment notifications are unaffected.
    broadcast_opt_out: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    is_banned: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

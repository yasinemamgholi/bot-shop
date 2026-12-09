from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func, text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Broadcast(Base):
    __tablename__ = "broadcasts"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_by: Mapped[int] = mapped_column(BigInteger, nullable=False)  # staff telegram id
    audience: Mapped[str] = mapped_column(String(10), nullable=False)  # all | buyers
    text: Mapped[str] = mapped_column(Text, nullable=False)  # plain text, escaped when sent
    photo_file_id: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(10), server_default="sending", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("status IN ('sending', 'done', 'cancelled')", name="status_valid"),
        CheckConstraint("audience IN ('all', 'buyers')", name="audience_valid"),
        # exactly one running broadcast at any time
        Index("uq_broadcasts_one_running", "status", unique=True, postgresql_where=sql_text("status = 'sending'")),
    )


class BroadcastRecipient(Base):
    __tablename__ = "broadcast_recipients"

    id: Mapped[int] = mapped_column(primary_key=True)
    broadcast_id: Mapped[int] = mapped_column(ForeignKey("broadcasts.id", ondelete="CASCADE"), nullable=False)
    telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(10), server_default="pending", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(String(120))

    __table_args__ = (
        CheckConstraint("status IN ('pending', 'sending', 'sent', 'blocked', 'failed', 'skipped')", name="status_valid"),
        Index("uq_broadcast_recipient", "broadcast_id", "telegram_id", unique=True),
        Index("ix_broadcast_recipients_pending", "broadcast_id", "id", postgresql_where=sql_text("status = 'pending'")),
    )

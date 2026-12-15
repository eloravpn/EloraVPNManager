from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)

from src.auto_message.schemas import AutoMessageKind
from src.database import Base


class AutoMessage(Base):
    """Settings: one row per kind, created by the migration."""

    __tablename__ = "auto_message"

    kind = Column(Enum(AutoMessageKind), primary_key=True)
    enabled = Column(Boolean, nullable=False, default=False, server_default="false")
    # no ondelete: an offer chosen for a kind cannot be deleted
    offer_id = Column(Integer, ForeignKey("discount_offer.id"), nullable=True)
    days = Column(Integer, nullable=False)
    repeat_days = Column(Integer, nullable=True)
    daily_limit = Column(Integer, nullable=False)
    message = Column(String(4096), nullable=False)
    modified_by = Column(String(128), nullable=True)
    modified_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AutoMessageSend(Base):
    """What was sent. Also the lock that stops one occasion being sent twice."""

    __tablename__ = "auto_message_send"
    __table_args__ = (
        UniqueConstraint("kind", "user_id", "occasion", name="uq_auto_message_send"),
        Index("ix_auto_message_send_kind_created_at", "kind", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    kind = Column(Enum(AutoMessageKind), nullable=False)
    user_id = Column(Integer, ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    occasion = Column(String(64), nullable=False)
    # no ondelete: a code that was sent cannot disappear
    code_id = Column(
        Integer, ForeignKey("discount_code.id"), nullable=False, index=True
    )
    notification_id = Column(
        Integer,
        ForeignKey("notification.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

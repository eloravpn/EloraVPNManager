from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    text,
)

from src.database import Base


class ActivityLog(Base):
    """One thing that happened. No foreign keys or other constraints: an entry outlives
    what it is about, and must never be the reason that saving an action fails."""

    __tablename__ = "activity_log"
    __table_args__ = (
        Index("ix_activity_log_created_at_id", "created_at", "id"),
        Index("ix_activity_log_kind_created_at_id", "kind", "created_at", "id"),
        Index("ix_activity_log_action_created_at", "action", "created_at"),
        Index("ix_activity_log_user_id_created_at", "user_id", "created_at"),
        *(
            Index(
                f"ix_activity_log_{name}",
                name,
                postgresql_where=text(f"{name} IS NOT NULL"),
            )
            for name in ("order_id", "payment_id", "account_id")
        ),
        # src/activity/service.py searches with this same expression
        Index(
            "ix_activity_log_search",
            text("to_tsvector('simple'::regconfig, search_text)"),
            postgresql_using="gin",
        ).ddl_if(dialect="postgresql"),
    )

    # a plain BigInteger key does not count up on SQLite
    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    kind = Column(String(8), nullable=False)
    action = Column(String(64), nullable=False)
    actor_type = Column(String(16), nullable=False)
    actor_name = Column(String(256), nullable=True)
    user_id = Column(BigInteger, nullable=True)
    user_name = Column(String(256), nullable=True)
    telegram_id = Column(BigInteger, nullable=True)
    order_id = Column(BigInteger, nullable=True)
    payment_id = Column(BigInteger, nullable=True)
    account_id = Column(BigInteger, nullable=True)
    amount = Column(BigInteger, nullable=True)
    result = Column(String(8), nullable=False, default="ok")
    summary = Column(String(500), nullable=False, default="")
    details = Column(JSON(none_as_null=True), nullable=True)
    search_text = Column(Text, nullable=False, default="")

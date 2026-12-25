from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
    true,
    false,
)

from src.database import Base


class AdminRole(str, enum.Enum):
    owner = "owner"
    admin = "admin"


class AdminAccount(Base):
    """Someone who may sign in to the panel. Never deleted: payments and other
    records keep the username as text, so a name must not be used again."""

    __tablename__ = "admin"
    __table_args__ = (
        CheckConstraint("role IN ('owner', 'admin')", name="ck_admin_role"),
        CheckConstraint("telegram_id > 0", name="ck_admin_telegram_id"),
        CheckConstraint(
            "date_format IN ('gregorian', 'jalali')", name="ck_admin_date_format"
        ),
        CheckConstraint("language IN ('en', 'fa')", name="ck_admin_language"),
    )

    id = Column(Integer, primary_key=True)
    username = Column(String(128), nullable=False)
    hashed_password = Column(String(128), nullable=False)
    role = Column(String(16), nullable=False)
    enable = Column(Boolean, nullable=False, default=True, server_default=true())
    must_change_password = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    # raising it ends every session of this admin
    session_version = Column(
        Integer, nullable=False, default=1, server_default=text("1")
    )

    full_name = Column(String(128), nullable=True)
    email_address = Column(String(254), nullable=True)
    phone_number = Column(String(32), nullable=True)
    telegram_id = Column(BigInteger, nullable=True)
    # shown in the panel only: Telegram usernames can change hands
    telegram_username = Column(String(64), nullable=True)

    time_zone = Column(
        String(64), nullable=False, default="Asia/Tehran", server_default="Asia/Tehran"
    )
    date_format = Column(
        String(16), nullable=False, default="jalali", server_default="jalali"
    )
    language = Column(String(8), nullable=False, default="fa", server_default="fa")
    start_page = Column(
        String(32), nullable=False, default="dashboard", server_default="dashboard"
    )
    rows_per_page = Column(
        Integer, nullable=False, default=10, server_default=text("10")
    )
    alert_receipts = Column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    alert_messages = Column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    alert_system = Column(Boolean, nullable=False, default=True, server_default=true())

    last_login_at = Column(DateTime, nullable=True)
    created_at = Column(
        DateTime, nullable=False, default=datetime.utcnow, server_default=func.now()
    )
    modified_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        server_default=func.now(),
    )


Index("ux_admin_username_lower", func.lower(AdminAccount.username), unique=True)
Index("ux_admin_email_lower", func.lower(AdminAccount.email_address), unique=True)
Index("ux_admin_telegram_id", AdminAccount.telegram_id, unique=True)


class AdminLinkCode(Base):
    """A one-time code that links a Telegram account. Only its hash is kept."""

    __tablename__ = "admin_link_code"

    id = Column(Integer, primary_key=True)
    admin_id = Column(Integer, ForeignKey("admin.id"), nullable=False, index=True)
    code_hash = Column(String(64), nullable=False, unique=True)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)


class AdminAuditLog(Base):
    """What admins did. The app only ever adds rows."""

    __tablename__ = "admin_audit_log"
    __table_args__ = (
        Index("ix_admin_audit_log_actor", "actor_id", "action", "created_at"),
        Index("ix_admin_audit_log_created_at", "created_at"),
    )

    id = Column(Integer, primary_key=True)
    created_at = Column(
        DateTime, nullable=False, default=datetime.utcnow, server_default=func.now()
    )
    # empty for the server's own commands and for unknown usernames
    actor_id = Column(Integer, ForeignKey("admin.id"), nullable=True)
    target_id = Column(Integer, ForeignKey("admin.id"), nullable=True)
    action = Column(String(32), nullable=False)
    details = Column(JSON, nullable=True)
    ip = Column(String(64), nullable=True)

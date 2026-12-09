from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, Column, DateTime, Index, Integer, String

from src.database import Base


class BonusAuditLog(Base):
    __tablename__ = "bonus_audit_log"
    id = Column(Integer, primary_key=True, index=True)
    admin_id = Column(BigInteger, nullable=False)
    entity = Column(String(32), nullable=False)
    entity_id = Column(Integer, nullable=False)
    action = Column(String(32), nullable=False)
    old_value = Column(JSON, nullable=True)
    new_value = Column(JSON, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


Index("ix_bonus_audit_log_entity", BonusAuditLog.entity, BonusAuditLog.entity_id)

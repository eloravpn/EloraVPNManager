from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String

from src.database import Base


class Referral(Base):
    __tablename__ = "referral"

    id = Column(Integer, primary_key=True, index=True)
    inviter_id = Column(Integer, ForeignKey("user.id"), nullable=False, index=True)
    friend_id = Column(
        Integer, ForeignKey("user.id"), nullable=False, index=True, unique=True
    )
    status = Column(String(16), nullable=False, default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)
    rewarded_at = Column(DateTime, nullable=True)

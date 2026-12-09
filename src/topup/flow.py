from __future__ import annotations

from sqlalchemy import JSON, BigInteger, Column, DateTime, String

from src.database import Base


class FlowState(Base):
    """Conversation state, one row per chat per role. Helpers arrive in Task 3."""

    __tablename__ = "flow_state"
    chat_id = Column(BigInteger, primary_key=True)
    role = Column(String(8), primary_key=True)  # "customer" | "admin"
    step = Column(String(32), nullable=False)
    payload = Column(JSON, nullable=False, default=dict)
    expires_at = Column(DateTime, nullable=False)

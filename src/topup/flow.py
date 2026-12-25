from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import JSON, BigInteger, Column, DateTime, String, delete
from sqlalchemy.orm import Session

from src.database import Base


class FlowState(Base):
    """Conversation state, one row per chat per role. Helpers arrive in Task 3."""

    __tablename__ = "flow_state"
    chat_id = Column(BigInteger, primary_key=True)
    role = Column(String(8), primary_key=True)  # "customer" | "admin" | "resume"
    step = Column(String(32), nullable=False)
    payload = Column(JSON, nullable=False, default=dict)
    expires_at = Column(DateTime, nullable=False)


TTL = timedelta(minutes=15)
# The customer may transfer the money before sending the receipt, so that step lasts longer.
RECEIPT_TTL = timedelta(hours=24)
# The chosen plan waits for the receipt and then for the admin's decision.
RESUME_TTL = timedelta(days=7)


def _ttl(role: str, step: str) -> timedelta:
    if role == "resume":
        return RESUME_TTL
    return RECEIPT_TTL if (role, step) == ("customer", "UPLOAD_RECEIPT") else TTL


def set_step(
    db: Session, chat_id: int, role: str, step: str, payload: Optional[dict] = None
) -> None:
    row = db.get(FlowState, (chat_id, role)) or FlowState(chat_id=chat_id, role=role)
    row.step = step
    row.payload = {**(row.payload or {}), **(payload or {})}
    row.expires_at = datetime.utcnow() + _ttl(role, step)
    db.merge(row)
    db.commit()


def get_step(db: Session, chat_id: int, role: str) -> Optional[FlowState]:
    row = db.get(FlowState, (chat_id, role))
    if row is None or row.expires_at < datetime.utcnow():
        return None
    return row


def clear(db: Session, chat_id: int, role: str) -> None:
    db.execute(
        delete(FlowState).where(FlowState.chat_id == chat_id, FlowState.role == role)
    )
    db.commit()


def sweep_expired(db: Session) -> int:
    """Run from APScheduler every 5 minutes (already a project dependency)."""
    n = db.execute(
        delete(FlowState).where(FlowState.expires_at < datetime.utcnow())
    ).rowcount
    db.commit()
    return n

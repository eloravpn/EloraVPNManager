from typing import Any, Optional

from sqlalchemy.orm import Session

from src.admins.models import AdminAuditLog


def record(
    db: Session,
    action: str,
    *,
    actor_id: Optional[int] = None,
    target_id: Optional[int] = None,
    details: Optional[Any] = None,
    ip: Optional[str] = None,
) -> None:
    """Adds a row and leaves the commit to the change it describes.

    actor_id and target_id are always ids of admins; ids of anything else go
    into details. Never put a password, link code, token or setting value there.
    """
    db.add(
        AdminAuditLog(
            action=action,
            actor_id=actor_id,
            target_id=target_id,
            details=details,
            ip=ip,
        )
    )


def differences(old: dict, new: dict) -> dict:
    """{name: {"old": ..., "new": ...}} for the values that are not the same."""
    return {
        name: {"old": old.get(name), "new": value}
        for name, value in new.items()
        if old.get(name) != value
    }

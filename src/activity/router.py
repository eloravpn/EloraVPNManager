from datetime import datetime
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from src.activity import service
from src.activity.actions import BOT_ACTIONS, EVENTS
from src.activity.schemas import ActivityAction, ActivityPage
from src.activity.settings import (
    SETTING_KEYS,
    ActivitySettings,
    load_settings,
    save_settings,
)
from src.admins import audit
from src.admins.router import client_address
from src.admins.schemas import Admin
from src.database import get_db
from src.utils.dates import naive_utc

activity_router = APIRouter()


def _number():
    return Query(None, ge=1, le=service.MAX_BIGINT)


@activity_router.get("/activity", response_model=ActivityPage)
def get_activity(
    kind: Optional[Literal["event", "bot"]] = None,
    action: Optional[str] = None,
    actor_type: Optional[Literal["customer", "admin", "system"]] = None,
    result: Optional[Literal["ok", "refused", "failed"]] = None,
    user_id: Optional[int] = _number(),
    order_id: Optional[int] = _number(),
    payment_id: Optional[int] = _number(),
    account_id: Optional[int] = _number(),
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    # PostgreSQL refuses very long words
    q: Optional[str] = Query(None, max_length=200),
    cursor: Optional[str] = Query(None, max_length=60),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    """Newest first. `end_date` is left out. `next` continues after the last item."""
    try:
        items, following = service.search(
            db,
            kind=kind,
            action=action,
            actor_type=actor_type,
            result=result,
            user_id=user_id,
            order_id=order_id,
            payment_id=payment_id,
            account_id=account_id,
            start_date=naive_utc(start_date),
            end_date=naive_utc(end_date),
            q=q,
            cursor=cursor,
            limit=limit,
        )
    except service.BadCursor:
        raise HTTPException(status_code=422, detail="Unknown cursor")
    return {"items": items, "next": following}


@activity_router.get("/activity/actions", response_model=List[ActivityAction])
def get_activity_actions(admin: Admin = Depends(Admin.get_owner)):
    return [
        {"action": action, "label": label, "kind": kind}
        for kind, actions in (("event", EVENTS), ("bot", BOT_ACTIONS))
        for action, label in actions.items()
    ]


@activity_router.get("/activity/settings", response_model=ActivitySettings)
def get_activity_settings(
    db: Session = Depends(get_db), admin: Admin = Depends(Admin.get_owner)
):
    return load_settings(db)


@activity_router.put("/activity/settings", response_model=ActivitySettings)
def put_activity_settings(
    data: ActivitySettings,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
    ip: str = Depends(client_address),
):
    # also in the admins' own activity: the cleanup cannot delete it from there
    changes = audit.differences(load_settings(db).dict(), data.dict(exclude_unset=True))
    if changes:
        audit.record(
            db,
            "settings_changed",
            actor_id=admin.id,
            details={"keys": [SETTING_KEYS[field] for field in changes]},
            ip=ip,
        )
    save_settings(db, data)
    return load_settings(db)

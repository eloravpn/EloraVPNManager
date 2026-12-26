from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from src.admins.schemas import Admin
from src.auto_message import service
from src.auto_message.schemas import (
    AutoMessageKind,
    AutoMessageResponse,
    AutoMessagesResponse,
    AutoMessageTest,
    AutoMessageUpdate,
)
from src.database import get_db

auto_message_router = APIRouter(prefix="/auto-messages", tags=["AutoMessage"])


@auto_message_router.get("", response_model=AutoMessagesResponse)
def list_messages(
    db: Session = Depends(get_db), admin: Admin = Depends(Admin.get_current)
):
    try:
        return service.overview(db)
    except service.AutoMessageError as error:
        raise HTTPException(status_code=404, detail=error.message())


@auto_message_router.put("/{kind}", response_model=dict)
def update_message(
    kind: AutoMessageKind,
    data: AutoMessageUpdate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    try:
        service.update_setting(db, kind, data, admin.username)
    except service.AutoMessageError as error:
        raise HTTPException(status_code=400, detail=error.message())
    return {"ok": True}


@auto_message_router.post("/{kind}/test", response_model=dict)
def test_message(
    kind: AutoMessageKind,
    data: AutoMessageTest,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    try:
        error = service.send_test(
            db, kind, data.message, data.offer_id, chat_id=admin.telegram_id
        )
    except service.AutoMessageError as problem:
        raise HTTPException(status_code=400, detail=problem.message())
    return {"ok": error is None, "error": error}

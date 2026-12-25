from datetime import datetime
from typing import Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Request,
    status,
)
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from src.admins import link, service
from src.admins.models import AdminAccount
from src.admins.schemas import (
    ActivityList,
    Admin,
    AdminCreate,
    AdminList,
    AdminResponse,
    AdminUpdate,
    AdminWithPassword,
    MeResponse,
    PasswordChange,
    PasswordConfirmation,
    ProfileUpdate,
    TelegramLink,
    Token,
)
from src.database import get_db

router = APIRouter()


def client_address(request: Request) -> str:
    return request.client.host[:64] if request.client else "unknown"


# The bots import the app, so everything about them is imported when it is needed.


def _bot_name(db: Session) -> str:
    """Empty when the bot is not set up."""
    from src import telegram
    from src.campaign.invite import bot_user_name

    return bot_user_name(db) if telegram.bot is not None else ""


def _me(db: Session, admin_id: int) -> MeResponse:
    from src.telegram.topup import command_menu

    me = MeResponse.from_orm(service.get_admin(db, admin_id))
    me.telegram_available = bool(_bot_name(db))
    me.payment_bot_url = command_menu.payment_bot_url()
    return me


def _telegram_changed(change: link.LinkChange) -> None:
    from src.telegram.admin import link_notice
    from src.telegram.topup import command_menu

    link_notice.link_changed(change)
    command_menu.refresh_one(change.old_id)


def _refresh_menu(telegram_id: int) -> None:
    from src.telegram.topup import command_menu

    command_menu.refresh_one(telegram_id)


def _create_link(
    db: Session, target: AdminAccount, admin: Admin, password: str, ip: str
) -> TelegramLink:
    bot_name = _bot_name(db)
    if not bot_name:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The Telegram bot is not set up",
        )
    target_id = target.id
    confirmed = service.confirm_password(db, admin.id, password, ip)
    expires_at = datetime.utcnow() + link.CODE_LIFETIME
    code = link.create_code(
        db, target_id, confirmed=(admin.id, confirmed.session_version)
    )
    return TelegramLink(
        url=f"https://t.me/{bot_name}?start=link_{code}", expires_at=expires_at
    )


@router.post("/admin/token", tags=["Admin"], response_model=Token)
def login_for_access_token(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    token = service.sign_in(
        db, form_data.username, form_data.password, client_address(request)
    )
    return Token(access_token=token)


@router.get("/admin/me", tags=["Admin"], response_model=MeResponse)
def get_own_profile(
    db: Session = Depends(get_db), admin: Admin = Depends(Admin.get_signed_in)
):
    return _me(db, admin.id)


@router.put("/admin/me", tags=["Admin"], response_model=MeResponse)
def update_own_profile(
    body: ProfileUpdate,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    service.update_profile(
        db, admin.id, body.dict(exclude_unset=True), ip=client_address(request)
    )
    return _me(db, admin.id)


@router.post("/admin/me/password", tags=["Admin"], response_model=Token)
def change_own_password(
    body: PasswordChange,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_signed_in),
):
    token = service.change_password(
        db,
        admin.id,
        body.current_password,
        body.new_password,
        ip=client_address(request),
    )
    return Token(access_token=token)


@router.post("/admin/me/sign-out-everywhere", tags=["Admin"])
def sign_out_everywhere(
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    service.sign_out_everywhere(db, admin.id, ip=client_address(request))
    return {}


@router.post("/admin/me/telegram-link", tags=["Admin"], response_model=TelegramLink)
def create_own_telegram_link(
    body: PasswordConfirmation,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    target = service.get_admin(db, admin.id)
    return _create_link(
        db, target, admin, body.current_password, client_address(request)
    )


@router.delete("/admin/me/telegram-link", tags=["Admin"], response_model=MeResponse)
def remove_own_telegram_link(
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    change = link.unlink(db, admin.id, actor_id=admin.id, ip=client_address(request))
    background.add_task(_telegram_changed, change)
    return _me(db, admin.id)


@router.get("/admins/", tags=["Admin"], response_model=AdminList)
def get_admins(db: Session = Depends(get_db), admin: Admin = Depends(Admin.get_owner)):
    admins = service.list_admins(db)
    return {"admins": admins, "total": len(admins)}


# above /admins/{admin_id}, which would take "activity" for an id
@router.get("/admins/activity", tags=["Admin"], response_model=ActivityList)
def get_activity(
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    admin_id: Optional[int] = None,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    activity, total = service.list_activity(
        db, offset=offset, limit=limit, admin_id=admin_id
    )
    return {"activity": activity, "total": total}


@router.get("/admins/{admin_id}", tags=["Admin"], response_model=AdminResponse)
def get_admin(
    admin_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    return service.get_admin(db, admin_id)


@router.post("/admins/", tags=["Admin"], response_model=AdminWithPassword)
def create_admin(
    body: AdminCreate,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    ip = client_address(request)
    service.confirm_password(db, admin.id, body.current_password, ip)
    row, password = service.create_admin(
        db, body.dict(exclude={"current_password"}), actor_id=admin.id, ip=ip
    )
    return {"admin": row, "temporary_password": password}


@router.put("/admins/{admin_id}", tags=["Admin"], response_model=AdminResponse)
def update_admin(
    admin_id: int,
    body: AdminUpdate,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    ip = client_address(request)
    fields = body.dict(exclude_unset=True, exclude={"current_password"})
    if "role" in fields:
        if fields["role"] == service.get_admin(db, admin_id).role:
            del fields["role"]
        else:
            service.confirm_password(db, admin.id, body.current_password or "", ip)
    was_enabled = service.get_admin(db, admin_id).enable
    row = service.change_admin(db, admin_id, fields, actor_id=admin.id, ip=ip)
    if row.enable != was_enabled and row.telegram_id is not None:
        background.add_task(_refresh_menu, row.telegram_id)
    return row


@router.post(
    "/admins/{admin_id}/reset-password",
    tags=["Admin"],
    response_model=AdminWithPassword,
)
def reset_password(
    admin_id: int,
    body: PasswordConfirmation,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    ip = client_address(request)
    service.confirm_password(db, admin.id, body.current_password, ip)
    row, password, old_id = service.reset_password(
        db, admin_id, actor_id=admin.id, ip=ip
    )
    if old_id is not None:
        change = link.LinkChange(row.id, row.username, old_id, None)
        background.add_task(_telegram_changed, change)
    return {"admin": row, "temporary_password": password}


@router.post(
    "/admins/{admin_id}/telegram-link", tags=["Admin"], response_model=TelegramLink
)
def create_telegram_link(
    admin_id: int,
    body: PasswordConfirmation,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    target = service.get_admin(db, admin_id)
    return _create_link(
        db, target, admin, body.current_password, client_address(request)
    )


@router.delete(
    "/admins/{admin_id}/telegram-link", tags=["Admin"], response_model=AdminResponse
)
def remove_telegram_link(
    admin_id: int,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    change = link.unlink(db, admin_id, actor_id=admin.id, ip=client_address(request))
    background.add_task(_telegram_changed, change)
    return service.get_admin(db, admin_id)

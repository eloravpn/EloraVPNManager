from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from src.admins import service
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
    Token,
)
from src.database import get_db

router = APIRouter()


def client_address(request: Request) -> str:
    return request.client.host[:64] if request.client else "unknown"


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
    return service.get_admin(db, admin.id)


@router.put("/admin/me", tags=["Admin"], response_model=MeResponse)
def update_own_profile(
    body: ProfileUpdate,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    return service.update_profile(
        db, admin.id, body.dict(exclude_unset=True), ip=client_address(request)
    )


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
    return service.change_admin(db, admin_id, fields, actor_id=admin.id, ip=ip)


@router.post(
    "/admins/{admin_id}/reset-password",
    tags=["Admin"],
    response_model=AdminWithPassword,
)
def reset_password(
    admin_id: int,
    body: PasswordConfirmation,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    ip = client_address(request)
    service.confirm_password(db, admin.id, body.current_password, ip)
    row, password = service.reset_password(db, admin_id, actor_id=admin.id, ip=ip)
    return {"admin": row, "temporary_password": password}

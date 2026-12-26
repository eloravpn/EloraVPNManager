from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.admins import audit
from src.admins.router import client_address
from src.admins.schemas import Admin
from src.database import get_db
from src.referral.settings import (
    SETTING_KEYS,
    ReferralSettings,
    load_settings,
    save_settings,
)

referral_router = APIRouter()


@referral_router.get("/referral/settings", response_model=ReferralSettings)
def get_referral_settings(
    db: Session = Depends(get_db), admin: Admin = Depends(Admin.get_owner)
):
    return load_settings(db)


@referral_router.put("/referral/settings", response_model=ReferralSettings)
def put_referral_settings(
    data: ReferralSettings,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
    ip: str = Depends(client_address),
):
    # Validation happens in the model; invalid input never reaches the DB.
    changes = audit.differences(load_settings(db).dict(), data.dict())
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

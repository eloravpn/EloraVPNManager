from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.admins.schemas import Admin
from src.database import get_db
from src.referral.settings import ReferralSettings, load_settings, save_settings

referral_router = APIRouter()


@referral_router.get("/referral/settings", response_model=ReferralSettings)
def get_referral_settings(
    db: Session = Depends(get_db), admin: Admin = Depends(Admin.get_current)
):
    return load_settings(db)


@referral_router.put("/referral/settings", response_model=ReferralSettings)
def put_referral_settings(
    data: ReferralSettings,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    # Validation happens in the model; invalid input never reaches the DB.
    save_settings(db, data)
    return load_settings(db)

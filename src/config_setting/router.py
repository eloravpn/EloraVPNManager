from fastapi import APIRouter, Depends, HTTPException, Body
from sqlalchemy.orm import Session
from typing import List, Optional

from .schemas import (
    ConfigSettingCreate,
    ConfigSettingResponse,
    ConfigSettingsBulkUpdate,
)
from .service import get_all_setting, get_setting, set_setting, delete_setting
from ..admins import audit
from ..admins.router import client_address
from ..admins.schemas import Admin
from ..database import get_db
from ..activity.settings import SETTING_KEYS as ACTIVITY_KEYS
from ..referral.settings import SETTING_KEYS as REFERRAL_KEYS

router = APIRouter()

# from before admins had accounts; read once, for the first owner
OLD_ADMIN_KEY = "TELEGRAM_ADMIN_ID"


def _refuse_old_admin_key(*keys: str) -> None:
    if OLD_ADMIN_KEY in keys:
        raise HTTPException(
            status_code=400,
            detail="The admin's Telegram account is now set in My profile",
        )


def _save(db: Session, settings: dict, admin: Admin, ip: Optional[str]) -> None:
    _refuse_old_admin_key(*settings)
    # only the names: values include bot tokens
    changed = [key for key, value in settings.items() if get_setting(db, key) != value]
    if changed:
        audit.record(
            db, "settings_changed", actor_id=admin.id, details={"keys": changed}, ip=ip
        )
    for key, value in settings.items():
        set_setting(db, key, value)


@router.get("/settings", response_model=List[ConfigSettingResponse])
async def list_configs(
    db: Session = Depends(get_db), admin: Admin = Depends(Admin.get_owner)
):
    """List all configurations"""
    # the other keys have their own endpoints; the settings tabs post back what this lists
    hidden = {OLD_ADMIN_KEY, *REFERRAL_KEYS.values(), *ACTIVITY_KEYS.values()}
    return [s for s in get_all_setting(db) if s.key not in hidden]


@router.get("/settings/{key}", response_model=ConfigSettingResponse)
async def get_config(
    key: str, db: Session = Depends(get_db), admin: Admin = Depends(Admin.get_owner)
):
    """Get specific configuration"""
    setting = get_setting(db, key)
    if not setting:
        raise HTTPException(status_code=404, detail="Configuration not found")
    return setting


@router.post("/settings")
async def update_config(
    config: ConfigSettingCreate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
    ip: str = Depends(client_address),
):
    """Update or create configuration"""
    _save(db, {config.key: config.value}, admin, ip)
    return {"status": "success", "message": "Configuration Added"}


@router.put("/settings/{key}")
async def update_config(
    config: ConfigSettingCreate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
    ip: str = Depends(client_address),
):
    """Update or create configuration"""
    _save(db, {config.key: config.value}, admin, ip)
    return {"status": "success", "message": "Configuration Added"}


@router.post("/settings/bulk")
async def update_bulk_config(
    configs: ConfigSettingsBulkUpdate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
    ip: str = Depends(client_address),
):
    """Update or create configuration"""
    _save(db, configs.settings, admin, ip)
    return {"status": "success", "message": "Configurations updated"}


@router.delete("/settings/{key}")
async def delete_config(
    key: str,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
    ip: str = Depends(client_address),
):
    """Delete configuration"""
    _refuse_old_admin_key(key)
    audit.record(
        db, "settings_changed", actor_id=admin.id, details={"keys": [key]}, ip=ip
    )
    if not delete_setting(db, key):
        db.rollback()
        raise HTTPException(status_code=404, detail="Configuration not found")
    return {"status": "success", "message": "Configuration deleted"}

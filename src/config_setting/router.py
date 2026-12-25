from fastapi import APIRouter, Depends, HTTPException, Body
from sqlalchemy.orm import Session
from typing import List

from .schemas import (
    ConfigSettingCreate,
    ConfigSettingResponse,
    ConfigSettingsBulkUpdate,
)
from .service import get_all_setting, get_setting, set_setting, delete_setting
from .. import Admin
from ..database import get_db
from ..activity.settings import SETTING_KEYS as ACTIVITY_KEYS
from ..referral.settings import SETTING_KEYS as REFERRAL_KEYS

router = APIRouter()


@router.get("/settings", response_model=List[ConfigSettingResponse])
async def list_configs(
    db: Session = Depends(get_db), admin: Admin = Depends(Admin.get_current)
):
    """List all configurations"""
    # these keys have their own endpoints; the settings tabs post back what this lists
    own_endpoint = {*REFERRAL_KEYS.values(), *ACTIVITY_KEYS.values()}
    return [s for s in get_all_setting(db) if s.key not in own_endpoint]


@router.get("/settings/{key}", response_model=ConfigSettingResponse)
async def get_config(
    key: str, db: Session = Depends(get_db), admin: Admin = Depends(Admin.get_current)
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
    admin: Admin = Depends(Admin.get_current),
):
    """Update or create configuration"""
    set_setting(db, config.key, config.value)
    return {"status": "success", "message": "Configuration Added"}


@router.put("/settings/{key}")
async def update_config(
    config: ConfigSettingCreate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    """Update or create configuration"""
    set_setting(db, config.key, config.value)
    return {"status": "success", "message": "Configuration Added"}


@router.post("/settings/bulk")
async def update_bulk_config(
    configs: ConfigSettingsBulkUpdate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    """Update or create configuration"""
    for key, value in configs.settings.items():
        set_setting(db, key, value)
    return {"status": "success", "message": "Configurations updated"}


@router.delete("/settings/{key}")
async def delete_config(
    key: str, db: Session = Depends(get_db), admin: Admin = Depends(Admin.get_current)
):
    """Delete configuration"""
    if not delete_setting(db, key):
        raise HTTPException(status_code=404, detail="Configuration not found")
    return {"status": "success", "message": "Configuration deleted"}

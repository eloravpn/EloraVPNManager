import re
from datetime import datetime
from typing import Any, List, Optional

import pytz
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel, validator
from sqlalchemy.orm import Session

from src.activity.actor import Actor
from src.admins.models import AdminAccount, AdminRole
from src.database import get_db
from src.utils.jwt import get_admin_payload

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/admin/token")  # Admin view url


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class Admin(BaseModel):
    """The signed-in admin, read from the database on every request."""

    id: int = 0
    username: str
    role: AdminRole = AdminRole.admin
    telegram_id: Optional[int] = None
    must_change_password: bool = False

    class Config:
        orm_mode = True

    @classmethod
    def get_signed_in(
        cls, db: Session = Depends(get_db), token: str = Depends(oauth2_scheme)
    ) -> "Admin":
        """Also lets someone with a temporary password in: only for reading one's
        own profile and changing one's own password."""
        payload = get_admin_payload(token)
        row = payload and db.get(AdminAccount, payload["id"], populate_existing=True)
        if not row or not row.enable or row.session_version != payload["version"]:
            # Returning None here would let the request through the dependency.
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Could not validate credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return cls.from_orm(row)

    @classmethod
    def get_current(
        cls, db: Session = Depends(get_db), token: str = Depends(oauth2_scheme)
    ) -> "Admin":
        admin = cls.get_signed_in(db=db, token=token)
        # endpoints share this session: their log entries name the admin
        db.info["actor"] = Actor("admin", admin.username)
        if admin.must_change_password:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="password_change_required",
            )
        return admin

    @classmethod
    def get_owner(
        cls, db: Session = Depends(get_db), token: str = Depends(oauth2_scheme)
    ) -> "Admin":
        admin = cls.get_current(db=db, token=token)
        if admin.role != AdminRole.owner:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only owners can do this",
            )
        return admin


START_PAGES = (
    "dashboard",
    "users",
    "accounts",
    "orders",
    "payments",
    "transactions",
    "reports",
    "services",
    "discounts",
    "notifications",
    "campaigns",
    "auto-messages",
    "zones",
    "hosts",
    "inbounds",
    "inbounds/configs",
    "activity",
    "admins",
    "settings",
    "help",
)
ROWS_PER_PAGE = (10, 20, 30)


def _clean_text(value: Optional[str]) -> Optional[str]:
    """Trimmed; None for an empty text."""
    if value is None:
        return None
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:  # half of a surrogate pair, possible in JSON
        raise ValueError("contains a character that cannot be used")
    if "\0" in value:
        raise ValueError("contains a character that cannot be used")
    return value.strip() or None


def _not_null(value):
    if value is None:
        raise ValueError("must not be empty")
    return value


def checked_username(value: str) -> str:
    """For new admins only: names from before this rule stay as they are."""
    if not re.fullmatch(r"[A-Za-z0-9._-]{3,64}", value):
        raise ValueError(
            "must have 3 to 64 characters: English letters, digits, '.', '_', '-'"
        )
    return value


class _Request(BaseModel):
    class Config:
        extra = "forbid"  # a profile must never carry a role
        use_enum_values = True


class _Contact(_Request):
    full_name: Optional[str]
    email_address: Optional[str]
    phone_number: Optional[str]

    _clean = validator("full_name", "email_address", "phone_number", allow_reuse=True)(
        _clean_text
    )

    @validator("full_name")
    def name_fits(cls, value):
        return _at_most(value, 128)

    @validator("phone_number")
    def phone_fits(cls, value):
        return _at_most(value, 32)

    @validator("email_address")
    def email_is_plausible(cls, value):
        if value and not re.fullmatch(r"[^@\s]+@[^@\s]+", value):
            raise ValueError("is not an email address")
        return _at_most(value, 254)


def _at_most(value: Optional[str], length: int) -> Optional[str]:
    if value and len(value) > length:
        raise ValueError(f"must have at most {length} characters")
    return value


class ProfileUpdate(_Contact):
    time_zone: Optional[str]
    date_format: Optional[str]
    language: Optional[str]
    start_page: Optional[str]
    rows_per_page: Optional[int]
    alert_receipts: Optional[bool]
    alert_messages: Optional[bool]
    alert_system: Optional[bool]

    _required = validator(
        "time_zone",
        "date_format",
        "language",
        "start_page",
        "rows_per_page",
        "alert_receipts",
        "alert_messages",
        "alert_system",
        allow_reuse=True,
    )(_not_null)

    @validator("time_zone")
    def zone_exists(cls, value):
        if value not in pytz.all_timezones_set:
            raise ValueError("is not a time zone")
        return value

    @validator("date_format", "language", "start_page", "rows_per_page")
    def is_a_choice(cls, value, field):
        choices = {
            "date_format": ("gregorian", "jalali"),
            "language": ("en", "fa"),
            "start_page": START_PAGES,
            "rows_per_page": ROWS_PER_PAGE,
        }[field.name]
        if value not in choices:
            raise ValueError(f"must be one of {', '.join(map(str, choices))}")
        return value


class PasswordChange(_Request):
    current_password: str
    new_password: str


class PasswordConfirmation(_Request):
    current_password: str


class AdminCreate(_Contact):
    username: str
    role: AdminRole
    current_password: str

    _username = validator("username", allow_reuse=True)(checked_username)


class AdminUpdate(_Contact):
    role: Optional[AdminRole]
    enable: Optional[bool]
    current_password: Optional[str]

    _required = validator("role", "enable", allow_reuse=True)(_not_null)


class AdminResponse(BaseModel):
    id: int
    username: str
    role: AdminRole
    enable: bool
    must_change_password: bool
    full_name: Optional[str]
    email_address: Optional[str]
    phone_number: Optional[str]
    telegram_id: Optional[int]
    telegram_username: Optional[str]
    last_login_at: Optional[datetime]
    created_at: datetime

    class Config:
        orm_mode = True


class MeResponse(AdminResponse):
    time_zone: str
    date_format: str
    language: str
    start_page: str
    rows_per_page: int
    alert_receipts: bool
    alert_messages: bool
    alert_system: bool
    modified_at: datetime
    telegram_available: bool = False
    payment_bot_url: Optional[str]


class TelegramLink(BaseModel):
    url: str
    expires_at: datetime


class AdminWithPassword(BaseModel):
    admin: AdminResponse
    temporary_password: str


class AdminList(BaseModel):
    admins: List[AdminResponse]
    total: int


class ActivityRow(BaseModel):
    id: int
    created_at: datetime
    actor: Optional[str]
    target: Optional[str]
    action: str
    details: Optional[Any]
    ip: Optional[str]


class ActivityList(BaseModel):
    activity: List[ActivityRow]
    total: int

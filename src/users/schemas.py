import secrets
import string
from datetime import datetime
from typing import List, TYPE_CHECKING, Optional

from passlib.context import CryptContext
from pydantic import BaseModel, validator

from src.accounts.schemas import AccountResponse

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class UserBase(BaseModel):
    username: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    description: Optional[str] = None
    telegram_chat_id: Optional[int] = None
    telegram_username: Optional[str] = None
    phone_number: Optional[str] = None
    email_address: Optional[str] = None
    enable: bool = True
    banned: bool = False
    force_join_channel: bool = True

    @validator("username")
    def validate_username(cls, username: str):
        if not username:
            raise ValueError("Username can not be null")

        return username


class UserCreate(UserBase):
    password: Optional[str] = None
    referral_user_id: Optional[int]

    @property
    def hashed_password(self):
        return pwd_context.hash(self.password)

    @classmethod
    def generate_password(cls, length: int = 12) -> str:
        chars = string.ascii_letters + string.digits + "!@#$%^&*"
        return "".join(secrets.choice(chars) for _ in range(length))

    @validator("password")
    def validate_password(cls, password: str = None):
        if password is None:
            return cls.generate_password()
        if len(password) < 8:
            raise ValueError("Password must be at least 8 characters long")
        return password


class UserModify(UserBase):
    id: int


class UserResponse(UserBase):
    id: int
    balance: Optional[int] = 0
    balance_readable: Optional[str] = 0
    accounts: List["AccountResponse"] = {}
    created_at: datetime
    modified_at: datetime
    full_name: str
    referral_user_id: Optional[int] = None

    # Aggregates, filled by service.attach_user_stats (None when not computed).
    total_accounts: Optional[int] = None
    active_accounts: Optional[int] = None
    invited_count: Optional[int] = None
    bonus_total: Optional[int] = None
    total_paid: Optional[int] = None
    total_spent: Optional[int] = None
    orders_count: Optional[int] = None
    last_order_at: Optional[datetime] = None
    referrer_name: Optional[str] = None

    def dict(cls, *args, **kwargs):
        return super().dict(*args, **kwargs)

    class Config:
        orm_mode = True


class UsersResponse(BaseModel):
    users: List[UserResponse]
    total: int


class UserLookup(BaseModel):
    """A row of the panel's user picker: no accounts, no aggregates."""

    id: int
    username: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    telegram_username: Optional[str] = None
    phone_number: Optional[str] = None
    balance: Optional[int] = 0
    enable: Optional[bool] = True
    banned: Optional[bool] = False

    class Config:
        orm_mode = True


class UserLookupResponse(BaseModel):
    users: List[UserLookup]


class UserSegmentsResponse(BaseModel):
    all: int = 0
    active: int = 0
    debt: int = 0
    balance: int = 0
    referrers: int = 0
    no_accounts: int = 0
    new: int = 0
    disabled: int = 0

from datetime import datetime, timezone
from enum import Enum
from typing import List, Union, Optional
from uuid import uuid4

from pydantic import BaseModel, validator, Field, conint

from src import config


class AccountUsedTrafficResponse(BaseModel):
    account_id: int
    download: Union[int, None] = 0
    upload: Union[int, None] = 0


class AccountUsedTrafficReportResponse(BaseModel):
    account_id: int = 0
    count: int = 0
    date: datetime
    download: Union[int, None] = 0
    upload: Union[int, None] = 0


class AccountUedTrafficTrunc(str, Enum):
    HOUR = "hour"
    DAY = "day"
    MONTH = "month"
    YEAR = "year"


class AccountBase(BaseModel):
    user_id: int
    # TODO: due to a circular import
    # user: Optional["UserResponse"]
    uuid: str = Field(default_factory=lambda: str(uuid4()))
    ip_limit: Optional[int] = 0
    data_limit: int
    email: str
    service_title: Optional[str] = None
    user_title: Optional[str] = None
    enable: bool
    expired_at: Union[datetime, str] = None
    started_at: Union[datetime, str] = None

    @validator("uuid")
    def validate_uuid(cls, uuid: str):
        if not uuid:
            raise ValueError("UUID can not be null")
        # else:
        #     UUID(uuid, version=4)

        return uuid

    @validator("email")
    def validate_email(cls, email: str):
        if not email:
            raise ValueError("Email can not be null")

        return email


DATA_LIMIT_MAX = 2**63 - 1  # BigInteger column
IP_LIMIT_MAX = 2**31 - 1  # Integer column


class AccountInput(AccountBase):
    """Request-only bounds; AccountResponse keeps AccountBase so legacy rows still serialize."""

    ip_limit: Optional[conint(ge=0, le=IP_LIMIT_MAX)] = 0
    data_limit: conint(ge=0, le=DATA_LIMIT_MAX)
    expired_at: Optional[datetime] = None
    started_at: Optional[datetime] = None

    @validator("expired_at", "started_at")
    def to_naive_utc(cls, value: Optional[datetime]):
        # Columns are naive UTC; an aware value would be shifted by the DB session timezone.
        if value is not None and value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value


class AccountCreate(AccountInput):
    host_zone_id: int
    user_id: int


class AccountModify(AccountInput):
    id: int
    host_zone_id: int


# from src.users.schemas import UserResponse
class AccountResponse(AccountBase):
    id: int
    host_zone_id: int
    used_traffic: Optional[int] = 0
    used_traffic_percent: float
    created_at: datetime
    modified_at: datetime
    full_name: str
    subscription_url: str
    # these columns allow NULL; AccountInput checks what is written
    data_limit: Optional[int] = None

    @property
    def is_test(self) -> bool:
        # as Account.is_test: the bot reads these copies, not rows, via UserResponse
        return self.email.startswith(config.TEST_ACCOUNT_EMAIL_PREFIX)

    @validator("used_traffic_percent")
    def used_traffic_percent_check(cls, v):
        return round(v, 2)

    def dict(cls, *args, **kwargs):
        return super().dict(*args, **kwargs)

    class Config:
        orm_mode = True


class AccountsResponse(BaseModel):
    accounts: List[AccountResponse]
    total: int


class AccountsReport(BaseModel):
    active: Union[int, None] = 0
    total: Union[int, None] = 0

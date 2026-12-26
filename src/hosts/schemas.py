from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field, root_validator, validator


class HostType(str, Enum):
    # default = "X-UI-MHSANAEI"
    x_ui_sanaei = "X-UI-MHSANAEI"
    x_ui_kafka = "X-UI-FRANZKAFKAYU"


class HostZoneBase(BaseModel):
    name: str
    description: str
    max_account: int
    enable: bool


class HostZoneCreate(HostZoneBase):
    pass


class HostZoneModify(HostZoneBase):
    id: int


class HostZoneResponse(HostZoneBase):
    id: int
    created_at: datetime
    modified_at: datetime

    def dict(cls, *args, **kwargs):
        return super().dict(*args, **kwargs)

    class Config:
        orm_mode = True


class HostZonesResponse(BaseModel):
    host_zones: List[HostZoneResponse]
    total: int


class Host(BaseModel):
    host_zone_id: int
    name: str
    domain: str
    port: int
    username: str
    ip: str
    api_path: str
    enable: bool
    master: bool
    type: HostType = HostType.x_ui_sanaei


class HostConnection(BaseModel):
    """What the x-ui client needs to sign in. Internal: never an API response."""

    id: Optional[int]
    name: str = ""
    domain: str = ""
    ip: str = ""
    port: int
    username: str = ""
    password: str = Field("", repr=False)
    api_path: str = ""
    master: bool = False
    type: HostType = HostType.x_ui_sanaei

    @validator("name", "domain", "ip", "username", "password", "api_path", pre=True)
    def empty_text(cls, value):
        return "" if value is None else value

    @property
    def address(self) -> str:
        return self.domain or self.ip

    class Config:
        orm_mode = True


class HostCheckRequest(HostConnection):
    password: Optional[str] = Field(None, repr=False)


class HostResponse(Host):
    id: int
    has_password: bool
    host_zone: HostZoneResponse
    last_contact_at: Optional[datetime]
    last_error: Optional[str]
    created_at: datetime
    modified_at: datetime

    def dict(cls, *args, **kwargs):
        return super().dict(*args, **kwargs)

    class Config:
        orm_mode = True


class HostCreate(Host):
    password: str = Field(..., repr=False)

    @validator("name")
    def validate_name(cls, name: str):
        if not name:
            raise ValueError("Name can not be null")

        return name


class HostModify(Host):
    id: int
    password: Optional[str] = Field(None, repr=False)

    @validator("name")
    def validate_name(cls, name: str):
        if not name:
            raise ValueError("Name can not be null")

        return name


class HostsResponse(BaseModel):
    hosts: List[HostResponse]
    total: int

import re
from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field, root_validator, validator

from src.topup.bonus import DIGITS


class OfferKind(str, Enum):
    shared = "shared"
    personal = "personal"


class DiscountType(str, Enum):
    percent = "percent"
    fixed = "fixed"


class OfferStatus(str, Enum):
    scheduled = "scheduled"
    active = "active"
    ended = "ended"
    used_up = "used_up"
    paused = "paused"


class DiscountReason(str, Enum):
    not_found = "not_found"
    paused = "paused"
    not_started = "not_started"
    ended = "ended"
    used_up = "used_up"
    already_used = "already_used"
    wrong_service = "wrong_service"
    order_too_low = "order_too_low"
    order_too_high = "order_too_high"
    first_purchase_only = "first_purchase_only"
    purchase_count = "purchase_count"
    total_spent = "total_spent"
    balance = "balance"
    member_days = "member_days"
    channel_required = "channel_required"
    channel_unknown = "channel_unknown"
    not_with_service_discount = "not_with_service_discount"
    free_service = "free_service"


CODE_PATTERN = r"[A-Z0-9_-]{4,32}"
CHANNEL_PATTERN = r"[A-Za-z][A-Za-z0-9_]{4,31}"
_CHANNEL_PREFIX = re.compile(r"^(?:https?://)?(?:www\.)?t\.me/", re.IGNORECASE)

MAX_AMOUNT = 10**12  # Toman, fits BigInteger
MAX_COUNT = 10**9  # fits Integer

# (minimum field, maximum field): the maximum may not be below the minimum
RANGES = (
    ("min_order_amount", "max_order_amount"),
    ("min_total_spent", "max_total_spent"),
    ("min_purchases", "max_purchases"),
    ("min_balance", "max_balance"),
    ("min_member_days", "max_member_days"),
)


def normalize_code(text: str) -> str:
    return text.strip().translate(DIGITS).upper()


def _amount():
    return Field(None, ge=0, le=MAX_AMOUNT)


def _count():
    return Field(None, ge=0, le=MAX_COUNT)


class OfferCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    kind: OfferKind
    discount_type: DiscountType
    discount_value: int = Field(..., ge=1, le=MAX_AMOUNT)
    max_discount: Optional[int] = Field(None, ge=1, le=MAX_AMOUNT)

    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    all_services: bool = True
    service_ids: List[int] = []

    min_order_amount: Optional[int] = _amount()
    max_order_amount: Optional[int] = _amount()
    min_total_spent: Optional[int] = _amount()
    max_total_spent: Optional[int] = _amount()
    min_purchases: Optional[int] = _count()
    max_purchases: Optional[int] = _count()
    min_balance: Optional[int] = _amount()
    max_balance: Optional[int] = _amount()
    min_member_days: Optional[int] = Field(None, ge=0, le=36500)
    max_member_days: Optional[int] = Field(None, ge=0, le=36500)
    channel: Optional[str] = None
    stacks_with_service_discount: bool = True

    max_uses: Optional[int] = Field(None, ge=1, le=MAX_COUNT)
    max_uses_per_user: int = Field(1, ge=1, le=MAX_COUNT)
    valid_days: Optional[int] = Field(None, ge=1, le=3650)
    code: Optional[str] = None

    @validator("name")
    def _name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("name is empty")
        return value

    @validator("starts_at", "ends_at")
    def _naive_utc(cls, value):
        if value is not None and value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    @validator("service_ids")
    def _service_ids(cls, value):
        if any(item < 1 for item in value):
            raise ValueError("bad service id")
        return list(dict.fromkeys(value))

    @validator("channel")
    def _channel(cls, value):
        if value is None or not value.strip():
            return None
        name = _CHANNEL_PREFIX.sub("", value.strip()).rstrip("/")
        name = name[1:] if name.startswith("@") else name
        if not re.fullmatch(CHANNEL_PATTERN, name):
            raise ValueError("channel must be a public channel name or t.me link")
        return name

    @validator("code")
    def _code(cls, value):
        if value is None or not value.strip():
            return None
        value = normalize_code(value)
        if not re.fullmatch(CODE_PATTERN, value):
            raise ValueError("code needs 4-32 letters, digits, _ or -")
        return value

    @root_validator(skip_on_failure=True)
    def _rules(cls, values):
        if values["discount_type"] == DiscountType.percent:
            if values["discount_value"] > 100:
                raise ValueError("percent must be between 1 and 100")
        elif values.get("max_discount") is not None:
            raise ValueError("a fixed discount has no maximum")

        for low, high in RANGES:
            if (
                values.get(low) is not None
                and values.get(high) is not None
                and values[high] < values[low]
            ):
                raise ValueError(f"{high} is below {low}")

        starts, ends = values.get("starts_at"), values.get("ends_at")
        if starts is not None and ends is not None and ends <= starts:
            raise ValueError("ends_at must be after starts_at")

        if values["kind"] == OfferKind.shared:
            if not values.get("code"):
                raise ValueError("a shared offer needs a code")
            if values.get("valid_days") is not None:
                raise ValueError("valid_days is for personal offers")
        else:
            if values.get("code"):
                raise ValueError("a personal offer has no code")
            values["max_uses_per_user"] = 1

        if values["all_services"]:
            values["service_ids"] = []
        elif not values["service_ids"]:
            raise ValueError("choose at least one service")
        return values


class OfferUpdate(OfferCreate):
    """Same body as create; kind and code text must match the stored ones."""

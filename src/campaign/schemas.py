import html
import re
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, Field, root_validator, validator


class CampaignSegment(str, Enum):
    all = "all"
    active = "active"
    has_balance = "has_balance"
    expired_recently = "expired_recently"
    expiring_soon = "expiring_soon"
    never_bought = "never_bought"
    lapsed_buyers = "lapsed_buyers"


SEGMENTS_WITH_DAYS = {
    CampaignSegment.expired_recently,
    CampaignSegment.expiring_soon,
    CampaignSegment.lapsed_buyers,
}


class CampaignStatus(str, Enum):
    sending = "sending"
    completed = "completed"
    canceled = "canceled"


TEXT_LIMIT = 4096
CAPTION_LIMIT = 1024
NAME_MAX = 32
PLACEHOLDER = "{first_name}"
# a name is at most 32 non-BMP characters: 64 UTF-16 units once visible
NAME_UNITS = NAME_MAX * 2
# html.escape turns one character into at most 6 (&quot;), and the DB column is 4096
ESCAPED_NAME_MAX = NAME_MAX * 6
MAX_URL_LENGTH = 2048
# a shared code is 4-32 characters; a personal one is 8
CODE_PLACEHOLDER = "{discount_code}"
CODE_MAX = 32
USE_CODE_DATA = "dc:use:" + CODE_PLACEHOLDER
ROW_LIMIT = 8
BUTTON_LIMIT = 100
ALLOWED_LINK_SCHEMES = ("http", "https", "tg")

_TAG_RE = re.compile(r"<[^>]*>")


def visible_length(text: str) -> int:
    """Telegram-visible length: tags stripped first, then entities decoded.

    Unescaping first would turn "&lt;b&gt;" into a tag that then gets stripped.
    Counted in UTF-16 code units, which is what Telegram counts.
    """
    stripped = html.unescape(_TAG_RE.sub("", text))
    return len(stripped.encode("utf-16-le")) // 2


def _check_url(value: Optional[str], schemes, label: str) -> Optional[str]:
    if value is None:
        return value
    parsed = urlparse(value)
    if parsed.scheme not in schemes or not parsed.netloc:
        raise ValueError(f"{label} must be {', '.join(schemes)} with a host")
    if len(value) > MAX_URL_LENGTH:
        raise ValueError(f"{label} must be at most {MAX_URL_LENGTH} characters")
    return value


class CampaignButton(BaseModel):
    text: str = Field(..., min_length=1, max_length=64)
    url: Optional[str] = None
    callback_data: Optional[str] = None

    @validator("url")
    def _url_scheme(cls, value):
        return _check_url(value, ALLOWED_LINK_SCHEMES, "url")

    @validator("callback_data")
    def _callback_bytes(cls, value):
        if value is not None and len(value.encode("utf-8")) > 64:
            raise ValueError("callback_data must be at most 64 bytes")
        return value

    @root_validator(skip_on_failure=True)
    def _exactly_one_target(cls, values):
        if bool(values.get("url")) == bool(values.get("callback_data")):
            raise ValueError("a button needs exactly one of url or callback_data")
        return values


class CampaignContent(BaseModel):
    message: str = Field(..., min_length=1, max_length=TEXT_LIMIT)
    keyboard: Optional[List[List[CampaignButton]]] = None
    photo_url: Optional[str] = None
    discount_offer_id: Optional[int] = None

    @validator("photo_url")
    def _photo_scheme(cls, value):
        return _check_url(value, ("http", "https"), "photo_url")

    @validator("keyboard")
    def _keyboard_limits(cls, rows):
        if rows is None:
            return rows
        if any(len(row) == 0 for row in rows):
            raise ValueError("keyboard rows cannot be empty")
        if any(len(row) > ROW_LIMIT for row in rows):
            raise ValueError(f"at most {ROW_LIMIT} buttons per row")
        if sum(len(row) for row in rows) > BUTTON_LIMIT:
            raise ValueError(f"at most {BUTTON_LIMIT} buttons in total")
        return rows

    @root_validator(skip_on_failure=True)
    def _code_placeholder(cls, values):
        has_offer = values.get("discount_offer_id") is not None
        in_message = CODE_PLACEHOLDER in values["message"]
        if has_offer and not in_message:
            raise ValueError(f"the message must contain {CODE_PLACEHOLDER}")
        if not has_offer and in_message:
            raise ValueError(f"{CODE_PLACEHOLDER} needs a discount offer")
        for row in values.get("keyboard") or []:
            for button in row:
                # only the use button is filled; anywhere else it would go out as text
                if CODE_PLACEHOLDER in button.text or CODE_PLACEHOLDER in (
                    button.url or ""
                ):
                    raise ValueError(
                        f"{CODE_PLACEHOLDER} is only allowed in the use-code button"
                    )
                data = button.callback_data
                if data is not None and CODE_PLACEHOLDER in data:
                    if data != USE_CODE_DATA or not has_offer:
                        raise ValueError(
                            f"{CODE_PLACEHOLDER} is only allowed as {USE_CODE_DATA} with a discount offer"
                        )
        return values

    @root_validator(skip_on_failure=True)
    def _visible_limit(cls, values):
        message = values["message"]
        placeholders = message.count(PLACEHOLDER)
        codes = message.count(CODE_PLACEHOLDER)
        raw_after_escape = (
            len(message)
            + placeholders * (ESCAPED_NAME_MAX - len(PLACEHOLDER))
            + codes * (CODE_MAX - len(CODE_PLACEHOLDER))
        )
        if raw_after_escape > TEXT_LIMIT:
            raise ValueError(f"message is longer than {TEXT_LIMIT} characters")
        limit = CAPTION_LIMIT if values.get("photo_url") else TEXT_LIMIT
        limit -= placeholders * NAME_UNITS + codes * CODE_MAX
        if visible_length(message) > limit:
            raise ValueError(f"message is longer than {limit} visible characters")
        return values


def _check_segment_days(values):
    segment = values.get("segment")
    days = values.get("segment_days")
    if segment in SEGMENTS_WITH_DAYS:
        if days is None or not 1 <= days <= 365:
            raise ValueError("segment_days must be between 1 and 365")
    else:
        values["segment_days"] = None
    return values


class CampaignCreate(CampaignContent):
    name: str = Field(..., min_length=1, max_length=128)
    segment: CampaignSegment
    segment_days: Optional[int] = None

    @root_validator(skip_on_failure=True)
    def _segment_days(cls, values):
        return _check_segment_days(values)


class SegmentCountRequest(BaseModel):
    segment: CampaignSegment
    segment_days: Optional[int] = None

    @root_validator(skip_on_failure=True)
    def _segment_days(cls, values):
        return _check_segment_days(values)


class CampaignResponse(BaseModel):
    id: int
    name: str
    segment: CampaignSegment
    segment_days: Optional[int] = None
    message: str
    keyboard: Optional[list] = None
    photo_url: Optional[str] = None
    discount_offer_id: Optional[int] = None
    status: CampaignStatus
    total_recipients: int
    created_by: str
    created_at: Optional[datetime] = None
    modified_at: Optional[datetime] = None
    counts: Dict[str, int] = {}

    class Config:
        orm_mode = True


class CampaignsResponse(BaseModel):
    campaigns: List[CampaignResponse]
    total: int

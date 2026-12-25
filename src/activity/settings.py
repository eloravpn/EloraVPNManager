from pydantic import BaseModel, StrictInt, validator
from sqlalchemy.orm import Session

from src.config_setting import service as config_setting_service
from src.logger import logger

SETTING_KEYS = {"bot_days": "ACTIVITY_BOT_DAYS", "event_days": "ACTIVITY_EVENT_DAYS"}
MIN_DAYS, MAX_DAYS = 7, 3650


class ActivitySettings(BaseModel):
    """How many days entries are kept; 0 is forever."""

    bot_days: StrictInt = 90
    event_days: StrictInt = 730

    @validator("bot_days", "event_days")
    def _in_range(cls, days):
        if days != 0 and not MIN_DAYS <= days <= MAX_DAYS:
            raise ValueError(f"must be 0, or from {MIN_DAYS} to {MAX_DAYS}")
        return days


def load_settings(db: Session) -> ActivitySettings:
    """A missing or wrong stored value is the default: it must never delete more."""
    values = {}
    for field, key in SETTING_KEYS.items():
        stored = config_setting_service.get_setting(db, key)
        if stored is None:
            continue
        try:
            days = int(str(stored))
        except ValueError:
            days = -1
        if days != 0 and days < MIN_DAYS:
            logger.warning(f"{key} is not a number of days: using the default")
            continue
        values[field] = min(days, MAX_DAYS)
    return ActivitySettings(**values)


def save_settings(db: Session, settings: ActivitySettings) -> None:
    for field in settings.__fields_set__:  # a period that was not sent stays
        key = SETTING_KEYS[field]
        config_setting_service.set_setting(db, key, getattr(settings, field))

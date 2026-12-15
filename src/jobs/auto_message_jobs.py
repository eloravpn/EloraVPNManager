from datetime import datetime
from typing import Optional

import pytz

from src import config, scheduler
from src.auto_message import service as auto_service
from src.auto_message.schemas import AutoMessageKind
from src.database import GetDB
from src.logger import logger

TEHRAN = pytz.timezone("Asia/Tehran")
FIRST_HOUR, LAST_HOUR = 10, 21  # sends from 10:00 to 21:59 Tehran time


def run_auto_messages(now: Optional[datetime] = None):
    """The kinds that are not part of the expiry reminder. `now` is naive UTC."""
    now = now or datetime.utcnow()
    # checked here as well as in the trigger: nobody gets a promotion at night
    hour = pytz.utc.localize(now).astimezone(TEHRAN).hour
    if not FIRST_HOUR <= hour <= LAST_HOUR:
        return

    for kind in (AutoMessageKind.test_to_paid, AutoMessageKind.win_back):
        try:
            with GetDB() as db:
                count = auto_service.run(db, kind, now=now)
            logger.info(f"auto message {kind.value}: {count} queued")
        except Exception as error:
            # one kind failing must not stop the other
            logger.error(f"auto message {kind.value} failed: {error}")


if config.ENABLE_NOTIFICATION_JOBS:
    scheduler.add_job(
        func=run_auto_messages,
        max_instances=1,
        trigger="cron",
        hour=f"{FIRST_HOUR}-{LAST_HOUR}",
        minute=0,
        timezone=TEHRAN,
    )

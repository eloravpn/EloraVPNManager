from datetime import datetime, timedelta
from typing import Optional

import pytz
from sqlalchemy import delete, select

from src import scheduler
from src.activity.actor import as_job
from src.activity.models import ActivityLog
from src.activity.service import record
from src.activity.settings import load_settings
from src.database import GetDB
from src.logger import logger

TEHRAN = pytz.timezone("Asia/Tehran")
BATCH = 5000  # a commit after each, so no lock is held for long


def _delete_older(db, kind: str, cutoff: datetime) -> int:
    old = (
        select(ActivityLog.id)
        .where(ActivityLog.kind == kind, ActivityLog.created_at < cutoff)
        .order_by(ActivityLog.created_at, ActivityLog.id)
        .limit(BATCH)
    )
    total = 0
    while True:
        deleted = db.execute(
            delete(ActivityLog)
            .where(ActivityLog.id.in_(old))
            .execution_options(synchronize_session=False)
        ).rowcount
        db.commit()
        total += deleted
        if deleted < BATCH:
            return total


@as_job("activity cleanup")
def clean_activity_log(now: Optional[datetime] = None) -> None:
    """Delete entries older than the periods in Settings. `now` is naive UTC."""
    now = now or datetime.utcnow()
    try:
        with GetDB() as db:
            settings = load_settings(db)
            counts = {"bot": 0, "event": 0}
            for kind, days in (
                ("bot", settings.bot_days),
                ("event", settings.event_days),
            ):
                if days:
                    counts[kind] = _delete_older(db, kind, now - timedelta(days=days))
            if any(counts.values()):
                record(
                    db,
                    "log.cleaned",
                    summary=f"Deleted {counts['bot']:,} bot entries and "
                    f"{counts['event']:,} business events",
                    details=counts,
                )
                db.commit()
    except Exception as error:
        logger.error(f"activity cleanup failed: {type(error).__name__}")


scheduler.add_job(
    func=clean_activity_log,
    max_instances=1,
    trigger="cron",
    hour=3,
    minute=30,
    timezone=TEHRAN,
)

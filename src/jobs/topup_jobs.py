from src import scheduler
from src.database import GetDB
from src.logger import logger
from src.topup import flow


def run_topup_sweeper() -> None:
    """Delete expired conversation states, so abandoned top-ups are dropped."""
    with GetDB() as db:
        removed = flow.sweep_expired(db)
    if removed:
        logger.info(f"topup sweeper removed {removed} expired flow state(s)")


scheduler.add_job(
    func=run_topup_sweeper,
    max_instances=1,
    trigger="interval",
    minutes=5,
)

from datetime import datetime, timedelta

from src import config, scheduler
from src.activity.actor import as_job
from src.activity.service import record_now
from src.commerce.models import Payment
from src.commerce.schemas import PaymentStatus
from src.database import GetDB
from src.logger import logger
from src.topup import flow, messages
from src.topup.service import BOT_SOURCE

STALE_AFTER = timedelta(hours=3)


def run_topup_sweeper() -> None:
    """Delete expired conversation states, so abandoned top-ups are dropped."""
    with GetDB() as db:
        removed = flow.sweep_expired(db)
    if removed:
        logger.info(f"topup sweeper removed {removed} expired flow state(s)")


def _send_to_admin(text: str) -> None:
    from src.telegram import payment_bot  # None until the bot is configured

    if payment_bot is None:
        raise RuntimeError("payment bot is not configured")
    payment_bot.send_message(config.TELEGRAM_ADMIN_ID, text)


@as_job("top-up reminder")
def run_stale_topup_reminder() -> None:
    """One short summary when bot top-ups have waited over 3 hours; nothing otherwise."""
    now = datetime.utcnow()
    with GetDB() as db:
        waiting = (
            db.query(Payment.id, Payment.paid_at)
            .filter(
                Payment.source == BOT_SOURCE,
                Payment.status == PaymentStatus.pending,
                Payment.paid_at < now - STALE_AFTER,
            )
            .order_by(Payment.paid_at)
            .all()
        )
    if not waiting:
        return
    oldest = waiting[0]
    text = messages.ADMIN_STALE.format(
        count=len(waiting),
        oldest_id=oldest.id,
        hours=int((now - oldest.paid_at).total_seconds() // 3600),
    )
    try:
        _send_to_admin(text)
    except Exception:  # a send error must not stop the scheduler
        logger.exception("could not send the stale top-up reminder")
        return
    record_now(
        "topup.waiting",
        payment_id=oldest.id,
        summary=f"{len(waiting)} top-ups waiting, the oldest is {oldest.id}",
        details={"count": len(waiting)},
    )


scheduler.add_job(
    func=run_topup_sweeper,
    max_instances=1,
    trigger="interval",
    minutes=5,
)
scheduler.add_job(
    func=run_stale_topup_reminder,
    max_instances=1,
    trigger="interval",
    hours=6,
)

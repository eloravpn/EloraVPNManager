"""A daily look at the books. It only reports: nothing here changes money."""

from src import scheduler
from src.commerce.models import Order
from src.commerce.schemas import OrderStatus
from src.commerce.service import get_balance_differences
from src.database import GetDB
from src.logger import logger
from src.telegram import utils

MAX_LINES = 20


def ledger_report(db) -> str:
    """Text for the admin, empty when everything matches."""
    lines = []
    differences = get_balance_differences(db)
    if differences:
        lines.append(
            f"⚠️ {len(differences)} balance(s) differ from their transactions:"
        )
        lines += [
            f"Customer <code>{user_id}</code>: balance {balance:,}, transactions {total:,}"
            for user_id, balance, total in differences[:MAX_LINES]
        ]
    # the order job skips these forever
    undeliverable = [
        row.id
        for row in db.query(Order.id)
        .filter(Order.status == OrderStatus.paid, Order.service_id.is_(None))
        .order_by(Order.id)
    ]
    if undeliverable:
        ids = ", ".join(str(order_id) for order_id in undeliverable[:MAX_LINES])
        lines.append(
            f"⚠️ {len(undeliverable)} paid order(s) without a service are never "
            f"delivered. Complete or cancel them: {ids}"
        )
    return "\n".join(lines)


def check_ledger() -> None:
    try:
        with GetDB() as db:
            report = ledger_report(db)
        if report:
            utils.send_message_to_admin(message=report)
    except Exception:  # must not stop the scheduler
        logger.exception("ledger check failed")


# a fixed hour, so restarts neither skip nor repeat it
scheduler.add_job(func=check_ledger, max_instances=1, trigger="cron", hour=6)

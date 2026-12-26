"""Turns off, counts and deletes Elora's accounts of an inbound in x-ui.

Who changes accounts on a host holds its `host_lock`; nothing here but
`one_at_a_time` and `turn_off_waiting` takes it.
"""

import threading
import time
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Tuple

from sqlalchemy import func, or_
from sqlalchemy.orm import Query, Session, contains_eager

from src import config
from src.accounts.models import Account, AccountUsedTraffic
from src.activity.service import record
from src.database import GetDB
from src.hosts.check import LIST_SECONDS, STEP_SECONDS
from src.hosts.models import Host
from src.hosts.schemas import HostConnection
from src.inbounds.models import Inbound
from src.inbounds.refresh import find_row
from src.inbounds.schemas import ACCOUNTS_OFF_DONE, ACCOUNTS_OFF_PENDING
from src.logger import logger
from src.middleware.x_ui import XUI

READS = 4
LONGEST_WAIT = 60  # minutes

# in memory: one process runs Elora
_locks: Dict[int, threading.Lock] = {}
_failed: Dict[int, Tuple[int, float]] = {}  # by host: how often, and when to try again


class NotReached(RuntimeError):
    """x-ui did not answer, so nothing is known about the accounts."""


class Usage(NamedTuple):
    """Traffic of one client that is not counted yet, as x-ui holds it."""

    email: str
    account_id: int
    host_zone_id: int
    up: int
    down: int


def host_lock(host_id: int) -> threading.Lock:
    return _locks.setdefault(host_id, threading.Lock())


def one_at_a_time(inbounds: List[Inbound]) -> Iterator[Inbound]:
    """For a loop: its body holds the lock of the inbound's host."""
    for inbound in inbounds:
        with host_lock(inbound.host_id):
            yield inbound


def _row(db: Session, inbound: Inbound) -> Query:
    return db.query(Inbound).filter(
        Inbound.id == inbound.id,
        Inbound.key == inbound.key,
        Inbound.host_id == inbound.host_id,
    )


def still_on(db: Session, inbound: Inbound) -> bool:
    """Ask it after reading x-ui and before a change there. Commits."""
    found = (
        _row(db, inbound)
        .filter(Inbound.enable.is_(True), Inbound.host.has(Host.enable.is_(True)))
        .with_entities(Inbound.id)
        .first()
    )
    db.commit()  # no transaction stays open while x-ui is asked
    return bool(found)


def _usage(db: Session, xui: XUI, stat: Dict[str, Any]) -> Optional[Usage]:
    """None when there is nothing to count."""
    email = stat.get("email")
    account_email = xui.api.get_account_real_email(email)
    up, down = int(stat.get("up") or 0), int(stat.get("down") or 0)
    if account_email is None or (up + down) * config.GLOBAL_TRAFFIC_RATIO <= 0:
        return None
    # columns only: a loaded row may be old
    account = (
        db.query(Account.id, Account.host_zone_id, Account.enable)
        .filter(Account.email == account_email)
        .first()
    )
    if account is None:
        logger.warning("Traffic of a client without an account is not counted")
        return None
    if not account.enable:
        return None
    return Usage(email, account.id, account.host_zone_id, up, down)


def _save(db: Session, usage: Usage) -> bool:
    ratio = config.GLOBAL_TRAFFIC_RATIO
    up, down = usage.up * ratio, usage.down * ratio
    try:
        db.add(
            AccountUsedTraffic(
                account_id=usage.account_id,
                host_zone_id=usage.host_zone_id,
                upload=up,
                download=down,
            )
        )
        # added in the database: another host may count the same account now
        db.query(Account).filter(Account.id == usage.account_id).update(
            {Account.used_traffic: func.coalesce(Account.used_traffic, 0) + up + down}
        )
        db.commit()
        return True
    except Exception as error:
        db.rollback()
        logger.error(
            f"Traffic of account {usage.account_id} is lost: {type(error).__name__}"
        )
        return False


def count_traffic(
    db: Session, xui: XUI, inbound: Inbound, stats: List[Dict[str, Any]]
) -> bool:
    """False when the traffic of a client could not be counted. Commits."""
    inbound_id, key, complete = inbound.id, inbound.key, True
    for stat in stats:
        usage = _usage(db, xui, stat)
        db.commit()
        if usage is None:
            continue
        # before saving: a crash between the two must not charge the customer twice
        if not xui.api.reset_client_traffic(inbound_id=key, email=usage.email):
            logger.warning(
                f"Could not reset the traffic of account {usage.account_id} "
                f"in inbound {inbound_id}"
            )
            complete = False
        elif not _save(db, usage):
            complete = False
    return complete


def _read(
    db: Session, xui: XUI, key: int, protocol: Optional[str]
) -> Optional[Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]]:
    """Clients and their traffic. None when the inbound is gone or another one now."""
    db.commit()  # no transaction stays open while x-ui is asked
    obj = xui.api.get_inbound(key)
    if obj is None:
        rows = xui.api.list_inbounds(timeout=LIST_SECONDS)
        if rows is None or find_row(rows, key):
            raise NotReached("x-ui did not answer")
        return None
    if obj.get("id") != key:
        raise NotReached("x-ui answered with another inbound")
    if protocol and obj.get("protocol") and obj["protocol"] != protocol:
        return None
    if not obj.get("settings"):
        raise NotReached("x-ui answered without the clients")
    try:
        clients = xui.api.clients_in(obj)
    except ValueError:
        raise NotReached("The clients cannot be read")
    return clients, obj.get("clientStats") or []


def _elora_clients(xui: XUI, clients: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [c for c in clients if xui.api.get_account_real_email(c.get("email"))]


def _turn_off(db: Session, xui: XUI, inbound: Inbound) -> Optional[List[str]]:
    """The emails of Elora's clients once all are off and counted, else None.

    x-ui answers success also for clients it skipped: only the next read is proof."""
    # a rollback expires the row, and a deleted one cannot be read again
    inbound_id, key = inbound.id, inbound.key
    protocol = (inbound.settings or {}).get("protocol")
    unproven: List[Usage] = []
    for reads_left in reversed(range(READS)):
        try:
            found = _read(db, xui, key, protocol)
        except NotReached:
            if unproven:
                ids = [usage.account_id for usage in unproven]
                logger.error(f"Inbound {inbound_id}: traffic of {ids} may be lost")
            raise
        clients, stats = found or ([], [])

        left = {
            s.get("email"): int(s.get("up") or 0) + int(s.get("down") or 0)
            for s in stats
        }
        for usage in unproven:
            if left.get(usage.email, 0) < usage.up + usage.down:
                _save(db, usage)
        unproven = []
        if found is None:
            return []

        ours = _elora_clients(xui, clients)
        enabled = [c["email"] for c in ours if c.get("enable", True)]
        if enabled:
            xui.api.bulk_disable_clients(enabled)
            continue
        usages = [usage for usage in (_usage(db, xui, s) for s in stats) if usage]
        if not usages:
            db.commit()
            return [c["email"] for c in ours]
        if reads_left:
            unproven = usages
            db.commit()
            xui.api.bulk_reset_traffic([usage.email for usage in usages])
    return None


def accounts_are_off(db: Session, xui: XUI, inbound: Inbound) -> bool:
    """Turns Elora's accounts off and counts their traffic; False: try again later.

    Call it with the host's lock. Commits. Raises NotReached."""
    return _turn_off(db, xui, inbound) is not None


def delete_accounts(db: Session, xui: XUI, inbound: Inbound) -> bool:
    """Like accounts_are_off, and then deletes them."""
    key, protocol = inbound.key, (inbound.settings or {}).get("protocol")
    emails = _turn_off(db, xui, inbound)
    if not emails:
        return emails is not None
    # shortcut: bytes that x-ui adds after the last read are lost, wait before
    # deleting when these few seconds of traffic matter
    xui.api.bulk_delete_clients(emails, keep_traffic=False)
    found = _read(db, xui, key, protocol)
    return found is None or not _elora_clients(xui, found[0])


def _waiting() -> tuple:
    return (
        Inbound.accounts_off == ACCOUNTS_OFF_PENDING,
        # NULL is off too
        or_(
            Inbound.enable.isnot(True),
            Inbound.host.has(Host.enable.isnot(True)),
        ),
    )


def _finish(db: Session, inbound: Inbound, accounts: int) -> None:
    changed = (
        _row(db, inbound)
        .filter(
            *_waiting(),
            # edited meanwhile: these may be the accounts on another server
            Inbound.host.has(Host.modified_at == inbound.host.modified_at),
        )
        .update(
            {"accounts_off": ACCOUNTS_OFF_DONE, "modified_at": Inbound.modified_at},
            synchronize_session=False,
        )
    )
    if changed:
        record(
            db,
            "inbound.accounts_off",
            summary=f"Accounts of inbound {inbound.id} turned off",
            details={
                "inbound_id": inbound.id,
                "host_id": inbound.host_id,
                "accounts": accounts,
            },
        )
    db.commit()


def _turn_off_host(db: Session, inbounds: List[Inbound]) -> bool:
    """False when the host did not answer."""
    host, reached = inbounds[0].host, True
    try:
        xui = XUI(host=HostConnection.from_orm(host), timeout=STEP_SECONDS)
    except Exception as error:
        logger.warning(
            f"Accounts on host {host.id} not turned off: {type(error).__name__}"
        )
        return False
    with xui:
        for inbound in one_at_a_time(inbounds):
            try:
                # turned on again, or done by another run
                waiting = _row(db, inbound).filter(*_waiting())
                found = waiting.with_entities(Inbound.id).first()
                db.commit()
                if not found:
                    continue
                emails = _turn_off(db, xui, inbound)
                if emails is None:
                    logger.warning(f"Inbound {inbound.id} still has accounts on")
                else:
                    _finish(db, inbound, len(emails))
            except Exception as error:
                db.rollback()
                reached = reached and not isinstance(error, NotReached)
                logger.warning(
                    f"Accounts of inbound {inbound.id} not turned off: "
                    f"{type(error).__name__}"
                )
    return reached


def turn_off_waiting(host_id: Optional[int] = None) -> None:
    """Finishes what an admin turned off. With `host_id` it does not wait for the
    next try of a host that did not answer."""
    with GetDB() as db:
        query = (
            db.query(Inbound)
            .join(Inbound.host)
            .options(contains_eager(Inbound.host))
            .filter(*_waiting())
        )
        if host_id is not None:
            query = query.filter(Inbound.host_id == host_id)
        by_host: Dict[int, List[Inbound]] = {}
        for inbound in query.order_by(Inbound.id).all():
            by_host.setdefault(inbound.host_id, []).append(inbound)
        # a rollback would expire them: a deleted or edited row in mid-run
        db.expunge_all()
        db.commit()

        if host_id is None:
            for id_ in set(_failed) - set(by_host):
                _failed.pop(id_, None)
        for id_, inbounds in by_host.items():
            times, next_try = _failed.get(id_, (0, 0.0))
            if host_id is None and times and time.monotonic() < next_try:
                continue
            if _turn_off_host(db, inbounds):
                _failed.pop(id_, None)
            else:
                minutes = min(2**times, LONGEST_WAIT)
                _failed[id_] = (times + 1, time.monotonic() + minutes * 60)

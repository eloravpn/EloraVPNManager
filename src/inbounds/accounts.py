"""Turns off, counts and deletes Elora's accounts of an inbound in x-ui.

Who changes accounts on a host holds its `host_lock`; nothing here but
`one_at_a_time`, `locked` and `turn_off_waiting` takes it.
"""

import threading
import time
from contextlib import contextmanager
from typing import (
    Any,
    Collection,
    Dict,
    Iterator,
    List,
    NamedTuple,
    Optional,
    Set,
    Tuple,
)

from fastapi import BackgroundTasks, HTTPException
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
from src.inbounds.refresh import contact_error, find_row
from src.inbounds.schemas import ACCOUNTS_OFF_DONE, ACCOUNTS_OFF_PENDING
from src.logger import logger
from src.middleware.x_ui import XUI

READS = 4
LONGEST_WAIT = 60  # minutes
LOCK_SECONDS = 30  # how long a request waits for the work of a job
REMOVE_SECONDS = 60  # then a request starts no new step on the server

BUSY = "Elora is working on this host now, or it was just changed. Try again."
NOT_REMOVED = (
    "Nothing was removed from Elora. Accounts that are already deleted on the server "
    "may be created again."
)

# in memory: one process runs Elora
_locks: Dict[int, threading.Lock] = {}
_failed: Dict[int, Tuple[int, float]] = {}  # by host: how often, and when to try again


class NotReached(RuntimeError):
    """x-ui did not answer, so nothing is known about the accounts."""


def sign_in(host: Host) -> XUI:
    """The client for the functions below: a dead host fails soon, but a large
    inbound gets its time. A reset that we gave up on would still be carried out."""
    return XUI(
        host=HostConnection.from_orm(host),
        timeout=max(config.X_UI_REQUEST_TIMEOUT, LIST_SECONDS),
        sign_in_timeout=STEP_SECONDS,
    )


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


def _refused(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": code, "message": message})


@contextmanager
def locked(db: Session, host_id: int) -> Iterator[float]:
    """For a request: the host's lock, and until when it may start new steps."""
    until = time.monotonic() + REMOVE_SECONDS
    db.commit()  # no transaction stays open while it waits
    lock = host_lock(host_id)
    if not lock.acquire(timeout=LOCK_SECONDS):
        raise _refused("busy", BUSY)
    try:
        yield until
    finally:
        lock.release()


def is_on(inbound: Inbound) -> bool:
    return bool(inbound.enable and inbound.host.enable)


def switched(db_inbound: Inbound, was_on: bool) -> None:
    """After an edit of the inbound or its host: what is left to do in x-ui."""
    if is_on(db_inbound):
        db_inbound.accounts_off = None
    elif was_on:
        db_inbound.accounts_off = ACCOUNTS_OFF_PENDING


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


def _bytes(stat: Dict[str, Any]) -> Tuple[int, int]:
    return int(stat.get("up") or 0), int(stat.get("down") or 0)


def _usage(db: Session, xui: XUI, stat: Dict[str, Any]) -> Optional[Usage]:
    """None when there is nothing to count."""
    email = stat.get("email")
    account_email = xui.api.get_account_real_email(email)
    up, down = _bytes(stat)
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


def _answers(xui: XUI) -> bool:
    try:
        return xui.api.get_status() is not None
    except Exception:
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
            if not _answers(xui):
                break  # each of the others would wait for its time limit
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
        rows = xui.api.list_inbounds()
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


def _in_time(until: Optional[float]) -> None:
    if until is not None and time.monotonic() >= until:
        raise NotReached("No time left")


def _turn_off(
    db: Session, xui: XUI, inbound: Inbound, until: Optional[float] = None
) -> Optional[List[str]]:
    """The emails of Elora's clients once all are off and counted, else None.

    x-ui answers success also for clients it skipped: only the next read is proof."""
    # a rollback expires the row, and a deleted one cannot be read again
    inbound_id, key = inbound.id, inbound.key
    protocol = (inbound.settings or {}).get("protocol")
    unproven: Dict[str, Usage] = {}  # by email: x-ui was asked to reset it
    tried: Set[str] = set()
    try:
        for reads_left in reversed(range(READS)):
            found = _read(db, xui, key, protocol)
            clients, stats = found or ([], [])

            left = {stat.get("email"): _bytes(stat) for stat in stats}
            for email, usage in list(unproven.items()):
                up, down = left.get(email, (0, 0))
                if up < usage.up or down < usage.down:
                    del unproven[email]
                    _save(db, usage)
            if found is None:
                return []
            # not before the read: that would leave a reset without its proof
            _in_time(until)

            ours = _elora_clients(xui, clients)
            enabled = [c["email"] for c in ours if c.get("enable", True)]
            if enabled:
                xui.api.bulk_disable_clients(enabled)
                continue
            emails = {c["email"] for c in ours}
            # x-ui may never reset a row whose client is gone: one try is enough
            usages = [
                usage
                for usage in (_usage(db, xui, stat) for stat in stats)
                if usage and (usage.email in emails or usage.email not in tried)
            ]
            db.commit()
            if not usages:
                return [c["email"] for c in ours]
            if reads_left:
                asked = {usage.email: usage for usage in usages}
                unproven.update(asked)
                tried.update(asked)
                xui.api.bulk_reset_traffic(list(asked))
        return None
    finally:
        if unproven:
            ids = sorted({usage.account_id for usage in unproven.values()})
            logger.warning(
                f"Inbound {inbound_id}: no proof that x-ui reset the traffic of "
                f"accounts {ids}, it is not counted"
            )


def accounts_are_off(db: Session, xui: XUI, inbound: Inbound) -> bool:
    """Turns Elora's accounts off and counts their traffic; False: try again later.

    Call it with the host's lock. Commits. Raises NotReached."""
    return _turn_off(db, xui, inbound) is not None


def delete_accounts(
    db: Session, xui: XUI, inbound: Inbound, until: Optional[float] = None
) -> bool:
    """Like accounts_are_off, and then deletes them. After `until` (monotonic time)
    it starts nothing new and raises NotReached."""
    _in_time(until)
    key, protocol = inbound.key, (inbound.settings or {}).get("protocol")
    emails = _turn_off(db, xui, inbound, until)
    if not emails:
        return emails is not None
    # shortcut: bytes that x-ui adds after the last read are lost, wait before
    # deleting when these few seconds of traffic matter
    xui.api.bulk_delete_clients(emails, keep_traffic=False)
    found = _read(db, xui, key, protocol)
    return found is None or not _elora_clients(xui, found[0])


def _load(
    db: Session, host_id: int, inbound_ids: Optional[Collection[int]]
) -> Tuple[Optional[Host], List[Inbound], tuple]:
    """The rows as they are now, and what must not change while x-ui is asked."""
    db.expunge_all()
    host = db.query(Host).filter(Host.id == host_id).with_for_update().first()
    inbounds = [
        inbound
        for inbound in (host.inbounds if host else ())
        if inbound_ids is None or inbound.id in inbound_ids
    ]
    state = (host and host.modified_at, {(i.id, i.key) for i in inbounds})
    return host, inbounds, state


def delete_on_server(
    db: Session,
    host_id: int,
    until: float,
    inbound_ids: Optional[Collection[int]] = None,
) -> None:
    """Deletes Elora's accounts of these inbounds, or of all on the host.

    Call it inside `locked`. It forgets every loaded row, and leaves the host's row
    locked: remove the rows and commit before the host's lock is given back.
    Raises the 409 for the admin when an account may be left."""
    host, inbounds, before = _load(db, host_id, inbound_ids)
    # a rollback would expire them
    db.expunge_all()
    db.commit()
    if inbounds:
        done, reason = False, "x-ui did not delete all accounts."
        try:
            with sign_in(host) as xui:
                done = all(delete_accounts(db, xui, i, until) for i in inbounds)
        except Exception as error:
            db.rollback()
            logger.warning(
                f"Accounts on host {host_id} not deleted: {type(error).__name__}"
            )
            reason = contact_error(error)
        if not done:
            if time.monotonic() >= until:
                reason = "x-ui did not finish in time."
            raise _refused("accounts_not_removed", f"{reason} {NOT_REMOVED}")
    if _load(db, host_id, inbound_ids)[2] != before:
        raise _refused("busy", BUSY)


def ask_accounts_off(
    db: Session,
    host_id: int,
    old: Optional[str],
    new: Optional[str],
    inbound_id: Optional[int] = None,
) -> bool:
    """Starts or ends the turning off without a switch. True when a row changed."""
    query = db.query(Inbound).filter(
        Inbound.host_id == host_id, Inbound.accounts_off.is_not_distinct_from(old)
    )
    if inbound_id is not None:
        query = query.filter(Inbound.id == inbound_id)
    return bool(
        query.update(
            {"accounts_off": new, "modified_at": Inbound.modified_at},
            synchronize_session=False,
        )
    )


def turn_off_after(background_tasks: BackgroundTasks, db: Session, host_id: int):
    """After the answer to the admin, in its own session."""
    # the session of the request stays open until the tasks end
    background_tasks.add_task(db.commit)
    background_tasks.add_task(turn_off_waiting, host_id)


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
        xui = sign_in(host)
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

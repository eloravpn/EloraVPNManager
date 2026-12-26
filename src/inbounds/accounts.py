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
    Iterable,
    Iterator,
    List,
    NamedTuple,
    Optional,
    Set,
    Tuple,
    Union,
)

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Query, Session, contains_eager

from src import config
from src.accounts.models import Account, AccountUsedTraffic
from src.activity.service import record, record_now
from src.database import GetDB
from src.hosts.check import STEP_SECONDS
from src.hosts.models import Host
from src.hosts.schemas import HostConnection, HostType
from src.inbounds.models import Inbound
from src.inbounds.refresh import contact_error, find_row
from src.inbounds.schemas import ACCOUNTS_OFF_DONE, ACCOUNTS_OFF_PENDING
from src.inbounds.writer import has_flow
from src.logger import logger
from src.middleware.x_ui import SIGN_IN_MESSAGES, XUI, XUIAuthenticationError

READS = 4
MAX_BYTES = 2**63 - 1
LONGEST_WAIT = 60  # minutes
JOB_SECONDS = 60  # for one request to x-ui: a large inbound takes long
ADMIN_SECONDS = 20  # the same, while an admin waits for the answer
RESET_SECONDS = 60  # that failed resets may take together, for one inbound
LOCK_SECONDS = 30  # how long a request waits for the work of a job
REMOVE_SECONDS = 60  # then a request starts no new step on the server

BUSY = "Elora is working on this host now, or it was just changed. Try again."
TOO_SLOW = (
    "x-ui did not finish in time. Turn it off first, wait until it shows Off, "
    "then delete."
)
NOT_REMOVED = (
    "Nothing was removed from Elora. Accounts that are already deleted on the server "
    "may be created again."
)

# in memory: one process runs Elora
_locks: Dict[int, threading.Lock] = {}
_asked_now: Set[int] = set()  # hosts with a turn_off_waiting of their own
_asked_guard = threading.Lock()
_failed: Dict[int, Tuple[int, float]] = {}  # by host: how often, and when to try again


class NotReached(RuntimeError):
    """x-ui did not answer, so nothing is known about the accounts."""


def sign_in(
    host: Union[Host, HostConnection],
    for_admin: bool = False,
    sign_in_seconds: float = STEP_SECONDS,
) -> XUI:
    """The only client to use under a host's lock: a dead host fails soon, and every
    request ends. A reset that we gave up on would still be carried out, so the jobs
    give a large inbound its time."""
    if not host.password:
        raise XUIAuthenticationError(SIGN_IN_MESSAGES["no_password"], "no_password")
    return XUI(
        host=HostConnection.from_orm(host),
        timeout=(
            ADMIN_SECONDS
            if for_admin
            else max(config.X_UI_REQUEST_TIMEOUT, JOB_SECONDS)
        ),
        sign_in_timeout=sign_in_seconds,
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


def one_at_a_time(
    inbounds: Iterable[Inbound], wait: Optional[float] = None
) -> Iterator[Inbound]:
    """For a loop: its body holds the lock of the inbound's host. The loop ends early
    when all its waits for a lock together would take more than `wait` seconds."""
    for inbound in inbounds:
        began, lock = time.monotonic(), host_lock(inbound.host_id)
        if not lock.acquire(timeout=-1 if wait is None else max(0, wait)):
            logger.info(f"Host {inbound.host_id} is busy, a job does the rest")
            return
        try:
            if wait is not None:
                wait -= time.monotonic() - began
            yield inbound
        finally:
            lock.release()


def refused(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": code, "message": message})


class Removal(NamedTuple):
    until: float  # monotonic time: then it starts no new step on the server
    deleted: Set[int]  # the inbounds whose accounts x-ui was asked to delete


@contextmanager
def locked(db: Session, host_id: int) -> Iterator[Removal]:
    """For a request: the host's lock. When its work fails after accounts were deleted
    on the server, the activity log says so."""
    removal = Removal(time.monotonic() + REMOVE_SECONDS, set())
    db.commit()  # no transaction stays open while it waits
    lock = host_lock(host_id)
    if not lock.acquire(timeout=LOCK_SECONDS):
        raise refused("busy", BUSY)
    try:
        yield removal
    except Exception:
        if removal.deleted:
            db.rollback()  # the entry has a session of its own
            ids = sorted(removal.deleted)
            record_now(
                "inbound.clients_deleted",
                db=db,
                result="failed",
                summary=f"x-ui was asked to delete the accounts of inbounds {ids}, "
                "but then it failed: nothing was removed from Elora",
                details={"host_id": host_id, "inbound_ids": ids},
            )
        raise
    finally:
        lock.release()


def is_on(inbound: Inbound) -> bool:
    return bool(inbound.enable and inbound.host.enable)


def switched(db_inbound: Inbound, was_on: bool, moved: bool = False) -> None:
    """After an edit of the inbound or its host: what is left to do in x-ui.

    `moved`: it is another server or x-ui inbound now, where nothing was done."""
    if is_on(db_inbound):
        db_inbound.accounts_off = None
    elif was_on or (moved and db_inbound.accounts_off == ACCOUNTS_OFF_DONE):
        db_inbound.accounts_off = ACCOUNTS_OFF_PENDING


def _row(db: Session, inbound: Inbound) -> Query:
    return db.query(Inbound).filter(
        Inbound.id == inbound.id,
        Inbound.key == inbound.key,
        Inbound.host_id == inbound.host_id,
    )


def _same_host(inbound: Inbound) -> Any:
    """Edited meanwhile: these may be the accounts on another server."""
    return Inbound.host.has(Host.modified_at == inbound.host.modified_at)


def still_on(db: Session, inbound: Inbound) -> bool:
    """Ask it after reading x-ui and before a change there. Commits."""
    found = (
        _row(db, inbound)
        .filter(
            Inbound.enable.is_(True),
            # in another zone other accounts belong there
            Inbound.host.has(
                Host.enable.is_(True) & (Host.host_zone_id == inbound.host.host_zone_id)
            ),
            # else an account is added with a flow that was already proven gone
            Inbound.flow.is_not_distinct_from(inbound.flow),
        )
        .with_entities(Inbound.id)
        .first()
    )
    db.commit()  # no transaction stays open while x-ui is asked
    return bool(found)


def _whole(value: Any) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    # the comparison refuses NaN and infinity before int() fails on them
    if not 0 <= value <= MAX_BYTES or value != int(value):
        return None
    return int(value)


def _traffic(stats: Any) -> Dict[str, Optional[Tuple[int, int]]]:
    """Up and down by email. None for a row that cannot be read: that is no proof of
    a reset."""
    found: Dict[str, Optional[Tuple[int, int]]] = {}
    for stat in stats if isinstance(stats, list) else ():
        email = stat.get("email") if isinstance(stat, dict) else None
        if isinstance(email, str) and email not in found:
            up, down = _whole(stat.get("up", 0)), _whole(stat.get("down", 0))
            found[email] = None if up is None or down is None else (up, down)
    return found


def _usage(
    db: Session,
    xui: XUI,
    inbound: Inbound,
    email: str,
    traffic: Optional[Tuple[int, int]],
) -> Optional[Usage]:
    """None when there is nothing to count."""
    account_email = xui.api.get_account_real_email(email)
    if account_email is None:
        return None
    if traffic is None:
        logger.warning(f"Inbound {inbound.id}: a traffic row cannot be read")
        return None
    up, down = traffic
    if (up + down) * config.GLOBAL_TRAFFIC_RATIO <= 0:
        return None
    account = None
    if email == xui.api.get_account_email_prefix(inbound.key, account_email):
        zone = db.query(Host.host_zone_id).filter(Host.id == inbound.host_id)
        # columns only: a loaded row may be old
        account = (
            db.query(Account.id, Account.host_zone_id, Account.enable)
            .filter(
                Account.email == account_email,
                Account.host_zone_id == zone.scalar_subquery(),
            )
            .first()
        )
    if account is None:
        logger.warning(
            f"Inbound {inbound.id}: traffic of a client without an account here "
            "is not counted"
        )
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


def answers(xui: XUI) -> bool:
    """Any reply counts, also a refusal: then the inbound is the problem."""
    try:
        xui.api.get_status()
        return True
    except Exception:
        return False


def count_traffic(
    db: Session, xui: XUI, inbound: Inbound, stats: List[Dict[str, Any]]
) -> bool:
    """False when the traffic of a client could not be counted. Commits."""
    inbound_id, key, complete, lost = inbound.id, inbound.key, True, 0.0
    for email, traffic in _traffic(stats).items():
        usage = _usage(db, xui, inbound, email, traffic)
        db.commit()
        if usage is None:
            continue
        began = time.monotonic()
        # before saving: a crash between the two must not charge the customer twice
        if not xui.api.reset_client_traffic(inbound_id=key, email=usage.email):
            logger.warning(
                f"Could not reset the traffic of account {usage.account_id} "
                f"in inbound {inbound_id}"
            )
            complete = False
            if not answers(xui):
                break  # each of the others would wait for its time limit
            lost += time.monotonic() - began
            if lost > RESET_SECONDS:
                logger.warning(f"Inbound {inbound_id}: resets take too long")
                break
        elif not _save(db, usage):
            complete = False
    return complete


def _read(
    db: Session, xui: XUI, key: int, protocol: Optional[str]
) -> Optional[Tuple[List[Dict[str, Any]], Any]]:
    """Clients and their traffic rows. None when the inbound is gone.

    One of another type than `protocol` is read too: the admin asked, and the clients
    with our names in it are ours."""
    db.commit()  # no transaction stays open while x-ui is asked
    obj = xui.api.get_inbound(key)
    if obj is None:
        rows = xui.api.list_inbounds()
        if rows is None or find_row(rows, key):
            raise NotReached("x-ui did not answer")
        return None
    if obj.get("id") != key:
        raise NotReached("x-ui answered with another inbound")
    another = bool(protocol and obj.get("protocol") not in (None, "", protocol))
    if not (obj.get("settings") or another):
        raise NotReached("x-ui answered without the clients")
    try:
        clients = xui.api.clients_in(obj)
    except ValueError:
        if not another:
            raise NotReached("The clients cannot be read")
        clients = []
    return clients, obj.get("clientStats")


def _elora_clients(xui: XUI, clients: List[Any]) -> List[Dict[str, Any]]:
    return [
        client
        for client in clients
        if isinstance(client, dict)
        and isinstance(client.get("email"), str)
        and xui.api.get_account_real_email(client["email"])
    ]


def apply_flow(
    db: Session, xui: XUI, inbound: Inbound, clients: List[Dict[str, Any]]
) -> None:
    """After an edit of the flow: gives it to Elora's accounts among `clients`, until
    a read shows it on all of them. Call it with the host's lock. Commits."""
    settings = inbound.settings
    if not inbound.flow_pending or not settings:
        return
    flow, wanted = inbound.flow, ""
    if flow and has_flow(settings, settings.get("network"), settings["security"]):
        wanted = flow.value
    wrong = [
        client["email"]
        for client in _elora_clients(xui, clients)
        if (client.get("flow") or "") != wanted
    ]
    if wrong:
        # success is no proof, the next run reads again
        xui.api.bulk_set_flow(wrong, wanted or None)
        return
    _row(db, inbound).filter(
        Inbound.flow.is_not_distinct_from(flow), _same_host(inbound)
    ).update(
        {"flow_pending": False, "modified_at": Inbound.modified_at},
        synchronize_session=False,
    )
    db.commit()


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

            left = _traffic(stats)
            for email, usage in list(unproven.items()):
                now = left.get(email, (0, 0))
                if now and (now[0] < usage.up or now[1] < usage.down):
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
                for usage in (_usage(db, xui, inbound, *row) for row in left.items())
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
    db: Session,
    xui: XUI,
    inbound: Inbound,
    until: Optional[float] = None,
    deleted: Optional[Set[int]] = None,
) -> bool:
    """Like accounts_are_off, and then deletes them. After `until` (monotonic time)
    it starts nothing new and raises NotReached. `deleted` gets the inbound's id."""
    _in_time(until)
    key, protocol = inbound.key, (inbound.settings or {}).get("protocol")
    emails = _turn_off(db, xui, inbound, until)
    if not emails:
        return emails is not None
    _in_time(until)
    # shortcut: bytes that x-ui adds after the last read are lost, wait before
    # deleting when these few seconds of traffic matter
    if deleted is not None:
        deleted.add(inbound.id)  # before: a request without an answer may have worked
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
    removal: Removal,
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
    # without a password Elora never made an account there
    if inbounds and host.password:
        done, reason = False, "x-ui did not delete all accounts."
        try:
            with sign_in(host, for_admin=True) as xui:
                done = all(delete_accounts(db, xui, i, *removal) for i in inbounds)
        except Exception as error:
            db.rollback()
            logger.warning(
                f"Accounts on host {host_id} not deleted: {type(error).__name__}"
            )
            reason = contact_error(error)
        if not done:
            if time.monotonic() >= removal.until:
                reason = TOO_SLOW
            raise refused("accounts_not_removed", f"{reason} {NOT_REMOVED}")
    if _load(db, host_id, inbound_ids)[2] != before:
        raise refused("busy", BUSY)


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


def _finish(db: Session, inbound: Inbound, accounts: Optional[int]) -> None:
    """`accounts`: how many are off; None when Elora cannot turn them off there."""
    done = accounts is not None
    changed = (
        _row(db, inbound)
        .filter(
            *_waiting(),
            _same_host(inbound),
        )
        .update(
            {
                "accounts_off": ACCOUNTS_OFF_DONE if done else None,
                "modified_at": Inbound.modified_at,
            },
            synchronize_session=False,
        )
    )
    if changed and done:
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


def _turn_off_host(db: Session, inbounds: List[Inbound], wait: Optional[float]) -> bool:
    """False when the host did not answer."""
    host, reached = inbounds[0].host, True
    # without a password Elora never made an account there
    if not host.password or host.type is not HostType.x_ui_sanaei:
        for inbound in one_at_a_time(inbounds, wait):
            _finish(db, inbound, None if host.password else 0)
        return True
    try:
        xui = sign_in(host)
    except Exception as error:
        logger.warning(
            f"Accounts on host {host.id} not turned off: {type(error).__name__}"
        )
        return False
    with xui:
        for inbound in one_at_a_time(inbounds, wait):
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
                logger.warning(
                    f"Accounts of inbound {inbound.id} not turned off: "
                    f"{type(error).__name__}"
                )
                if isinstance(error, NotReached):
                    reached = False
                    # one that cannot be read must not keep the next ones on
                    if not answers(xui):
                        break
    return reached


def turn_off_waiting(host_id: Optional[int] = None) -> None:
    """Finishes what an admin turned off; the job calls it without `host_id`.

    With `host_id` it runs after a request: it does not wait for the next try of a
    host that did not answer. It holds a thread that requests need, so it leaves the
    work to the job when the host is busy or has such a run already."""
    if host_id is None:
        _turn_off_waiting(None)
        return
    with _asked_guard:
        if host_id in _asked_now:
            return
        _asked_now.add(host_id)
    try:
        _turn_off_waiting(host_id)
    finally:
        _asked_now.discard(host_id)


def _turn_off_waiting(host_id: Optional[int]) -> None:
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
            if _turn_off_host(db, inbounds, None if host_id is None else LOCK_SECONDS):
                _failed.pop(id_, None)
            else:
                minutes = min(2**times, LONGEST_WAIT)
                _failed[id_] = (times + 1, time.monotonic() + minutes * 60)

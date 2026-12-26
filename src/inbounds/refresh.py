"""Saves what x-ui says about each inbound, and tells the jobs when to keep off."""

import json
import math
import time
from datetime import datetime
from typing import Any, Collection, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from src.database import GetDB
from src.hosts.check import LIST_SECONDS, STEP_SECONDS
from src.hosts.models import Host
from src.hosts.schemas import HostConnection
from src.inbounds.models import Inbound
from src.inbounds.remote import read_inbound
from src.inbounds.schemas import UNSAFE_TEXT
from src.logger import logger
from src.middleware.x_ui import XUI, XUIAuthenticationError

NO_ANSWER = "x-ui did not answer."
MAX_SETTINGS_BYTES = 65536  # they are read again for every /sub answer


def find_row(rows: Optional[List[Any]], key: int) -> Optional[Dict[str, Any]]:
    for row in rows or []:
        if isinstance(row, dict) and row.get("id") == key:
            return row
    return None


def on_node(obj: Optional[Dict[str, Any]]) -> bool:
    """Only x-ui's options hold the address of the node."""
    return bool(obj and obj.get("nodeId"))


def read_lists(
    xui: XUI, keys: Collection[int], until: float = math.inf
) -> Tuple[Optional[List[Any]], Optional[List[Any]]]:
    """x-ui's inbounds, and its options when one of `keys` is on a node, else [].
    None is no answer. `until`: the monotonic time when both must have ended."""

    def seconds() -> float:
        return min(LIST_SECONDS, max(1, until - time.monotonic()))

    items = xui.api.list_inbounds(timeout=seconds())
    if any(on_node(find_row(items, key)) for key in keys):
        return items, xui.api.list_options(timeout=seconds())
    return items, []


def settings_of(
    obj: Dict[str, Any], option: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """The copy to save. Raises when the inbound cannot be read or saved."""
    params = read_inbound(obj, option).params
    text = json.dumps(params, ensure_ascii=False, allow_nan=False)
    if len(text.encode("utf-8")) > MAX_SETTINGS_BYTES:
        raise ValueError("The inbound's settings are too long")
    if "\\u0000" in text:
        # PostgreSQL stores it, but then every search in the column fails
        raise ValueError("The inbound's settings hold a NUL")
    return params


def apply_reply(
    db: Session,
    db_inbound: Inbound,
    obj: Dict[str, Any],
    option: Optional[Dict[str, Any]] = None,
) -> bool:
    """True when the jobs may change accounts on this inbound.

    `option` is the inbound's row in x-ui's options."""
    if obj.get("id") != db_inbound.key:
        return False
    # not `protocol`: before the first read that is the type typed by hand
    saved, protocol = db_inbound.settings, obj.get("protocol")
    if (
        saved
        and isinstance(protocol, str)
        and protocol
        and protocol != saved["protocol"]
    ):
        name = UNSAFE_TEXT.sub("?", protocol)[: Inbound.other_protocol.type.length]
        _save(db, db_inbound, other_protocol=name, missing_since=None)
        return False

    if saved and on_node(obj) and not (option or {}).get("nodeAddress"):
        # not every read asks for the options, so the last address stays
        option = {**(option or {}), "nodeAddress": saved.get("address")}

    try:
        params = settings_of(obj, option)
    except Exception as error:
        logger.warning(
            f"Inbound {db_inbound.id} could not be read: {type(error).__name__}"
        )
        return not db_inbound.paused

    return _save(
        db, db_inbound, settings=params, missing_since=None, other_protocol=None
    )


def apply_list(
    db: Session,
    db_inbounds: List[Inbound],
    items: List[Any],
    options: Optional[List[Any]] = None,
) -> None:
    for db_inbound in db_inbounds:
        item = find_row(items, db_inbound.key)
        if item is not None:
            apply_reply(db, db_inbound, item, find_row(options, db_inbound.key))
        elif not db_inbound.missing_since:
            _save(db, db_inbound, missing_since=datetime.utcnow())


def _save(db: Session, db_inbound: Inbound, **values) -> bool:
    """False when the inbound was edited or deleted since it was loaded."""
    equal = all(getattr(db_inbound, name) == value for name, value in values.items())
    inbound_id, matched = db_inbound.id, True
    try:
        row = db.query(Inbound).filter(
            Inbound.id == inbound_id,
            Inbound.key == db_inbound.key,
            Inbound.host_id == db_inbound.host_id,
        )
        if equal:
            matched = row.with_entities(Inbound.id).first()
        else:
            matched = row.update(
                {**values, "modified_at": Inbound.modified_at},
                synchronize_session=False,
            )
        # also after the look: a job must not hold a transaction while it asks x-ui
        db.commit()
    except Exception as error:
        db.rollback()
        logger.error(f"Inbound {inbound_id} was not saved: {type(error).__name__}")
    if matched:
        # also after a failed save: this run must still add accounts with x-ui's protocol
        for name, value in values.items():
            set_committed_value(db_inbound, name, value)
    return bool(matched)


def contact_error(error: Exception) -> str:
    # any other error can quote the address, the token or x-ui's reply
    return str(error) if isinstance(error, XUIAuthenticationError) else NO_ANSWER


def record_contact(db: Session, host_id: int, error: Optional[str]) -> None:
    query = db.query(Host).filter(Host.id == host_id)
    if error is None:
        values = {"last_contact_at": datetime.utcnow(), "last_error": None}
    else:
        query = query.filter(Host.last_error.is_distinct_from(error))
        values = {"last_error": error}
    try:
        query.update(
            {**values, "modified_at": Host.modified_at}, synchronize_session=False
        )
        db.commit()
    except Exception as failure:
        db.rollback()
        logger.error(
            f"The contact with host {host_id} was not saved: {type(failure).__name__}"
        )


def still_at(db: Session, conn: HostConnection) -> bool:
    """Ask it after x-ui answered: False when the host was moved or deleted meanwhile,
    then the answer of `conn` says nothing about it. Commits."""
    query = db.query(Host).filter(Host.id == conn.id).populate_existing()
    db_host = query.first()
    now = db_host and HostConnection.from_orm(db_host)
    db.commit()
    return bool(now) and all(
        getattr(now, name) == getattr(conn, name)
        for name in ("domain", "ip", "port", "api_path", "master")
    )


def detached_inbounds(db: Session, db_host: Host) -> List[Inbound]:
    """Call it before asking x-ui: one that is added meanwhile is not in its list."""
    db_inbounds = list(db_host.inbounds)
    for db_inbound in db_inbounds:
        # a rollback would expire it, and a deleted row cannot be read again
        db.expunge(db_inbound)
    db.expire(db_host, ["inbounds"])
    return db_inbounds


def refresh_host(db: Session, db_host: Host) -> Optional[str]:
    """Returns the error text, or None when x-ui answered."""
    host_id, db_inbounds = db_host.id, detached_inbounds(db, db_host)
    conn, items, options, error = None, None, None, NO_ANSWER
    try:
        conn = HostConnection.from_orm(db_host)
        db.commit()  # no transaction stays open while x-ui is asked
        with XUI(host=conn, timeout=STEP_SECONDS) as xui:
            items, options = read_lists(xui, [i.key for i in db_inbounds])
    except Exception as failure:
        logger.warning(f"Host {host_id} was not refreshed: {type(failure).__name__}")
        error = contact_error(failure)
    if conn and not still_at(db, conn):
        return error
    if items is not None:
        error = None
        apply_list(db, db_inbounds, items, options)
    record_contact(db, host_id, error)
    return error


def refresh_saved_host(host_id: int) -> None:
    """Runs after the answer to the admin, in its own session."""
    try:
        with GetDB() as db:
            db_host = db.get(Host, host_id)
            if db_host:
                refresh_host(db, db_host)
    except Exception as error:
        logger.error(f"Host {host_id} was not refreshed: {type(error).__name__}")

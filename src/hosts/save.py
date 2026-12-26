"""Saves a host and the inbounds that the admin picked, in one step."""

import time
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import src.hosts.service as service
import src.inbounds.service as inbound_service
from src.hosts.check import TOTAL_SECONDS
from src.hosts.models import Host, HostZone
from src.hosts.schemas import HostConnection, HostCreate, HostModify, PickedInbound
from src.inbounds import accounts
from src.inbounds.links import host_address
from src.inbounds.models import Inbound, InboundLink
from src.inbounds.refresh import (
    NO_ANSWER,
    contact_error,
    find_row,
    on_node,
    read_lists,
    settings_of,
)
from src.inbounds.remote import is_available
from src.inbounds.schemas import ACCOUNTS_OFF_PENDING, InboundCreate
from src.inbounds.switch import copied, is_of_host
from src.inbounds.writer import defaults, has_flow
from src.logger import logger

TAKEN = "Host already exists"
NOT_ON_HOST = "An inbound to remove is not on this host."
REMOVED_AND_PICKED = "The same inbound cannot be saved and removed."
ZONE_LATER = (
    "Change the zone later: the last traffic must be counted in the old zone first. "
    "Turning off must be done, on the host and on its inbounds."
)
NO_SOURCE = "The inbound to copy from is not on another host."

Values = Union[HostCreate, HostModify]
Picked = Dict[int, PickedInbound]  # by x-ui id


def save_host(
    db: Session, db_host: Optional[Host], values: Values, zone: HostZone
) -> Host:
    """Everything or nothing; without `db_host` a new host.

    It forgets every loaded row and raises the answers for the admin."""
    host_id = db_host.id if db_host else None
    removed = set(getattr(values, "removed_inbounds", ()))
    found: Dict[int, Dict[str, Any]] = {}
    try:
        db_host, new = _checked(db, host_id, values)
        if new:
            conn = HostConnection.from_orm(values)
            if db_host and not conn.password.strip():
                conn.password = db_host.password or ""
            db.commit()  # no transaction stays open while x-ui is asked
            found = _read(conn, new)
        if not removed:
            return _save(db, host_id, values, zone, found)
        with accounts.locked(db, host_id) as removal:
            if not values.elora_only:
                # again: nothing is deleted for an edit that cannot be saved now
                _checked(db, host_id, values, found)
                accounts.delete_on_server(db, host_id, removal, removed)
            return _save(db, host_id, values, zone, found)
    except service.PasswordRequired as error:
        raise HTTPException(status_code=400, detail=str(error))
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=TAKEN)


def _taken(db: Session, db_host: Optional[Host], values: Values) -> bool:
    query = db.query(Host.id).filter(
        or_(Host.domain == values.domain, Host.ip == service.filled_ip(values, db_host))
    )
    if db_host:
        query = query.filter(Host.id != db_host.id)
    return bool(query.first())


def _checked(
    db: Session,
    host_id: Optional[int],
    values: Values,
    found: Optional[Iterable[int]] = None,
    lock: bool = False,
) -> Tuple[Optional[Host], Picked]:
    """The host as it is now, and the picked inbounds that it does not have yet.

    `found`: the new ones when x-ui was asked. Raises when this cannot be saved."""
    db.expunge_all()  # another request may have changed them
    db_host = None
    if host_id is not None:
        db_host = service.get_host(db, host_id, lock=lock)
        if not db_host:
            raise HTTPException(status_code=404, detail="Host not found")
    if not db.query(HostZone.id).filter_by(id=values.host_zone_id).first():
        raise HTTPException(status_code=404, detail="Host Zone not found")
    service.require_password(db_host, values)
    if _taken(db, db_host, values):
        raise HTTPException(status_code=409, detail=TAKEN)
    if db_host and db_host.host_zone_id != values.host_zone_id:
        turns_off = db_host.enable and not values.enable
        if turns_off or db_host.accounts_off == ACCOUNTS_OFF_PENDING:
            raise HTTPException(status_code=409, detail=ZONE_LATER)

    picked = {one.key: one for one in values.inbounds or ()}
    keys = {row.id: row.key for row in (db_host.inbounds if db_host else ())}
    new = {key: one for key, one in picked.items() if key not in keys.values()}
    removed = set(getattr(values, "removed_inbounds", ()))
    if found is not None and (new.keys() != set(found) or removed - keys.keys()):
        raise accounts.refused("busy", accounts.BUSY)
    if removed - keys.keys():
        raise HTTPException(status_code=422, detail=NOT_ON_HOST)
    if any(keys[id_] in picked for id_ in removed):
        raise HTTPException(status_code=422, detail=REMOVED_AND_PICKED)
    for one in new.values():
        if one.copy_of is not None:
            source = db.get(Inbound, one.copy_of)
            if not source or source.host_id == host_id:
                raise HTTPException(status_code=422, detail=NO_SOURCE)
    return db_host, new


def _read(conn: HostConnection, new: Picked) -> Dict[int, Dict[str, Any]]:
    """x-ui's settings of the new inbounds."""
    until = time.monotonic() + TOTAL_SECONDS
    try:
        with accounts.sign_in(conn, for_admin=True) as xui:
            items, options = read_lists(xui, new, until)
    except Exception as error:
        logger.warning(f"The inbounds were not read: {type(error).__name__}")
        raise accounts.refused("not_reached", contact_error(error))
    if items is None or options is None:
        raise accounts.refused("not_reached", NO_ANSWER)

    found = {}
    for key, one in new.items():
        item = find_row(items, key)
        try:
            settings = settings_of(item, find_row(options, key))
        except Exception:
            settings = None
        # without the node's address its links would lead to the host
        lost = on_node(item) and settings and not settings["address"]
        if not settings or lost or not is_available(settings):
            raise accounts.refused(
                "inbound_not_available",
                f"{one.remark} cannot be added: x-ui does not have it any more, its "
                "settings cannot be read, or Elora does not support its type yet.",
            )
        found[key] = settings
    return found


def _save(
    db: Session,
    host_id: Optional[int],
    values: Values,
    zone: HostZone,
    found: Dict[int, Dict[str, Any]],
) -> Host:
    db_host, new = _checked(db, host_id, values, found, lock=True)
    sources = {
        key: db.get(Inbound, one.copy_of)
        for key, one in new.items()
        if one.copy_of is not None
    }
    if db_host:
        saved = {row.key: row for row in db_host.inbounds}
        service.update_host(db, db_host, values)
        for row in saved.values():
            if row.id in values.removed_inbounds:
                inbound_service.remove_inbound(db, row, values.elora_only)
        for one in values.inbounds or ():
            if one.key in saved:
                inbound_service.edit_picked(db, saved[one.key], one)
    else:
        copy_of = next((source.host_id for source in sources.values()), None)
        db_host = service.create_host(db, values, zone, copy_of)

    for key, one in new.items():
        settings, source = found[key], sources.get(key)
        allowed = has_flow(settings, settings["network"], settings["security"])
        inbound_service.create_inbound(
            db,
            db_host,
            InboundCreate(
                remark=one.remark,
                host_id=db_host.id,
                key=key,
                type=settings["protocol"],
                flow=one.flow if allowed else None,
                enable=bool(source.enable) if source else True,
            ),
            settings,
            _copied_links(source, db_host, key, settings),
        )
    if found:
        db_host.last_contact_at, db_host.last_error = datetime.utcnow(), None
    db.flush()
    db.refresh(db_host)  # before the commit: it may be deleted right after
    db.commit()
    return db_host


def _copied_links(
    source: Optional[Inbound], db_host: Host, key: int, settings: Dict[str, Any]
) -> List[InboundLink]:
    """One blank link when there is nothing to copy, or x-ui has another inbound
    under the id. Empty without a source."""
    if not source:
        return []
    address = defaults(settings, host_address(db_host)).address
    hidden = settings["internal_only"] or is_of_host(address, source.host)
    blank = [InboundLink(pinned=False, enable=not hidden)]
    theirs = source.settings
    if not theirs or (source.key, theirs["protocol"], theirs.get("port")) != (
        key,
        settings["protocol"],
        settings["port"],
    ):
        return blank
    return [copied(link, hidden) for link in source.links] or blank

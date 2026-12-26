import random
import string
from enum import Enum
from typing import Optional, List, Union, Tuple

from sqlalchemy import String, cast, or_
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy.orm.attributes import flag_modified

from src.activity.changes import diff, snapshot
from src.activity.service import record
from src.hosts.models import Host, HostZone
from src.hosts.schemas import (
    HostCreate,
    HostModify,
    HostZoneCreate,
    HostZoneModify,
    slashed_path,
)
from src.inbounds.accounts import is_on, switched
from src.inbounds.models import Inbound
from src.inbounds.schemas import InboundCreate
from src.inbounds.service import switches_only
import src.inbounds.service as inbound_service

HostSortingOptions = Enum(
    "HostSortingOptions",
    {
        "created": Host.created_at.asc(),
        "-created": Host.created_at.desc(),
        "modified": Host.modified_at.asc(),
        "-modified": Host.modified_at.desc(),
        "domain": Host.domain.asc(),
        "-domain": Host.domain.desc(),
        "name": Host.name.asc(),
        "-name": Host.name.desc(),
        "ip": Host.ip.asc(),
        "-ip": Host.ip.desc(),
    },
)

HostZoneSortingOptions = Enum(
    "HostZoneSortingOptions",
    {
        "created": HostZone.created_at.asc(),
        "-created": HostZone.created_at.desc(),
        "modified": HostZone.modified_at.asc(),
        "-modified": HostZone.modified_at.desc(),
        "name": HostZone.name.asc(),
        "-name": HostZone.name.desc(),
    },
)


def _record_host(
    db: Session, action: str, row: Host, details: Optional[dict] = None
) -> None:
    record(
        db,
        action,
        summary=f"Host {row.name} {action.split('.')[1]}",
        details={"host_id": row.id, **(details or {})},
    )


def filled_ip(host: HostCreate, db_host: Optional[Host] = None) -> str:
    """A blank ip is the domain, and an ip that was the domain follows it."""
    followed = db_host is not None and host.ip == db_host.ip == db_host.domain
    return host.domain if followed or not host.ip else host.ip


PASSWORD_REQUIRED = (
    "Enter the password again: the panel address, port, path or HTTPS changed"
)
PASSWORD_MISSING = "Enter the password first: this host has none, so it cannot be on"


class PasswordRequired(ValueError):
    """Its text is for the admin."""


def create_host(db: Session, host: HostCreate, db_host_zone: HostZone = None):
    require_password(None, host)
    db_host = Host(
        name=host.name,
        host_zone_id=1 if db_host_zone is None else db_host_zone.id,
        domain=host.domain,
        port=host.port,
        ip=filled_ip(host),
        link_address=host.link_address,
        username=host.username,
        password=host.password,
        api_path=host.api_path,
        enable=host.enable,
        master=host.master,
        type=host.type,
    )

    db.add(db_host)
    db.flush()
    _record_host(db, "host.created", db_host)
    db.commit()
    db.refresh(db_host)
    return db_host


def connection_moved(db_host: Host, modify: HostModify) -> bool:
    """True when the saved password would be sent somewhere else, or unencrypted."""

    def target(host):
        # the same address the x-ui client uses
        return (
            (host.domain or host.ip or "").strip(),
            host.port,
            slashed_path(host.api_path or ""),
        )

    https_off = bool(db_host.master) and not modify.master
    return https_off or target(db_host) != target(modify)


def require_password(
    db_host: Optional[Host], host: Union[HostCreate, HostModify]
) -> None:
    if (host.password or "").strip():
        return
    if db_host and connection_moved(db_host, host):
        raise PasswordRequired(PASSWORD_REQUIRED)
    was_on = db_host and db_host.enable
    if host.enable and not was_on and not (db_host and db_host.password):
        raise PasswordRequired(PASSWORD_MISSING)


def update_host(db: Session, db_host: Host, modify: HostModify):
    require_password(db_host, modify)
    new_password = (modify.password or "").strip()
    turned = bool(modify.enable) != bool(db_host.enable)
    moved = connection_moved(db_host, modify) or (
        (db_host.type, bool(db_host.master)) != (modify.type, bool(modify.master))
    )

    before = snapshot("host", db_host)
    were_on = [(i, is_on(i)) for i in db_host.inbounds] if turned or moved else []
    ip = filled_ip(modify, db_host)  # reads the old domain
    db_host.name = modify.name
    db_host.host_zone_id = modify.host_zone_id
    db_host.domain = modify.domain
    db_host.username = modify.username
    if new_password:
        db_host.password = modify.password
    db_host.ip = ip
    # a client that does not know the field must not clear it
    if "link_address" in modify.__fields_set__:
        db_host.link_address = modify.link_address
    db_host.port = modify.port
    db_host.api_path = modify.api_path
    db_host.master = modify.master
    db_host.enable = modify.enable
    db_host.type = modify.type
    for db_inbound, was_on in were_on:
        switched(db_inbound, was_on, moved)
        flag_modified(db_inbound, "modified_at")  # nobody edited the inbound
    changes = diff("host", before, db_host)
    if changes:
        _record_host(db, "host.edited", db_host, changes)
    db.commit()
    db.refresh(db_host)

    return db_host


def copy_host(db: Session, db_host: Host):

    ip = ".".join(map(str, (random.randint(0, 255) for _ in range(4))))

    domain_prefix = "".join(random.choice(string.ascii_lowercase) for _ in range(3))

    new_domain = domain_prefix + "." + db_host.domain

    new_db_host = Host(
        name=db_host.name + " Clone",
        host_zone_id=db_host.host_zone_id,
        domain=new_domain,
        port=db_host.port,
        ip=ip,
        username=db_host.username,
        password="",  # the made-up domain may belong to someone else
        api_path=db_host.api_path,
        enable=False,
        master=db_host.master,
        type=db_host.type,
    )

    db.add(new_db_host)
    db.flush()
    _record_host(db, "host.copied", new_db_host, {"copy_of": db_host.id})
    db.commit()
    db.refresh(new_db_host)

    for db_inbound in db_host.inbounds:
        # not checked: an old row may have a blank name
        new_inbound = InboundCreate.construct(
            remark=db_inbound.remark,
            host_id=new_db_host.id,
            key=db_inbound.key,
            enable=bool(db_inbound.enable),
            flow=db_inbound.flow,
            type=db_inbound.type,
        )

        # no link: its address would be the made-up one
        inbound_service.create_inbound(
            db=db, db_host=new_db_host, inbound=new_inbound, with_link=False
        )

    return new_db_host


def host_search(q: str):
    return or_(
        Host.name.ilike(f"%{q}%"),
        Host.domain.ilike(f"%{q}%"),
        Host.ip.ilike(f"%{q}%"),
        cast(Host.port, String).ilike(f"%{q}%"),
    )


def get_hosts(
    db: Session,
    offset: Optional[int] = None,
    limit: Optional[int] = None,
    sort: Optional[List[HostSortingOptions]] = None,
    q: str = None,
    enable: int = -1,
    return_with_count: bool = True,
    host_zone_id: int = 0,
) -> Tuple[List[Host], int]:
    query = db.query(Host).options(
        joinedload(Host.host_zone), switches_only(selectinload(Host.inbounds))
    )

    if host_zone_id:
        query = query.filter(Host.host_zone_id == host_zone_id)

    if enable >= 0:
        query = query.filter(Host.enable == (True if enable > 0 else False))

    if q:
        query = query.filter(host_search(q))

    if sort:
        query = query.order_by(*(opt.value for opt in sort))

    count = query.count()

    if offset:
        query = query.offset(offset)
    if limit:
        query = query.limit(limit)

    if return_with_count:
        return query.all(), count
    else:
        return query.all()


def remove_host(db: Session, db_host: Host):
    _record_host(db, "host.deleted", db_host)
    db.delete(db_host)
    db.commit()
    return db_host


def get_host(db: Session, host_id: int, lock: bool = False):
    """`lock`: the row as it is now, and until the commit nobody else turns the host
    or one of its inbounds on or off, or adds an inbound."""
    query = db.query(Host).filter(Host.id == host_id)
    if lock:
        query = query.with_for_update().populate_existing()
    return query.first()


# HostZone CRUDs


def _record_zone(
    db: Session, action: str, row: HostZone, details: Optional[dict] = None
) -> None:
    record(
        db,
        action,
        summary=f"Host zone {row.name} {action.split('.')[1]}",
        details={"host_zone_id": row.id, **(details or {})},
    )


def create_host_zone(db: Session, host_zone: HostZoneCreate):
    db_host_zone = HostZone(
        name=host_zone.name,
        description=host_zone.description,
        max_account=host_zone.max_account,
        enable=host_zone.enable,
    )

    db.add(db_host_zone)
    db.flush()
    _record_zone(db, "zone.created", db_host_zone)
    db.commit()
    db.refresh(db_host_zone)
    return db_host_zone


def update_host_zone(db: Session, db_host_zone: HostZone, modify: HostZoneModify):
    before = snapshot("zone", db_host_zone)
    db_host_zone.name = modify.name
    db_host_zone.description = modify.description
    db_host_zone.max_account = modify.max_account
    db_host_zone.enable = modify.enable
    changes = diff("zone", before, db_host_zone)
    if changes:
        _record_zone(db, "zone.edited", db_host_zone, changes)
    db.commit()
    db.refresh(db_host_zone)

    return db_host_zone


def get_host_zones(
    db: Session,
    offset: Optional[int] = None,
    limit: Optional[int] = None,
    sort: Optional[List[HostZoneSortingOptions]] = None,
    q: str = None,
    enable: int = -1,
    return_with_count: bool = True,
) -> Tuple[List[HostZone], int]:
    query = db.query(HostZone)

    if enable >= 0:
        query = query.filter(HostZone.enable == (True if enable > 0 else False))

    if q:
        query = query.filter(
            or_(
                HostZone.name.ilike(f"%{q}%"),
                HostZone.description.ilike(f"%{q}%"),
            )
        )

    if sort:
        query = query.order_by(*(opt.value for opt in sort))

    count = query.count()

    if offset:
        query = query.offset(offset)
    if limit:
        query = query.limit(limit)

    if return_with_count:
        return query.all(), count
    else:
        return query.all()


def remove_host_zone(db: Session, db_host_zone: HostZone):
    _record_zone(db, "zone.deleted", db_host_zone)
    db.delete(db_host_zone)
    db.commit()
    return db_host_zone


def get_host_zone(db: Session, host_zone_id: int) -> HostZone:
    return db.query(HostZone).filter(HostZone.id == host_zone_id).first()

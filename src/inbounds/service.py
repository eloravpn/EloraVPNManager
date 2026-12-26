from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy.orm.attributes import flag_modified

from src.activity.changes import diff, snapshot
from src.activity.service import record
from src.hosts.models import Host
from src.hosts.schemas import PickedInbound
from src.inbounds.accounts import is_on, switched
from src.inbounds.links import link_search, name_of
from src.inbounds.models import Inbound, InboundLink
from src.inbounds.schemas import (
    ACCOUNTS_OFF_PENDING,
    InboundCreate,
    InboundLinkCreate,
    InboundModify,
    InboundSecurity,
    PinnedLink,
)

InboundSortingOptions = Enum(
    "InboundSortingOptions",
    {
        "created": Inbound.created_at.asc(),
        "-created": Inbound.created_at.desc(),
        "modified": Inbound.modified_at.asc(),
        "-modified": Inbound.modified_at.desc(),
        "remark": Inbound.remark.asc(),
        "-remark": Inbound.remark.desc(),
    },
)


def _record_inbound(
    db: Session, action: str, row: Inbound, details: Optional[dict] = None
) -> None:
    record(
        db,
        action,
        summary=f"Inbound {row.remark} {action.split('.')[1]}",
        details={"inbound_id": row.id, **(details or {})},
    )


def record_link(
    db: Session, action: str, row: InboundLink, details: Optional[dict] = None
) -> None:
    record(
        db,
        action,
        summary=f"Link {name_of(row)} {action.split('.')[1]}",
        details={"link_id": row.id, "inbound_id": row.inbound_id, **(details or {})},
    )


def create_inbound(
    db: Session,
    db_host: Host,
    inbound: InboundCreate,
    settings: Optional[Dict[str, Any]] = None,
    links: Sequence[InboundLink] = (),
):
    """`settings` as read from x-ui. The caller commits."""
    # customers cannot reach one that listens only on its own server
    shown = not (settings or {}).get("internal_only")
    db_inbound = Inbound(
        remark=inbound.remark,
        host_id=db_host.id,
        key=inbound.key,
        enable=inbound.enable,
        flow=inbound.flow,
        type=inbound.type,
        settings=settings,
        # x-ui may hold accounts from before, on and with another flow
        accounts_off=(
            None if db_host.enable and inbound.enable else ACCOUNTS_OFF_PENDING
        ),
        flow_pending=True,
        # unused, but the previous version cannot show a row without them
        port=0,
        domain="",
        request_host="",
        sni="",
        address="",
        path="",
        develop=False,
        security=InboundSecurity.tls,
        # one with every field as in x-ui
        links=list(links) or [InboundLink(pinned=False, enable=shown)],
    )

    db.add(db_inbound)
    db.flush()
    _record_inbound(db, "inbound.created", db_inbound)
    return db_inbound


def ask_flow(db_inbound: Inbound) -> None:
    db_inbound.flow_pending = True  # the cleanup job gives it to the accounts
    # written also when it was set here: the job may have cleared it since
    flag_modified(db_inbound, "flow_pending")


def _set_flow(db_inbound: Inbound, flow: Optional[str]) -> None:
    if (db_inbound.flow or None) != (flow or None):
        ask_flow(db_inbound)
    db_inbound.flow = flow


def edit_picked(db: Session, db_inbound: Inbound, picked: PickedInbound) -> None:
    """The caller commits."""
    before = snapshot("inbound", db_inbound)
    db_inbound.remark = picked.remark
    _set_flow(db_inbound, picked.flow)
    changes = diff("inbound", before, db_inbound)
    if changes:
        # an edit of its host may have asked to keep the old time
        db_inbound.modified_at = datetime.utcnow()
        _record_inbound(db, "inbound.edited", db_inbound, changes)


def update_inbound(db: Session, db_inbound: Inbound, modify: InboundModify):
    before, was_on = snapshot("inbound", db_inbound), is_on(db_inbound)
    moved = db_inbound.key != modify.key
    if moved:
        # these describe another x-ui inbound
        for name in ("settings", "missing_since", "other_protocol"):
            setattr(db_inbound, name, None)
            # written also when it was empty here: a job may have filled it since
            flag_modified(db_inbound, name)
        ask_flow(db_inbound)

    db_inbound.remark = modify.remark
    db_inbound.key = modify.key
    db_inbound.enable = modify.enable
    _set_flow(db_inbound, modify.flow)
    db_inbound.type = modify.type
    switched(db_inbound, was_on, moved)
    changes = diff("inbound", before, db_inbound)
    if changes:
        _record_inbound(db, "inbound.edited", db_inbound, changes)
    db.commit()
    db.refresh(db_inbound)

    return db_inbound


def switches_only(inbounds):
    """What a host shows of its inbounds, without their large settings."""
    return inbounds.load_only(Inbound.host_id, Inbound.enable, Inbound.accounts_off)


def get_inbounds(
    db: Session,
    offset: Optional[int] = None,
    limit: Optional[int] = None,
    sort: Optional[List[InboundSortingOptions]] = [InboundSortingOptions["remark"]],
    q: str = None,
    enable: int = -1,
    host_id: int = 0,
    return_with_count: bool = True,
) -> Tuple[List[Inbound], int]:
    query = db.query(Inbound).options(
        joinedload(Inbound.host).joinedload(Host.host_zone),
        switches_only(joinedload(Inbound.host).selectinload(Host.inbounds)),
        selectinload(Inbound.links),
    )

    if enable >= 0:
        query = query.filter(Inbound.enable == (True if enable > 0 else False))

    if host_id > 0:
        query = query.filter(Inbound.host_id == host_id)

    if q:
        query = query.filter(
            or_(
                Inbound.remark.ilike(f"%{q}%"),
                Inbound.host.has(Host.name.ilike(f"%{q}%")),
                Inbound.links.any(link_search(q)),
            )
        )

    # the id last: equal values in another order would break the pages
    query = query.order_by(*(opt.value for opt in sort or ()), Inbound.id)

    count = query.count()

    if offset:
        query = query.offset(offset)
    if limit:
        query = query.limit(limit)

    if return_with_count:
        return query.all(), count
    else:
        return query.all()


def remove_inbound(db: Session, db_inbound: Inbound, elora_only: bool = False):
    """The caller commits."""
    details = {"elora_only": True} if elora_only else None
    _record_inbound(db, "inbound.deleted", db_inbound, details)
    db.delete(db_inbound)


def get_inbound(db: Session, inbound_id: int, lock: bool = False):
    """`lock`: as in the hosts' get_host, for the host of this inbound."""
    if lock:
        # the host first, as everywhere, so that two requests never wait for each other
        host = db.query(Host).filter(Host.inbounds.any(Inbound.id == inbound_id))
        host.with_for_update().populate_existing().first()
    query = db.query(Inbound).filter(Inbound.id == inbound_id)
    return (query.populate_existing() if lock else query).first()


LinkSchema = Union[InboundLinkCreate, PinnedLink]


def needs_address(db_inbound: Inbound, link: LinkSchema) -> bool:
    """Customers cannot reach an inbound that listens only on its own server."""
    return bool(
        isinstance(link, InboundLinkCreate)
        and link.enable
        and not link.develop
        and (db_inbound.settings or {}).get("internal_only")
        and not (link.address and link.port)
    )


def create_link(db: Session, link: LinkSchema, copy_of: Optional[InboundLink] = None):
    db_link = InboundLink(**link.dict(), pinned=isinstance(link, PinnedLink))
    db.add(db_link)
    db.flush()
    if copy_of:
        record_link(db, "inbound_link.copied", db_link, {"copy_of": copy_of.id})
    else:
        record_link(db, "inbound_link.created", db_link)
    db.commit()
    db.refresh(db_link)
    return db_link


def update_link(db: Session, db_link: InboundLink, modify: LinkSchema):
    before = snapshot("inbound_link", db_link)
    for name, value in modify.dict().items():
        setattr(db_link, name, value)
    changes = diff("inbound_link", before, db_link)
    if changes:
        record_link(db, "inbound_link.edited", db_link, changes)
    db.commit()
    db.refresh(db_link)
    return db_link


def copy_link(db: Session, db_link: InboundLink):
    """Raises ValueError when the link holds a value that no link may have."""
    schema = PinnedLink if db_link.pinned else InboundLinkCreate
    values = {name: getattr(db_link, name) for name in schema.__fields__}
    if db_link.pinned:
        # rows from before the links table may hold NULL
        for name in ("domain", "host", "sni", "address", "path"):
            values[name] = values[name] or ""
    ending = " Clone"
    longest = InboundLink.remark.type.length - len(ending)
    values["remark"] = (name_of(db_link) or "")[:longest] + ending
    values["enable"] = bool(db_link.enable)
    values["develop"] = True
    return create_link(db, schema(**values), copy_of=db_link)


def remove_link(db: Session, db_link: InboundLink):
    record_link(db, "inbound_link.deleted", db_link)
    db.delete(db_link)
    db.commit()


def get_link(db: Session, link_id: int):
    return db.query(InboundLink).filter(InboundLink.id == link_id).first()

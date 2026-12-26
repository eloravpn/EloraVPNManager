from enum import Enum
from typing import List, Tuple, Optional, Union

from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy.orm.attributes import flag_modified

from src.hosts.models import Host
from src.inbounds.links import link_search, name_of
from src.inbounds.models import Inbound, InboundLink
from src.inbounds.schemas import (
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


def create_inbound(
    db: Session, db_host: Host, inbound: InboundCreate, with_link: bool = True
):
    db_inbound = Inbound(
        remark=inbound.remark,
        host_id=db_host.id,
        key=inbound.key,
        enable=inbound.enable,
        flow=inbound.flow,
        type=inbound.type,
        # unused, but the previous version cannot show a row without them
        port=0,
        domain="",
        request_host="",
        sni="",
        address="",
        path="",
        develop=False,
        security=InboundSecurity.tls,
        # every field as in x-ui
        links=[InboundLink(pinned=False)] if with_link else [],
    )

    db.add(db_inbound)
    db.commit()
    db.refresh(db_inbound)
    return db_inbound


def update_inbound(db: Session, db_inbound: Inbound, modify: InboundModify):
    if (db_inbound.host_id, db_inbound.key) != (modify.host_id, modify.key):
        # these describe another x-ui inbound
        for name in ("settings", "missing_since", "other_protocol"):
            setattr(db_inbound, name, None)
            # written also when it was empty here: a job may have filled it since
            flag_modified(db_inbound, name)

    db_inbound.host_id = modify.host_id
    db_inbound.remark = modify.remark
    db_inbound.key = modify.key
    db_inbound.enable = modify.enable
    db_inbound.flow = modify.flow
    db_inbound.type = modify.type

    db.commit()
    db.refresh(db_inbound)

    return db_inbound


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


def remove_inbound(db: Session, db_inbound: Inbound):
    db.delete(db_inbound)
    db.commit()
    return db_inbound


def get_inbound(db: Session, inbound_id: int):
    return db.query(Inbound).filter(Inbound.id == inbound_id).first()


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


def create_link(db: Session, link: LinkSchema):
    db_link = InboundLink(**link.dict(), pinned=isinstance(link, PinnedLink))
    db.add(db_link)
    db.commit()
    db.refresh(db_link)
    return db_link


def update_link(db: Session, db_link: InboundLink, modify: LinkSchema):
    for name, value in modify.dict().items():
        setattr(db_link, name, value)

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
    return create_link(db, schema(**values))


def remove_link(db: Session, db_link: InboundLink):
    db.delete(db_link)
    db.commit()


def get_link(db: Session, link_id: int):
    return db.query(InboundLink).filter(InboundLink.id == link_id).first()

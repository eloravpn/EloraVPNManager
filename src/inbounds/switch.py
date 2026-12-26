"""Turns pinned links into links that follow x-ui.

The admin sees the old and the new link first. Only a link that would still
become exactly the shown one is switched.
"""

from types import SimpleNamespace
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Query, Session, joinedload

from src.inbounds import writer
from src.inbounds.links import (
    CANNOT_WRITE,
    NOT_READ,
    host_address,
    name_of,
    values_of,
    write_link,
)
from src.inbounds.models import PREVIEW_UUID, Inbound, InboundLink
from src.inbounds.schemas import MAX_SWITCHED
from src.inbounds.service import record_link

PAUSED = "This inbound is missing in x-ui or has another type there."
CHANGED = "Something changed. Check the links again."

NETWORKS = {"splithttp": "xhttp", "http": None}  # http is no longer in Xray
TLS_FIELDS = ("sni", "finger_print")
REALITY_FIELDS = ("pbk", "sid", "spx")


def switched(link: InboundLink) -> Dict[str, Any]:
    """The columns of the link that follows x-ui and gives customers the same."""
    settings = link.inbound.settings
    blank = writer.defaults(settings, host_address(link.inbound.host))
    network = NETWORKS.get(link.network, link.network)
    security = link.security or blank.security
    transport = settings.get("transport") or {}
    # with its own network or security a link gets none of these from x-ui
    if network and network != blank.network:
        transport = {}
        blank = blank._replace(path=None, host=None)
    if security != blank.security:
        blank = blank._replace(
            sni=None, fingerprint=None, alpns=None, pbk=None, sid=None, spx=None
        )

    values = {
        "address": link.address,
        "port": link.port,
        "network": network,
        "security": link.security,
    }
    # only what the old link delivered
    if writer.uses_path(network or blank.network, transport):
        values.update(path=link.path, host=link.host)
    if security != "none":
        values.update({name: getattr(link, name) for name in TLS_FIELDS})
    if security == "tls":
        values["alpns"] = _alpns(link)
    if security == "reality":
        values.update({name: getattr(link, name) for name in REALITY_FIELDS})

    theirs = {**blank._asdict(), "finger_print": blank.fingerprint or "none"}
    result = dict.fromkeys(
        ("path", "host", "alpns", "type", *TLS_FIELDS, *REALITY_FIELDS)
    )
    for name, value in values.items():
        result[name] = None if not value or value == theirs[name] else value
    same_name = (link.remark or "") == (link.inbound.remark or "")
    result["remark"] = None if same_name else link.remark
    return result


def _plain(address: Optional[str]) -> str:
    return (address or "").strip().strip("[]").rstrip(".").lower()


def copied(link: InboundLink, internal_only: bool) -> InboundLink:
    """The link for the same inbound on another host; it follows x-ui.

    The admin checks it before customers see it when it had fixed values, or an
    address that may still lead to the old server."""
    host = link.inbound.host
    old = {_plain(one) for one in (host.domain, host.link_address, host.ip)}
    values = switched(link)
    if _plain(values["address"]) in old:
        values["address"] = None
    return InboundLink(
        **values,
        domain=None if _plain(link.domain) in old else link.domain,
        enable=bool(link.enable)
        and not (link.pinned or values["address"] or internal_only),
        develop=bool(link.develop),
        pinned=False,
    )


def _alpns(link: InboundLink) -> Optional[List[str]]:
    try:
        alpns = link.alpns
    except ValueError:
        return None  # the old link could not be written with it either
    readable = isinstance(alpns, list) and all(isinstance(a, str) for a in alpns)
    return alpns if readable else None


def preview(link: InboundLink) -> Dict[str, Any]:
    inbound, new, problem, kept = link.inbound, None, None, {}
    if not inbound.settings:
        problem = NOT_READ
    elif inbound.paused:
        problem = PAUSED
    else:
        try:
            columns = switched(link)
            # not a row: a row here would be saved with the inbound
            following = SimpleNamespace(**columns, inbound=inbound, pinned=False)
            new = write_link(
                following,
                PREVIEW_UUID,
                values_of(following).address,
                name_of(following),
            )
            kept = {name: value for name, value in columns.items() if value is not None}
        except writer.NoLink as error:
            problem = str(error)
        except Exception:
            problem = CANNOT_WRITE
    return {
        "id": link.id,
        "name": link.remark,
        "inbound": inbound.remark,
        "old": link.preview,
        "new": new,
        "problem": problem,
        "kept": kept,
    }


def _pinned(db: Session) -> Query:
    return (
        db.query(InboundLink)
        .join(Inbound, Inbound.id == InboundLink.inbound_id)
        .options(joinedload(InboundLink.inbound).joinedload(Inbound.host))
        .filter(InboundLink.pinned.is_(True))
    )


def pinned_links_of_host(db: Session, host_id: int) -> List[InboundLink]:
    return (
        _pinned(db)
        .filter(Inbound.host_id == host_id)
        .order_by(Inbound.remark, InboundLink.remark, InboundLink.id)
        .limit(MAX_SWITCHED)
        .all()
    )


def pinned_link(db: Session, link_id: int) -> Optional[InboundLink]:
    return _pinned(db).filter(InboundLink.id == link_id).first()


def switch(db: Session, shown: Dict[int, str]) -> bool:
    """All of them, or none when one would now differ from what was shown."""
    links = (
        _pinned(db)
        .filter(InboundLink.id.in_(shown))
        .order_by(InboundLink.id)
        .with_for_update(of=InboundLink)
        .populate_existing()
        .all()
    )
    if len(links) != len(shown) or any(
        preview(link)["new"] != shown[link.id] for link in links
    ):
        db.rollback()
        return False
    for link in links:
        for name, value in switched(link).items():
            setattr(link, name, value)
        link.pinned = False
        record_link(db, "inbound_link.switched", link)
    db.commit()
    return True

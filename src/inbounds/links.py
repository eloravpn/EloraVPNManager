"""The links that customers get for an inbound.

A pinned link (`pinned`) is written from its own values, as before links could
follow x-ui. In every other link a blank field means: as in x-ui.
"""

from typing import List, Optional

from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session, joinedload

from src.hosts.models import Host, HostZone
from src.inbounds import writer
from src.inbounds.models import Inbound, InboundLink
from src.inbounds.schemas import InboundFingerPrint, InboundNetwork, InboundSecurity
from src.inbounds.writer import NoLink, Own
from src.utils import xray

NOT_READ = "Elora has not read this inbound from x-ui yet."
CANNOT_WRITE = "This link cannot be written. Check its settings."


def own_values(link: InboundLink) -> Own:
    return Own(
        address=link.address,
        port=link.port,
        security=link.security,
        network=link.network,
        sni=link.sni,
        host=link.host,
        path=link.path,
        fingerprint=link.finger_print,
        alpns=link.alpns,
        pbk=link.pbk,
        sid=link.sid,
        spx=link.spx,
    )


def host_address(host: Host) -> str:
    return host.link_address or host.domain or host.ip or ""


def values_of(link: InboundLink) -> Own:
    """What a customer gets: the link's own values, then x-ui's."""
    own = own_values(link)
    if link.pinned or not link.inbound.settings:
        return own
    blank = writer.defaults(link.inbound.settings, host_address(link.inbound.host))
    return Own(*(mine or theirs for mine, theirs in zip(own, blank)))


def name_of(link: InboundLink) -> Optional[str]:
    return link.remark if link.pinned else link.remark or link.inbound.remark or ""


def write_link(
    link: InboundLink, uuid: str, address: Optional[str], remark: str
) -> str:
    """Raises NoLink with a text for the admin when a following link cannot work."""
    flow = link.inbound.flow.value if link.inbound.flow else None
    if not link.pinned:
        if not link.inbound.settings:
            raise NoLink(NOT_READ)
        return writer.write(
            link.inbound.settings,
            own_values(link)._replace(address=address),
            host_address=host_address(link.inbound.host),
            uuid=uuid,
            flow=flow,
            name=remark,
        )
    return xray.generate_vless_config(
        address=address,
        # an empty column fails here: "security=None" would be a broken link
        network_type=InboundNetwork(link.network).value,
        port=link.port,
        uuid=uuid,
        host=link.host,
        sni=link.sni,
        fp=InboundFingerPrint(link.finger_print).value,
        path=link.path,
        security=InboundSecurity(link.security).value,
        sid=link.sid,
        pbk=link.pbk,
        spx=link.spx,
        flow=flow,
        remark=remark,
        alpns=link.alpns,
    )


def problem_of(link: InboundLink, uuid: str) -> Optional[str]:
    """Why customers cannot get this link, or None."""
    try:
        write_link(link, uuid, values_of(link).address, name_of(link))
    except NoLink as error:
        return str(error)
    except Exception:
        return CANNOT_WRITE
    return None


def is_shown(link: InboundLink, develop: bool = False) -> bool:
    return bool(
        link.enable
        and link.inbound.enable
        and link.inbound.host.enable
        and (link.develop is not True or develop is True)
        and (link.pinned or (link.inbound.settings or {}).get("enable") is not False)
    )


def link_search(q: str):
    text = f"%{q}%"

    # settings hold passwords: only these fields, never the whole column
    def in_x_ui(*path: str):
        return Inbound.settings[path].as_string().ilike(text)

    def blank(column, *found):
        return and_(
            func.coalesce(column, "") == "", InboundLink.inbound.has(or_(*found))
        )

    # x-ui's value is in the link only when the link has not left x-ui's kind
    def as_in_x_ui(column, name):
        return or_(
            func.coalesce(column, "") == "",
            column == Inbound.settings[name].as_string(),
        )

    return or_(
        InboundLink.remark.ilike(text),
        InboundLink.domain.ilike(text),
        InboundLink.address.ilike(text),
        InboundLink.host.ilike(text),
        InboundLink.sni.ilike(text),
        and_(
            InboundLink.pinned.is_(False),
            or_(
                blank(InboundLink.remark, Inbound.remark.ilike(text)),
                blank(
                    InboundLink.address,
                    and_(
                        # its own link has no address then
                        Inbound.settings["internal_only"].as_boolean().is_not(True),
                        or_(
                            in_x_ui("address"),
                            and_(
                                Inbound.settings[("address",)].as_string().is_(None),
                                Inbound.host.has(
                                    func.coalesce(
                                        func.nullif(Host.link_address, ""),
                                        func.nullif(Host.domain, ""),
                                        Host.ip,
                                    ).ilike(text)
                                ),
                            ),
                        ),
                    ),
                ),
                blank(
                    InboundLink.host,
                    and_(
                        as_in_x_ui(InboundLink.network, "network"),
                        in_x_ui("transport", "host"),
                    ),
                ),
                blank(
                    InboundLink.sni,
                    and_(
                        as_in_x_ui(InboundLink.security, "security"),
                        or_(in_x_ui("tls", "sni"), in_x_ui("reality", "sni")),
                    ),
                ),
            ),
        ),
    )


def get_links_of_zone(
    db: Session, host_zone_id: int, q: Optional[str] = None
) -> List[InboundLink]:
    query = (
        db.query(InboundLink)
        .join(Inbound, Inbound.id == InboundLink.inbound_id)
        .options(joinedload(InboundLink.inbound).joinedload(Inbound.host))
    )

    if q:
        query = query.filter(link_search(q))

    if host_zone_id > 0:
        query = query.join(Host, Host.id == Inbound.host_id)
        query = query.join(HostZone, HostZone.id == Host.host_zone_id)
        query = query.filter(HostZone.id == host_zone_id)

    name = case(
        (InboundLink.pinned, InboundLink.remark),
        else_=func.coalesce(func.nullif(InboundLink.remark, ""), Inbound.remark),
    )
    return query.order_by(name, InboundLink.id).all()

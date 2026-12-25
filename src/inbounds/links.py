"""The links that customers get for an inbound."""

from typing import List, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from src.hosts.models import Host, HostZone
from src.inbounds.models import Inbound, InboundLink
from src.inbounds.schemas import InboundFingerPrint, InboundNetwork, InboundSecurity
from src.utils import xray


def write_link(
    link: InboundLink, uuid: str, address: Optional[str], remark: str
) -> str:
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
        flow=link.inbound.flow.value if link.inbound.flow else None,
        remark=remark,
        alpns=link.alpns,
    )


def is_shown(link: InboundLink, develop: bool = False) -> bool:
    return bool(
        link.enable
        and link.inbound.enable
        and link.inbound.host.enable
        and (link.develop is not True or develop is True)
    )


def get_links_of_zone(
    db: Session, host_zone_id: int, q: Optional[str] = None
) -> List[InboundLink]:
    query = db.query(InboundLink).options(
        joinedload(InboundLink.inbound).joinedload(Inbound.host)
    )

    if q:
        query = query.filter(
            or_(
                InboundLink.remark.ilike(f"%{q}%"),
                InboundLink.domain.ilike(f"%{q}%"),
                InboundLink.address.ilike(f"%{q}%"),
                InboundLink.host.ilike(f"%{q}%"),
                InboundLink.sni.ilike(f"%{q}%"),
            )
        )

    if host_zone_id > 0:
        query = query.join(Inbound, Inbound.id == InboundLink.inbound_id)
        query = query.join(Host, Host.id == Inbound.host_id)
        query = query.join(HostZone, HostZone.id == Host.host_zone_id)
        query = query.filter(HostZone.id == host_zone_id)

    return query.order_by(InboundLink.remark, InboundLink.id).all()

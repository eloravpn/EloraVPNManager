import base64
import secrets
import socket
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from starlette.responses import HTMLResponse, PlainTextResponse

import src.accounts.service as account_service
from src import config
from src.database import get_db
from src.inbound_configs.service import get_inbound_configs
from src.subscription.service import (
    build_legacy_status_link,
    build_subscription_headers,
    build_subscription_page,
    page_headers,
    supports_subscription_headers,
    wants_page,
)
from src.utils import xray

router = APIRouter()


# logger = logging.getLogger('uvicorn.error')


def _build_inbound_links(
    inbound_configs,
    uuid: str,
    develop: bool = False,
    address: Optional[str] = None,
    resolve: bool = False,
):
    links = []
    for inbound_config in inbound_configs:
        if not (
            inbound_config.enable
            and inbound_config.inbound.enable
            and inbound_config.inbound.host.enable
            and (inbound_config.develop is not True or develop is True)
        ):
            continue

        inbound_address = address if address else inbound_config.address
        if resolve:
            inbound_address = _get_ip(inbound_address)
            remark = inbound_config.remark + " " + inbound_config.address
        else:
            remark = inbound_config.remark

        links.append(
            xray.generate_vless_config(
                address=inbound_address,
                network_type=inbound_config.network.value,
                port=inbound_config.port,
                uuid=uuid,
                host=inbound_config.host,
                sni=inbound_config.sni,
                fp=inbound_config.finger_print.value,
                path=inbound_config.path,
                security=inbound_config.security.value,
                sid=inbound_config.sid,
                pbk=inbound_config.pbk,
                spx=inbound_config.spx,
                flow=(
                    inbound_config.inbound.flow.value
                    if inbound_config.inbound.flow
                    else None
                ),
                remark=remark,
                alpns=inbound_config.alpns,
            )
        )
    return links


@router.get("/sub/{uuid}", tags=["Subscription"], response_class=PlainTextResponse)
def sub(
    uuid: str,
    request: Request,
    size: int = -1,
    plain: bool = False,
    resolve: bool = False,
    develop: bool = False,
    address: str = None,
    q: str = None,
    info: Optional[bool] = None,
    db: Session = Depends(get_db),
):
    db_account = account_service.get_account_by_uuid(db=db, uuid=uuid)

    if not db_account:
        raise HTTPException(status_code=404, detail="Account not found")

    user_agent = request.headers.get("user-agent") if request else None
    # any option an app or a script sets keeps today's answer
    other_params = (
        plain
        or resolve
        or develop
        or size != -1
        or address is not None
        or q is not None
        or info is not None
    )
    if request and wants_page(
        request.headers.get("accept"), user_agent, other_params=bool(other_params)
    ):
        nonce = secrets.token_urlsafe(16)
        base = (config.SUBSCRIPTION_BASE_URL or "").rstrip("/")
        return HTMLResponse(
            build_subscription_page(
                db_account, f"{base}/{db_account.uuid}" if base else "", nonce
            ),
            headers=page_headers(nonce),
        )

    inbound_configs, _ = get_inbound_configs(
        db=db, host_zone_id=db_account.host_zone_id, q=q
    )

    rows = []
    show_legacy_info = (
        info if info is not None else not supports_subscription_headers(user_agent)
    )
    if show_legacy_info:
        rows.append(build_legacy_status_link(db_account))

    rows.extend(
        _build_inbound_links(
            inbound_configs=inbound_configs,
            uuid=uuid,
            develop=develop,
            address=address,
            resolve=resolve,
        )
    )

    text = ("\n".join(rows) + "\n") if rows else ""
    payload = text.encode("utf-8") if plain else base64.b64encode(text.encode("utf-8"))

    headers = build_subscription_headers(db_account)
    headers["Vary"] = "Accept, User-Agent"
    headers["Cache-Control"] = "no-store"  # it holds live credentials
    return PlainTextResponse(content=payload, headers=headers)


def _get_ip(d):
    """
    This method returns the first IP address string
    that responds as the given domain name
    """
    try:
        return socket.gethostbyname(d)
    except Exception:
        return d

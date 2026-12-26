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
from src.inbounds.links import (
    get_links_of_zone,
    is_shown,
    name_of,
    values_of,
    write_link,
)
from src.logger import logger
from src.subscription.service import (
    build_legacy_status_link,
    build_subscription_headers,
    build_subscription_page,
    page_headers,
    supports_subscription_headers,
    wants_page,
)

router = APIRouter()


# logger = logging.getLogger('uvicorn.error')


def _build_inbound_links(
    links,
    uuid: str,
    develop: bool = False,
    address: Optional[str] = None,
    resolve: bool = False,
):
    rows = []
    for link in links:
        if not is_shown(link, develop):
            continue

        try:
            own_address, remark = values_of(link).address, name_of(link)
            link_address = address if address else own_address
            if resolve:
                link_address = _get_ip(link_address)
                remark = remark + " " + (own_address or "")

            rows.append(write_link(link, uuid, link_address, remark))
        except Exception as error:  # the other links must still reach the customer
            logger.warning(f"Link {link.id} was left out: {type(error).__name__}")
    return rows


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

    links = get_links_of_zone(db=db, host_zone_id=db_account.host_zone_id, q=q)

    rows = []
    show_legacy_info = (
        info if info is not None else not supports_subscription_headers(user_agent)
    )
    if show_legacy_info:
        rows.append(build_legacy_status_link(db_account))

    rows.extend(
        _build_inbound_links(
            links=links,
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

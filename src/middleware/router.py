from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

import src.hosts.service as service
from src.activity.service import record, record_now
from src.admins.schemas import Admin
from src.database import get_db
from src.hosts.check import HostCheck, check_host, customer_addresses
from src.hosts.schemas import HostCheckRequest, HostConnection, HostResponse
from src.inbounds import accounts, service as inbounds_service
from src.inbounds.refresh import (
    apply_list,
    detached_inbounds,
    record_contact,
    refresh_host,
    still_at,
)
from src.inbounds.schemas import ACCOUNTS_OFF_PENDING, InboundResponse
from src.logger import logger
from src.middleware.x_ui import XUIAuthenticationError

middleware_router = APIRouter()

NOT_OFF = "This is on. Turn it off first."
PAUSED = (
    "x-ui no longer has this inbound, or has another type under its id, "
    "so its clients are not deleted."
)


@middleware_router.post(
    "/middleware/hosts/{host_id}/test-connection",
    tags=["Middleware"],
    response_model=HostCheck,
)
def test_host_connection(
    host_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    db_host = service.get_host(db, host_id=host_id)
    if not db_host:
        raise HTTPException(status_code=404, detail="Host not found")

    selected = {i.key: i.remark for i in db_host.inbounds if i.enable}
    addresses = customer_addresses(db_host)  # loads the links, so before the detaching
    db_inbounds = detached_inbounds(db, db_host)
    conn = HostConnection.from_orm(db_host)
    db.commit()  # no transaction stays open while x-ui is asked

    def on_list(items):
        if still_at(db, conn):
            apply_list(db, db_inbounds, items)
            record_contact(db, host_id, None)

    return check_host(conn, selected, addresses, on_list=on_list)


@middleware_router.post(
    "/middleware/hosts/{host_id}/refresh",
    tags=["Middleware"],
    response_model=HostResponse,
)
def refresh_host_inbounds(
    host_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    db_host = service.get_host(db, host_id=host_id)
    if not db_host:
        raise HTTPException(status_code=404, detail="Host not found")

    refresh_host(db, db_host)
    db.expire(db_host)
    db_host = service.get_host(db, host_id=host_id)
    if not db_host:  # deleted meanwhile
        raise HTTPException(status_code=404, detail="Host not found")
    return db_host


@middleware_router.post(
    "/middleware/hosts/test-connection",
    tags=["Middleware"],
    response_model=HostCheck,
)
def test_unsaved_host_connection(
    host: HostCheckRequest,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    password = host.password
    if host.id is not None:
        db_host = service.get_host(db, host_id=host.id)
        if not db_host:
            raise HTTPException(status_code=404, detail="Host not found")
        if not (password or "").strip():
            if service.connection_moved(db_host, host):
                raise HTTPException(status_code=400, detail=service.PASSWORD_REQUIRED)
            password = db_host.password
    db.commit()  # no transaction stays open while x-ui is asked

    return check_host(HostConnection(**{**host.dict(), "password": password}))


@middleware_router.post(
    "/middleware/hosts/{host_id}/turn-off-accounts",
    tags=["Middleware"],
    response_model=HostResponse,
)
def turn_off_host_accounts(
    host_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    db_host = service.get_host(db, host_id, lock=True)
    if not db_host:
        raise HTTPException(status_code=404, detail="Host not found")
    if db_host.enable:
        raise HTTPException(status_code=409, detail=NOT_OFF)

    if accounts.ask_accounts_off(db, host_id, None, ACCOUNTS_OFF_PENDING):
        record(
            db,
            "host.accounts_off_asked",
            summary=f"Host {db_host.name}: turning off its accounts asked",
            details={"host_id": host_id},
        )
    db.commit()
    db.expire_all()
    accounts.turn_off_after(background_tasks, db, host_id)
    return db_host


@middleware_router.post(
    "/middleware/hosts/{host_id}/stop-turning-off",
    tags=["Middleware"],
    response_model=HostResponse,
)
def stop_turning_off_host_accounts(
    host_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    """For a server that is gone. Its accounts may still work there."""
    db_host = service.get_host(db, host_id, lock=True)
    if not db_host:
        raise HTTPException(status_code=404, detail="Host not found")

    if accounts.ask_accounts_off(db, host_id, ACCOUNTS_OFF_PENDING, None):
        record(
            db,
            "host.accounts_off_stopped",
            summary=f"Host {db_host.name}: turning off its accounts stopped",
            details={"host_id": host_id},
        )
    db.commit()
    db.expire_all()
    return db_host


@middleware_router.post(
    "/middleware/inbounds/{inbound_id}/turn-off-accounts",
    tags=["Middleware"],
    response_model=InboundResponse,
)
def turn_off_inbound_accounts(
    inbound_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    db_inbound = inbounds_service.get_inbound(db, inbound_id, lock=True)
    if not db_inbound:
        raise HTTPException(status_code=404, detail="Inbound not found")
    if accounts.is_on(db_inbound):
        raise HTTPException(status_code=409, detail=NOT_OFF)

    host_id = db_inbound.host_id
    if accounts.ask_accounts_off(db, host_id, None, ACCOUNTS_OFF_PENDING, inbound_id):
        record(
            db,
            "inbound.accounts_off_asked",
            summary=f"Inbound {db_inbound.remark}: turning off its accounts asked",
            details={"inbound_id": inbound_id, "host_id": host_id},
        )
    db.commit()
    db.expire_all()
    accounts.turn_off_after(background_tasks, db, host_id)
    return db_inbound


@middleware_router.post(
    "/middleware/inbounds/{inbound_id}/delete-all-clients", tags=["Middleware"]
)
def delete_all_inbound_clients(
    inbound_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    db_inbound = inbounds_service.get_inbound(db, inbound_id)
    if not db_inbound:
        raise HTTPException(status_code=404, detail="Inbound not found")

    with accounts.locked(db, db_inbound.host_id):
        db.expunge_all()  # they may have changed while this waited
        return _delete_clients(db, inbound_id)


def _delete_clients(db: Session, inbound_id: int) -> dict:
    db_inbound = inbounds_service.get_inbound(db, inbound_id)
    if not db_inbound:
        raise HTTPException(status_code=404, detail="Inbound not found")
    if db_inbound.paused:
        raise HTTPException(status_code=409, detail=PAUSED)

    db_host = service.get_host(db, db_inbound.host_id)
    if not db_host:
        raise HTTPException(status_code=404, detail="Host not found")
    db.commit()  # no transaction stays open while x-ui is asked

    try:
        with accounts.sign_in(db_host, for_admin=True) as xui:
            deleted = xui.api.remove_inbound_clients(db_inbound.key)
        record_now(
            "inbound.clients_deleted",
            db=db,
            result="ok" if deleted else "failed",
            summary=(
                f"All clients of inbound {db_inbound.remark} deleted"
                if deleted
                else f"Clients of inbound {db_inbound.remark} not deleted"
            ),
            details={"inbound_id": inbound_id, "host_id": db_host.id},
        )
        if not deleted:
            return {
                "result": "ERROR",
                "error_type": "XUIDeleteError",
                "message": "Failed to delete all clients in this inbound",
                "host_name": db_host.name,
                "inbound_id": inbound_id,
            }

        return {
            "result": "SUCCESS",
            "message": "All clients has been deleted in this inbound!",
            "host_name": db_host.name,
            "inbound_id": inbound_id,
        }

    except Exception as error:
        error_type = type(error).__name__
        # any other error can quote x-ui's reply
        error_message = (
            str(error) if isinstance(error, XUIAuthenticationError) else error_type
        )

        logger.error(
            f"Failed to delete clients on host '{db_host.name}' (Inbound ID: {inbound_id}): {error_type}: {error_message}"
        )
        record_now(
            "inbound.clients_deleted",
            db=db,
            result="failed",
            summary=f"Clients of inbound {db_inbound.remark} not deleted",
            details={
                "inbound_id": inbound_id,
                "host_id": db_host.id,
                "reason": error_type,
            },
        )

        return {
            "result": "ERROR",
            "error_type": error_type,
            "message": error_message,
            "host_name": db_host.name,
            "inbound_id": inbound_id,
        }

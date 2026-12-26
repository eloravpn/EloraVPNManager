from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import src.hosts.service as service
from src.admins.schemas import Admin
from src.database import get_db
from src.hosts.schemas import (
    HostCreate,
    HostResponse,
    HostsResponse,
    HostModify,
    HostZonesResponse,
    HostZoneResponse,
    HostZoneCreate,
    HostZoneModify,
)
from src.inbounds import accounts
from src.inbounds.refresh import refresh_saved_host
from src.inbounds.schemas import ACCOUNTS_OFF_PENDING

host_router = APIRouter()
host_zone_router = APIRouter()


@host_router.post("/hosts/", tags=["Host"], response_model=HostResponse)
def add_host(
    host: HostCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    db_host_zone = service.get_host_zone(db, host.host_zone_id)
    if not db_host_zone:
        raise HTTPException(
            status_code=404,
            detail=f"Host Zone not found with id {host.host_zone_id}",
        )

    try:
        db_host = service.create_host(db=db, db_host_zone=db_host_zone, host=host)
    except service.PasswordRequired as error:
        raise HTTPException(status_code=400, detail=str(error))
    except IntegrityError:
        raise HTTPException(status_code=409, detail="Host already exists")

    if db_host.enable:
        background_tasks.add_task(db.commit)  # it stays open until they end
        background_tasks.add_task(refresh_saved_host, db_host.id)
    return db_host


@host_router.put("/hosts/{host_id}", tags=["Host"], response_model=HostResponse)
def modify_host(
    host_id: int,
    host: HostModify,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    db_host = service.get_host(db, host_id, lock=True)
    if not db_host:
        raise HTTPException(status_code=404, detail="Host not found")

    try:
        db_host = service.update_host(db=db, db_host=db_host, modify=host)
    except service.PasswordRequired as error:
        raise HTTPException(status_code=400, detail=str(error))
    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="Host already exists")

    if db_host.enable:
        background_tasks.add_task(db.commit)  # it stays open until they end
        background_tasks.add_task(refresh_saved_host, db_host.id)
    if db_host.accounts_off == ACCOUNTS_OFF_PENDING:
        # at once: the address may be corrected now
        accounts.turn_off_after(background_tasks, db, host_id)
    return db_host


@host_router.post("/hosts/{host_id}/copy", tags=["Host"], response_model=HostResponse)
def copy_host(
    host_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    db_host = service.get_host(db, host_id=host_id)
    if not db_host:
        raise HTTPException(status_code=404, detail="Host not found")

    return service.copy_host(db=db, db_host=db_host)


@host_router.get("/hosts/{host_id}", tags=["Host"], response_model=HostResponse)
def get_host(
    host_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    db_host = service.get_host(db, host_id)
    if not db_host:
        raise HTTPException(status_code=404, detail="Host not found")

    return db_host


@host_router.delete("/hosts/{host_id}", tags=["Host"])
def delete_host(
    host_id: int,
    elora_only: bool = False,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    """`elora_only` leaves the accounts on the server."""
    if not service.get_host(db, host_id):
        raise HTTPException(status_code=404, detail="Host not found")

    with accounts.locked(db, host_id) as until:
        if not elora_only:
            accounts.delete_on_server(db, host_id, until)
        db_host = service.get_host(db, host_id, lock=True)
        if not db_host:  # deleted meanwhile
            raise HTTPException(status_code=404, detail="Host not found")
        service.remove_host(db=db, db_host=db_host)
    return {}


@host_router.get("/hosts/", tags=["Host"], response_model=HostsResponse)
def get_hosts(
    offset: int = None,
    limit: int = None,
    sort: str = None,
    enable: int = -1,
    q: str = None,
    zone_id: int = 0,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    if sort is not None:
        opts = sort.strip(",").split(",")
        sort = []
        for opt in opts:
            try:
                sort.append(service.HostSortingOptions[opt])
            except KeyError:
                raise HTTPException(
                    status_code=400, detail=f'"{opt}" is not a valid sort option'
                )

    hosts, count = service.get_hosts(
        db=db,
        offset=offset,
        limit=limit,
        enable=enable,
        q=q,
        sort=sort,
        host_zone_id=zone_id,
    )

    return {"hosts": hosts, "total": count}


@host_zone_router.post(
    "/host-zones/", tags=["HostZone"], response_model=HostZoneResponse
)
def add_host(
    host_zone: HostZoneCreate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    try:
        db_host_zone = service.create_host_zone(db=db, host_zone=host_zone)
    except IntegrityError as Error:
        raise HTTPException(status_code=409, detail="Database Error")

    return db_host_zone


@host_zone_router.put(
    "/host-zones/{host_zone_id}", tags=["HostZone"], response_model=HostZoneResponse
)
def modify_host(
    host_zone_id: int,
    host_zone: HostZoneModify,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    db_host_zone = service.get_host_zone(db, host_zone_id)
    if not db_host_zone:
        raise HTTPException(status_code=404, detail="Host Zone not found")

    try:
        db_host_zone = service.update_host_zone(
            db=db, db_host_zone=db_host_zone, modify=host_zone
        )
    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="Database Error")

    return db_host_zone


@host_zone_router.delete("/host-zones/{host_zone_id}", tags=["HostZone"])
def get_host(
    host_zone_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
):
    db_host_zone = service.get_host_zone(db, host_zone_id)
    if not db_host_zone:
        raise HTTPException(status_code=404, detail="Host Zone not found")

    in_use = HTTPException(status_code=409, detail="This zone still has hosts")
    if db_host_zone.hosts:
        raise in_use

    try:
        service.remove_host_zone(db=db, db_host_zone=db_host_zone)
    except IntegrityError:  # a host was added meanwhile
        db.rollback()
        raise in_use
    return {}


@host_zone_router.get(
    "/host-zones/", tags=["HostZone"], response_model=HostZonesResponse
)
def get_host_zones(
    offset: int = None,
    limit: int = None,
    sort: str = None,
    enable: int = -1,
    q: str = None,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    if sort is not None:
        opts = sort.strip(",").split(",")
        sort = []
        for opt in opts:
            try:
                sort.append(service.HostZoneSortingOptions[opt])
            except KeyError:
                raise HTTPException(
                    status_code=400, detail=f'"{opt}" is not a valid sort option'
                )

    host_zones, count = service.get_host_zones(
        db=db, offset=offset, limit=limit, enable=enable, q=q, sort=sort
    )

    return {"host_zones": host_zones, "total": count}

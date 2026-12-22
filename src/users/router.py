from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import src.users.service as service
from src.admins.schemas import Admin
from src.database import get_db
from src.exc import EloraApplicationError
from src.users.schemas import (
    UserCreate,
    UserResponse,
    UserModify,
    UsersResponse,
    UserSegmentsResponse,
    UserLookupResponse,
)

router = APIRouter()


# Declared before /users/{user_id} so "segments" is not parsed as an id.
@router.get("/users/segments", tags=["User"], response_model=UserSegmentsResponse)
def get_user_segments(
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    return service.count_user_segments(db)


def _parse_sort(sort: str) -> list:
    opts = []
    for opt in sort.strip(",").split(","):
        try:
            opts.append(service.UserSortingOptions[opt])
        except KeyError:
            raise HTTPException(
                status_code=400, detail=f'"{opt}" is not a valid sort option'
            )
    return opts


# Also declared before /users/{user_id}.
@router.get("/users/lookup", tags=["User"], response_model=UserLookupResponse)
def lookup_users(
    q: str = None,
    sort: str = "-modified",
    segment: Optional[service.UserSegment] = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(30, ge=1, le=100),
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    users = service.get_users(
        db=db,
        q=q,
        sort=_parse_sort(sort),
        segment=segment,
        offset=offset,
        limit=limit,
        return_with_count=False,
    )
    return {"users": users}


@router.post("/users/", tags=["User"], response_model=UserResponse)
def add_user(
    user: UserCreate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    try:
        db_user = service.create_user(db=db, user=user)

    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="User already exists")

    service.attach_user_stats(db, [db_user])
    return db_user


@router.put("/users/{user_id}", tags=["User"], response_model=UserResponse)
def modify_user(
    user_id: int,
    user: UserModify,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_user = service.get_user(db, user_id)
    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")

    db_user = service.update_user(db=db, db_user=db_user, modify=user)
    service.attach_user_stats(db, [db_user])
    return db_user


@router.get("/users/{user_id}", tags=["User"], response_model=UserResponse)
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_user = service.get_user(db, user_id)
    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")

    service.attach_user_stats(db, [db_user])
    return db_user


@router.delete("/users/{user_id}", tags=["User"])
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_user = service.get_user(db, user_id)
    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")

    try:
        service.remove_user(db=db, db_user=db_user)
    except EloraApplicationError as error:
        raise HTTPException(status_code=409, detail=error.message())
    return {}


@router.get("/users/", tags=["User"], response_model=UsersResponse)
def get_users(
    offset: int = None,
    limit: int = None,
    sort: str = None,
    enable: int = -1,
    is_debt: bool = False,
    q: str = None,
    segment: Optional[service.UserSegment] = None,
    banned: int = -1,
    balance_min: Optional[int] = None,
    balance_max: Optional[int] = None,
    created_from: Optional[datetime] = None,
    created_to: Optional[datetime] = None,
    referral_user_id: Optional[int] = None,
    has_referrer: int = -1,
    with_stats: bool = False,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    if sort is not None:
        sort = _parse_sort(sort)

    # created_at is naive UTC; compare against naive UTC, not the session timezone.
    def _naive_utc(value: Optional[datetime]) -> Optional[datetime]:
        if value is not None and value.tzinfo is not None:
            return value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    created_from = _naive_utc(created_from)
    created_to = _naive_utc(created_to)

    users, count = service.get_users(
        db=db,
        limit=limit,
        offset=offset,
        q=q,
        sort=sort,
        enable=enable,
        is_debt=is_debt,
        segment=segment,
        banned=banned,
        balance_min=balance_min,
        balance_max=balance_max,
        created_from=created_from,
        created_to=created_to,
        referral_user_id=referral_user_id,
        has_referrer=has_referrer,
        with_accounts=True,
    )

    if with_stats:
        service.attach_user_stats(db, users)

    return {"users": users, "total": count}

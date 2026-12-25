from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel
from sqlalchemy.orm import Session

from src.admins.models import AdminAccount, AdminRole
from src.database import get_db
from src.utils.jwt import get_admin_payload

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/admin/token")  # Admin view url


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class Admin(BaseModel):
    """The signed-in admin, read from the database on every request."""

    id: int = 0
    username: str
    role: AdminRole = AdminRole.admin
    telegram_id: Optional[int] = None
    must_change_password: bool = False

    class Config:
        orm_mode = True

    @classmethod
    def get_signed_in(
        cls, db: Session = Depends(get_db), token: str = Depends(oauth2_scheme)
    ) -> "Admin":
        """Also lets someone with a temporary password in: only for reading one's
        own profile and changing one's own password."""
        payload = get_admin_payload(token)
        row = payload and db.get(AdminAccount, payload["id"], populate_existing=True)
        if not row or not row.enable or row.session_version != payload["version"]:
            # Returning None here would let the request through the dependency.
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Could not validate credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return cls.from_orm(row)

    @classmethod
    def get_current(
        cls, db: Session = Depends(get_db), token: str = Depends(oauth2_scheme)
    ) -> "Admin":
        admin = cls.get_signed_in(db=db, token=token)
        if admin.must_change_password:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="password_change_required",
            )
        return admin

    @classmethod
    def get_owner(
        cls, db: Session = Depends(get_db), token: str = Depends(oauth2_scheme)
    ) -> "Admin":
        admin = cls.get_current(db=db, token=token)
        if admin.role != AdminRole.owner:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only owners can do this",
            )
        return admin

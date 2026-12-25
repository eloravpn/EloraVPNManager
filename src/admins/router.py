import hmac

from fastapi import APIRouter, Depends, HTTPException
from fastapi import status
from fastapi.security import OAuth2PasswordRequestForm

from src.activity.actor import Actor
from src.activity.service import record_now
from src.admins.schemas import Token
from src.config import SUDOERS
from src.utils.jwt import create_admin_token

router = APIRouter()


def authenticate_sudo(username: str, password: str):
    expected = SUDOERS.get(username)
    return expected is not None and hmac.compare_digest(
        password.encode(), expected.encode()
    )


@router.post("/admin/token", tags=["Admin"], response_model=Token)
def login_for_access_token(form_data: OAuth2PasswordRequestForm = Depends()):
    if authenticate_sudo(form_data.username, form_data.password):
        record_now(
            "admin.signed_in",
            actor=Actor("admin", form_data.username),
            summary="Admin signed in",
        )
        return Token(access_token=create_admin_token(form_data.username, is_sudo=True))

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Incorrect username or password",
        headers={"WWW-Authenticate": "Bearer"},
    )

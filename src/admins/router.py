from fastapi import APIRouter, Depends, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from src.admins import service
from src.admins.schemas import Token
from src.database import get_db

router = APIRouter()


def client_address(request: Request) -> str:
    return request.client.host[:64] if request.client else "unknown"


@router.post("/admin/token", tags=["Admin"], response_model=Token)
def login_for_access_token(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    token = service.sign_in(
        db, form_data.username, form_data.password, client_address(request)
    )
    return Token(access_token=token)

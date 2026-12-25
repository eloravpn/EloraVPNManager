from datetime import datetime, timedelta
from typing import Union

import sqlalchemy

# from src import app
# from src import app
from src.config import JWT_ACCESS_TOKEN_EXPIRE_MINUTES, JWT_SECRET_KEY
from jose import JWTError, jwt

# @app.on_event("startup")


def create_admin_token(admin_id: int, session_version: int) -> str:
    # no role: it is read from the database on every request
    data = {"sub": str(admin_id), "ver": session_version, "access": "panel"}
    if JWT_ACCESS_TOKEN_EXPIRE_MINUTES > 0:
        expire = datetime.utcnow() + timedelta(minutes=JWT_ACCESS_TOKEN_EXPIRE_MINUTES)
        data["exp"] = expire
    encoded_jwt = jwt.encode(data, JWT_SECRET_KEY, algorithm="HS256")
    return encoded_jwt


def get_admin_payload(token: str) -> Union[dict, None]:
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=["HS256"])
        version = payload.get("ver")
        # subscription links are signed with the same key
        if payload.get("access") != "panel" or type(version) is not int:
            return

        return {"id": int(payload["sub"]), "version": version}
    except (JWTError, KeyError, ValueError):
        return


def create_subscription_token(username: str) -> str:
    data = {
        "sub": username,
        "access": "subscription",
        "iat": datetime.utcnow() + timedelta(seconds=1),
    }
    encoded_jwt = jwt.encode(data, JWT_SECRET_KEY, algorithm="HS256")
    return encoded_jwt


def get_subscription_payload(token: str) -> Union[dict, None]:
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=["HS256"])
        if payload.get("access") != "subscription":
            return

        return {
            "username": payload["sub"],
            "created_at": datetime.utcfromtimestamp(payload["iat"]),
        }
    except JWTError:
        return

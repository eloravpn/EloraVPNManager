"""Shared database, admins and HTTP calls for the admin tests."""

import asyncio
import json as json_module
from typing import Any, NamedTuple, Optional
from urllib.parse import urlencode

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from src.activity.models import ActivityLog
from src.admins.models import AdminAccount, AdminAuditLog, AdminLinkCode
from src.admins.passwords import hash_password, pwd_context
from src.database import SESSION_OPTIONS, Base

PASSWORD = "correct horse 1"
ADMIN_TABLES = [
    AdminAccount.__table__,
    AdminLinkCode.__table__,
    AdminAuditLog.__table__,
]

_hashes = {}
pwd_context.update(bcrypt__default_rounds=4)  # slow on purpose, but not in tests


def make_session(*extra_tables) -> Session:
    # sync routes run in other threads, and all must see the one in-memory database
    engine = create_engine(
        "sqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    tables = list({*ADMIN_TABLES, ActivityLog.__table__, *extra_tables})
    Base.metadata.create_all(engine, tables=tables)
    return sessionmaker(bind=engine, **SESSION_OPTIONS)()


def make_admin(
    db: Session, username="boss", role="owner", password=PASSWORD, **columns
) -> AdminAccount:
    if password not in _hashes:  # bcrypt is slow on purpose
        _hashes[password] = hash_password(password)
    row = AdminAccount(
        username=username, role=role, hashed_password=_hashes[password], **columns
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


class Answer(NamedTuple):
    status: int
    headers: dict
    text: str

    def json(self) -> Any:
        return json_module.loads(self.text)


def call(
    method: str,
    path: str,
    *,
    token: Optional[str] = None,
    body: Any = None,
    form: Optional[dict] = None,
    address: str = "1.1.1.1",
) -> Answer:
    """One request to the real app. No lifespan, so no job and no bot starts.

    TestClient needs httpx, which the project does not install.
    """
    from src import app

    if body is not None:
        content_type, data = "application/json", json_module.dumps(body).encode()
    else:
        content_type = "application/x-www-form-urlencoded"
        data = urlencode(form or {}).encode()
    headers = [
        (b"content-type", content_type.encode()),
        (b"content-length", str(len(data)).encode()),
    ]
    if token:
        headers.append((b"authorization", f"Bearer {token}".encode()))
    path, _, query = path.partition("?")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "path": path,
        "raw_path": path.encode(),
        "query_string": query.encode(),
        "root_path": "",
        "scheme": "http",
        "headers": headers,
        "client": (address, 1),
        "server": ("testserver", 80),
    }
    sent = []

    async def receive():
        return {"type": "http.request", "body": data, "more_body": False}

    async def send(message):
        sent.append(message)

    asyncio.run(app(scope, receive, send))
    return Answer(
        status=sent[0]["status"],
        headers={k.decode().lower(): v.decode() for k, v in sent[0]["headers"]},
        text=b"".join(m.get("body", b"") for m in sent[1:]).decode(),
    )


def fixed_access(admins, owners=None, names=None):
    """Who is an admin in the bot, without a database. Owners default to the admins.

    The lists are read on every call, so a test can change them in between.
    recorded holds (telegram_id, action, details).
    """
    from src.topup.access import AdminAccess

    owners = admins if owners is None else owners
    recorded = []

    def record(db, telegram_id, action, details):
        recorded.append((telegram_id, action, details))

    record.recorded = recorded
    return AdminAccess(
        is_admin=lambda telegram_id: telegram_id in admins,
        is_owner=lambda telegram_id: telegram_id in owners,
        username_of=lambda telegram_id: (names or {}).get(telegram_id),
        receipt_recipients=lambda: list(admins),
        record=record,
    )

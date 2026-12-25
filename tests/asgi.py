"""Call a router over HTTP in tests: TestClient needs httpx, which is not installed."""

import asyncio
import json
from urllib.parse import urlencode

from fastapi import FastAPI

from src.admins.schemas import Admin
from src.database import get_db


def make_app(router, db, signed_in=True):
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db
    if signed_in:
        boss = Admin(username="boss", role="owner")
        app.dependency_overrides[Admin.get_current] = lambda: boss
        app.dependency_overrides[Admin.get_owner] = lambda: boss
    return app


def request(app, method, path, params=None, body=None):
    """(status code, parsed JSON)"""
    sent = []

    async def receive():
        data = b"" if body is None else json.dumps(body).encode()
        return {"type": "http.request", "body": data, "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": urlencode(params or {}).encode(),
        "headers": [(b"content-type", b"application/json")],
        "client": ("test", 1),
        "server": ("test", 80),
    }
    asyncio.run(app(scope, receive, send))
    data = b"".join(m.get("body", b"") for m in sent[1:])
    return sent[0]["status"], json.loads(data)

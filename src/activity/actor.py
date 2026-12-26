"""Who is acting: the panel sets it on its database session, bots and jobs around their work."""

from contextlib import contextmanager
from contextvars import ContextVar, Token
from functools import wraps
from typing import NamedTuple, Optional

from sqlalchemy.orm import Session


class Actor(NamedTuple):
    type: str  # customer, admin or system
    name: Optional[str]


SYSTEM = Actor("system", None)
_actor: ContextVar[Optional[Actor]] = ContextVar("activity_actor", default=None)


def current(db: Optional[Session] = None) -> Actor:
    on_session = db.info.get("actor") if db is not None else None
    return on_session or _actor.get() or SYSTEM


def set_actor(actor: Optional[Actor]) -> Token:
    return _actor.set(actor)


def reset_actor(token: Token) -> None:
    _actor.reset(token)


@contextmanager
def acting(type_: str, name: Optional[str]):
    token = set_actor(Actor(type_, name))
    try:
        yield
    finally:
        reset_actor(token)


def as_job(name: str):
    """Run a scheduled job under its own name."""

    def decorate(func):
        @wraps(func)
        def run(*args, **kwargs):
            with acting("system", name):
                return func(*args, **kwargs)

        return run

    return decorate

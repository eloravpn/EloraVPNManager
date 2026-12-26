from __future__ import annotations

from typing import Callable, List, NamedTuple, Optional

from sqlalchemy.orm import Session


class AdminAccess(NamedTuple):
    """Who may do what in the payment bot. Asked every time, never remembered."""

    is_admin: Callable[[int], bool]
    is_owner: Callable[[int], bool]
    username_of: Callable[[int], Optional[str]]
    receipt_recipients: Callable[[], List[int]]
    # (session, telegram_id, action, details): adds an activity row, without commit
    record: Callable[[Session, int, str, dict], None]

from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel


class ActivityResponse(BaseModel):
    id: int
    created_at: datetime
    kind: str
    action: str
    actor_type: str
    actor_name: Optional[str]
    user_id: Optional[int]
    user_name: Optional[str]
    telegram_id: Optional[int]
    order_id: Optional[int]
    payment_id: Optional[int]
    account_id: Optional[int]
    amount: Optional[int]
    result: str
    summary: str
    details: Optional[Any]

    class Config:
        orm_mode = True


class ActivityPage(BaseModel):
    items: List[ActivityResponse]
    next: Optional[str]


class ActivityAction(BaseModel):
    action: str
    label: str
    kind: str

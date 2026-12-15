from types import SimpleNamespace
from typing import Optional

from src.discount.models import DiscountOffer
from src.discount.schemas import DiscountReason
from src.exc import EloraApplicationError


class DiscountRefused(EloraApplicationError):
    def __init__(self, reason: DiscountReason, offer: Optional[DiscountOffer] = None):
        super().__init__(reason.value)
        self.reason = reason
        # plain copy of the columns: the ORM object is expired by the rollback
        # that follows a refused payment and detached once the session closes
        self.offer = (
            None
            if offer is None
            else SimpleNamespace(
                **{
                    c.key: getattr(offer, c.key)
                    for c in DiscountOffer.__table__.columns
                }
            )
        )


class DiscountCodeTaken(EloraApplicationError):
    """The code text already belongs to another offer (router answers 409)."""

    _message = "This code is already used by another offer."


class DiscountChangeNotAllowed(EloraApplicationError):
    """Router answers 400; the message says why."""

    def __init__(self, message: str):
        super().__init__(message)
        self._message = message

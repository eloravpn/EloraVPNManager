from typing import Optional

from src.discount.models import DiscountOffer
from src.discount.schemas import DiscountReason
from src.exc import EloraApplicationError


class DiscountRefused(EloraApplicationError):
    def __init__(self, reason: DiscountReason, offer: Optional[DiscountOffer] = None):
        super().__init__(reason.value)
        self.reason = reason
        self.offer = offer


class DiscountCodeTaken(EloraApplicationError):
    """The code text already belongs to another offer (router answers 409)."""

    _message = "This code is already used by another offer."


class DiscountChangeNotAllowed(EloraApplicationError):
    """Router answers 400; the message says why."""

    def __init__(self, message: str):
        super().__init__(message)
        self._message = message

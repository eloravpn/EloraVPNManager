from enum import Enum


class OfferKind(str, Enum):
    shared = "shared"
    personal = "personal"


class DiscountType(str, Enum):
    percent = "percent"
    fixed = "fixed"

from enum import Enum


class ReferralStatus(str, Enum):
    pending = "pending"
    rewarded = "rewarded"
    legacy = "legacy"

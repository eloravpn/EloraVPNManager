from enum import Enum


class CampaignSegment(str, Enum):
    all = "all"
    active = "active"
    has_balance = "has_balance"
    expired_recently = "expired_recently"
    expiring_soon = "expiring_soon"
    never_bought = "never_bought"
    lapsed_buyers = "lapsed_buyers"


SEGMENTS_WITH_DAYS = {
    CampaignSegment.expired_recently,
    CampaignSegment.expiring_soon,
    CampaignSegment.lapsed_buyers,
}


class CampaignStatus(str, Enum):
    sending = "sending"
    completed = "completed"
    canceled = "canceled"

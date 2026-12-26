from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from src.admins.schemas import Admin
from src.campaign.models import Campaign
from src.campaign.schemas import (
    CampaignContent,
    CampaignCreate,
    CampaignResponse,
    CampaignsResponse,
    SegmentCountRequest,
)
from src.campaign.invite import (
    InviteNotConfiguredError,
    bot_user_name,
    create_invite_campaign,
)
from src.campaign.segments import count_recipients
from src.campaign.service import (
    DiscountOfferUnusable,
    DuplicateCampaignError,
    EmptySegmentError,
    campaign_counts,
    cancel_campaign,
    create_campaign,
    list_campaigns,
    send_test,
    to_response,
)
from src.database import get_db
from src.referral.settings import load_settings

campaign_router = APIRouter()

MAX_PAGE_SIZE = 100


@campaign_router.post(
    "/campaigns/preview_count", tags=["Campaign"], response_model=dict
)
def preview_count(
    data: SegmentCountRequest,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    return {"count": count_recipients(db, data.segment, data.segment_days)}


@campaign_router.post("/campaigns/test_send", tags=["Campaign"])
def test_send(
    data: CampaignContent,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    error: Optional[str] = send_test(data, db, chat_id=admin.telegram_id)
    return {"ok": error is None, "error": error}


@campaign_router.post("/campaigns/", tags=["Campaign"], response_model=CampaignResponse)
def create(
    data: CampaignCreate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    try:
        campaign = create_campaign(db, data, admin_username=admin.username)
    except (EmptySegmentError, DiscountOfferUnusable) as error:
        raise HTTPException(status_code=400, detail=error.message())
    except DuplicateCampaignError as error:
        raise HTTPException(status_code=409, detail=error.message())
    return _fresh_response(campaign)


@campaign_router.get("/campaigns/invite/bot", tags=["Campaign"], response_model=dict)
def invite_bot(
    db: Session = Depends(get_db), admin: Admin = Depends(Admin.get_current)
):
    return {"bot_user_name": bot_user_name(db)}


@campaign_router.get("/campaigns/invite/text", tags=["Campaign"], response_model=dict)
def invite_text(
    db: Session = Depends(get_db), admin: Admin = Depends(Admin.get_current)
):
    """The part of the invite settings that this page shows to every admin."""
    return load_settings(db).dict(
        include={"invite_message", "button_label", "share_text"}
    )


@campaign_router.post(
    "/campaigns/invite", tags=["Campaign"], response_model=CampaignResponse
)
def create_invite(
    data: SegmentCountRequest,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    try:
        campaign = create_invite_campaign(
            db, data.segment, data.segment_days, admin_username=admin.username
        )
    except (EmptySegmentError, InviteNotConfiguredError) as error:
        raise HTTPException(status_code=400, detail=error.message())
    except DuplicateCampaignError as error:
        raise HTTPException(status_code=409, detail=error.message())
    return _fresh_response(campaign)


def _fresh_response(campaign: Campaign) -> CampaignResponse:
    counts = {
        "sent": 0,
        "pending": campaign.total_recipients,
        "failed": 0,
        "canceled": 0,
    }
    return to_response(campaign, counts)


@campaign_router.get("/campaigns/", tags=["Campaign"], response_model=CampaignsResponse)
def list_all(
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    limit = min(max(limit, 1), MAX_PAGE_SIZE)
    campaigns, total = list_campaigns(db, offset, limit)
    counts = campaign_counts(db, [c.id for c in campaigns])
    return {
        "campaigns": [to_response(c, counts[c.id]) for c in campaigns],
        "total": total,
    }


def _get_or_404(db: Session, campaign_id: int) -> Campaign:
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


@campaign_router.get(
    "/campaigns/{campaign_id}", tags=["Campaign"], response_model=CampaignResponse
)
def get_campaign(
    campaign_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    campaign = _get_or_404(db, campaign_id)
    counts = campaign_counts(db, [campaign.id])[campaign.id]
    return to_response(campaign, counts)


@campaign_router.post("/campaigns/{campaign_id}/cancel", tags=["Campaign"])
def cancel(
    campaign_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    campaign = _get_or_404(db, campaign_id)
    return {"canceled": cancel_campaign(db, campaign)}

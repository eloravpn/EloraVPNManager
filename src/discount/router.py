from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from telebot.apihelper import ApiTelegramException

from src.admins.schemas import Admin
from src.database import get_db
from src.discount import service
from src.discount.exc import DiscountChangeNotAllowed, DiscountCodeTaken
from src.discount.models import DiscountOffer
from src.discount.schemas import OfferCreate, OfferUpdate

discount_router = APIRouter()


def _get_offer(db: Session, offer_id: int) -> DiscountOffer:
    offer = db.get(DiscountOffer, offer_id)
    if offer is None:
        raise HTTPException(status_code=404, detail="Discount offer not found")
    return offer


def verify_channel(channel: str) -> None:
    """The bot must be an admin of the channel, or it cannot check membership."""
    from src.telegram import bot  # not at import: src.telegram imports the app

    try:
        me = bot.get_me()
        member = bot.get_chat_member(f"@{channel}", me.id)
    except ApiTelegramException:
        member = None  # unknown channel, or the bot is not in it
    except Exception:
        raise HTTPException(
            status_code=400, detail="Could not reach Telegram, try again"
        )
    if member is None or member.status not in ("administrator", "creator"):
        raise HTTPException(
            status_code=400,
            detail=f"Add the bot as an admin of @{channel} first",
        )


def _one(db: Session, offer: DiscountOffer) -> dict:
    return service.offer_rows(db, [offer], datetime.utcnow())[0]


@discount_router.get("/discounts/", tags=["Discount"])
def list_all(
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    q: Optional[str] = Query(None, max_length=64),
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    rows, total = service.list_offers(db, offset, limit, datetime.utcnow(), q)
    return {"discounts": rows, "total": total}


# before /{offer_id}, or "usable" would be read as an id
@discount_router.get("/discounts/usable", tags=["Discount"])
def usable(db: Session = Depends(get_db), admin: Admin = Depends(Admin.get_current)):
    return {"discounts": service.usable_offers(db, datetime.utcnow())}


@discount_router.post("/discounts/", tags=["Discount"])
def create(
    data: OfferCreate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    if data.channel:
        verify_channel(data.channel)
    try:
        offer = service.create_offer(db, data, admin_username=admin.username)
    except DiscountCodeTaken as error:
        raise HTTPException(status_code=409, detail=error.message())
    except DiscountChangeNotAllowed as error:
        raise HTTPException(status_code=400, detail=error.message())
    return _one(db, offer)


@discount_router.get("/discounts/{offer_id}", tags=["Discount"])
def get_offer(
    offer_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    return _one(db, _get_offer(db, offer_id))


@discount_router.put("/discounts/{offer_id}", tags=["Discount"])
def update(
    offer_id: int,
    data: OfferUpdate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    offer = _get_offer(db, offer_id)
    if data.channel and data.channel != offer.channel:
        verify_channel(data.channel)  # only a new or changed channel
    try:
        offer = service.update_offer(db, offer, data)
    except DiscountChangeNotAllowed as error:
        raise HTTPException(status_code=400, detail=error.message())
    return _one(db, offer)


@discount_router.delete("/discounts/{offer_id}", tags=["Discount"])
def delete(
    offer_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    offer = _get_offer(db, offer_id)
    try:
        service.delete_offer(db, offer)
    except DiscountChangeNotAllowed as error:
        raise HTTPException(status_code=400, detail=error.message())
    return {}


@discount_router.post("/discounts/{offer_id}/pause", tags=["Discount"])
def pause(
    offer_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    return _one(db, service.set_active(db, _get_offer(db, offer_id), False))


@discount_router.post("/discounts/{offer_id}/resume", tags=["Discount"])
def resume(
    offer_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    return _one(db, service.set_active(db, _get_offer(db, offer_id), True))


@discount_router.get("/discounts/{offer_id}/results", tags=["Discount"])
def results(
    offer_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    return service.offer_results(db, _get_offer(db, offer_id))


@discount_router.get("/discounts/{offer_id}/uses", tags=["Discount"])
def uses(
    offer_id: int,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    _get_offer(db, offer_id)
    rows, total = service.offer_uses(db, offer_id, offset, limit)
    return {"uses": rows, "total": total}

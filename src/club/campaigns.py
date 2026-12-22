import html
import math
from typing import Dict, List

from sqlalchemy.orm import Session

from src import config, logger, messages
from src.club import service as club_service
from src.club.schemas import ClubScoreCreate
from src.commerce.schemas import OrderStatus
from src.commerce.service import OrderSortingOptions
from src.users import service as user_service
from src.commerce import service as commerce_service
from src.referral.service import pay_pending_referrals
from src.referral.settings import load_settings
from src.telegram import bot
from src.users.models import User


def is_channel_member(db_user: User) -> bool:
    result = bot.get_chat_member(
        chat_id=f"@{config.TELEGRAM_CHANNEL}", user_id=db_user.telegram_chat_id
    )
    return result.status in ["administrator", "creator", "member"]


def _has_joined(friend: User) -> bool:
    """With no channel configured, opening the bot through the link is joining."""
    if not config.TELEGRAM_CHANNEL:
        return True
    try:
        return is_channel_member(friend)
    except Exception as error:
        # unknown means not yet: the next run asks again, and purchases still pay
        logger.error(error)
        return False


class CampaignRegistryBase(type):
    CAMPAIGN_REGISTRY: Dict[str, "CampaignRegistryBase"] = {}

    def __new__(cls, name, bases, attrs):
        new_cls = type.__new__(cls, name, bases, attrs)
        """
            Here the name of the class is used as key but it could be any class
            parameter.
        """
        cls.CAMPAIGN_REGISTRY[new_cls.__name__] = new_cls
        return new_cls

    @classmethod
    def get_registry(cls):
        return dict(cls.CAMPAIGN_REGISTRY)


class CampaignRegistryBaseClass(metaclass=CampaignRegistryBase):
    """
    Any class that will inherits from CampaignRegistryBaseClass will be included
    inside the dict CampaignRegistryBase.REGISTRY, the key being the name of the
    class and the associated value, the class itself.
    """

    def run_campaign(self, db: Session):
        pass


class OrderCampaign(CampaignRegistryBaseClass):

    def run_campaign(self, db: Session, total=None):
        logger.info(f"Run {self.__class__.__name__}")
        percent = load_settings(db).order_percent

        db_orders = commerce_service.get_orders(
            db=db,
            sort=[OrderSortingOptions["-created"]],
            status=OrderStatus.completed,
            return_with_count=False,
        )

        for db_order in db_orders:
            try:

                total = (
                    db_order.total
                    - db_order.total_discount_amount
                    - db_order.refunded_amount
                )

                if total > 0:
                    club_score = club_service.get_club_score_by_unique_id(
                        db=db,
                        unique_id=str(db_order.id),
                        campaign_key=self.__class__.__name__,
                    )

                    if (
                        club_score is None
                        and db_order.user.referral_user_id is not None
                        and db_order.user.referral_user_id > 0
                    ):

                        score = math.ceil(
                            (total * (percent / 100)) / config.CLUB_SCORE_PRICE
                        )

                        referral_user = user_service.get_user(
                            db=db, user_id=db_order.user.referral_user_id
                        )

                        # a 0 score is still recorded: it marks the order as handled
                        if referral_user is not None:
                            logger.info(
                                f"User {referral_user.full_name} "
                                f"winn {score} score "
                                f"form order {db_order.id} by {db_order.user.full_name} "
                            )

                            club_score = ClubScoreCreate(
                                unique_id=str(db_order.id),
                                score=score,
                                campaign_key=self.__class__.__name__,
                                description=messages.REFERRAL_ORDER_BONUS_DESCRIPTION.format(
                                    full_name=html.escape(db_order.user.plain_name),
                                    percent=percent,
                                ),
                            )

                            club_service.create_score(
                                db=db, db_user=referral_user, club_score=club_score
                            )

            except Exception as error:
                # the session is shared with the other campaigns
                db.rollback()
                logger.error(error)


class ReferralCampaign(CampaignRegistryBaseClass):

    def run_campaign(self, db: Session):
        logger.info(f"Run {self.__class__.__name__}")
        count = pay_pending_referrals(db, is_joined=_has_joined)
        logger.info(f"{self.__class__.__name__} paid {count} referral(s)")

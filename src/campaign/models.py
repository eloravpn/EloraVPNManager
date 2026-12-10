from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, Enum, Integer, String

from src.campaign.schemas import CampaignSegment, CampaignStatus
from src.database import Base


class Campaign(Base):
    __tablename__ = "campaign"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(128), nullable=False)
    segment = Column(Enum(CampaignSegment), nullable=False)
    segment_days = Column(Integer, nullable=True)
    message = Column(String(4096), nullable=False)
    keyboard = Column(JSON, nullable=True)
    photo_url = Column(String(400), nullable=True)
    status = Column(
        Enum(CampaignStatus),
        nullable=False,
        default=CampaignStatus.sending,
    )
    total_recipients = Column(Integer, nullable=False)
    created_by = Column(String(128), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    modified_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

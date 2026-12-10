import unittest
from sqlalchemy.orm import sessionmaker

from tests.campaign_db import make_engine
from src.campaign.models import Campaign
from src.campaign.schemas import CampaignSegment
from src.notification.models import Notification
from src.notification.schemas import NotificationType


class TestCampaignTables(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_notification_links_to_campaign(self):
        c = Campaign(
            name="x",
            segment=CampaignSegment.all,
            message="m",
            total_recipients=1,
            created_by="admin",
        )
        self.db.add(c)
        self.db.commit()
        n = Notification(
            user_id=1,
            campaign_id=c.id,
            type=NotificationType.general,
            level=0,
            keyboard=[[{"text": "a", "url": "https://a"}]],
        )
        self.db.add(n)
        self.db.commit()
        self.db.expire_all()
        n = self.db.query(Notification).one()
        self.assertEqual(n.campaign_id, c.id)
        self.assertEqual(n.keyboard, [[{"text": "a", "url": "https://a"}]])


if __name__ == "__main__":
    unittest.main()

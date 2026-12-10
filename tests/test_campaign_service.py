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


from pydantic import ValidationError  # noqa: E402

from src.campaign.schemas import (  # noqa: E402
    CampaignContent,
    CampaignCreate,
)
from src.campaign.service import render_message, visible_length  # noqa: E402


class TestRenderAndLength(unittest.TestCase):
    def test_render_escapes_and_truncates(self):
        import html

        self.assertEqual(
            render_message("Hi {first_name}!", "<Ali&Co>"), "Hi &lt;Ali&amp;Co&gt;!"
        )
        name = "x" * 200
        self.assertEqual(render_message("{first_name}", name), html.escape(name[:32]))
        self.assertEqual(render_message("{first_name} {first_name}", None), " ")
        self.assertEqual(render_message("a {b} {first_name}", "X"), "a {b} X")

    def test_visible_length_counts_utf16(self):
        self.assertEqual(visible_length("<b>سلام</b> 😀"), 7)
        self.assertEqual(visible_length("a &lt; b"), 5)
        # unescape must run after tag stripping: &lt;b&gt; is text, not a tag
        self.assertEqual(visible_length("&lt;b&gt;"), 3)


class TestCampaignContent(unittest.TestCase):
    def test_content_rejects_both_url_and_callback(self):
        with self.assertRaises(ValidationError):
            CampaignContent(
                message="m",
                keyboard=[
                    [{"text": "a", "url": "https://a", "callback_data": "main_menu:"}]
                ],
            )

    def test_content_rejects_nine_buttons_in_row(self):
        row = [{"text": "a", "callback_data": "main_menu:"}] * 9
        with self.assertRaises(ValidationError):
            CampaignContent(message="m", keyboard=[row])

    def test_content_rejects_javascript_url(self):
        with self.assertRaises(ValidationError):
            CampaignContent(
                message="m", keyboard=[[{"text": "a", "url": "javascript:alert(1)"}]]
            )

    def test_caption_limit_with_photo(self):
        photo = "https://x.test/p.jpg"
        with self.assertRaises(ValidationError):
            CampaignContent(message="a" * 1025, photo_url=photo)
        CampaignContent(message="a" * 1025)

    def test_headroom_when_placeholder(self):
        with self.assertRaises(ValidationError):
            CampaignContent(message="a" * 3900 + "{first_name}")
        CampaignContent(message="a" * 3900)


class TestCampaignCreateDays(unittest.TestCase):
    def test_create_requires_days_for_expired_recently(self):
        from src.campaign.schemas import CampaignSegment

        with self.assertRaises(ValidationError):
            CampaignCreate(
                name="n",
                segment=CampaignSegment.expired_recently,
                segment_days=None,
                message="m",
            )

    def test_days_dropped_for_all(self):
        from src.campaign.schemas import CampaignSegment

        data = CampaignCreate(
            name="n", segment=CampaignSegment.all, segment_days=5, message="m"
        )
        self.assertIsNone(data.segment_days)

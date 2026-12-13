import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, quote, urlparse

from sqlalchemy.orm import sessionmaker

from src import config
from src.campaign.invite import (
    InviteNotConfiguredError,
    create_invite_campaign,
    invite_link,
    render_invite,
    share_url,
)
from src.campaign.models import Campaign
from src.campaign.schemas import CampaignButton, CampaignCreate, CampaignSegment
from src.campaign.service import DuplicateCampaignError, create_campaign
from src.config_setting.models import ConfigSetting
from src.notification.models import Notification
from src.referral.settings import default_settings
from src.users.models import User
from tests.campaign_db import make_engine


class TestInviteHelpers(unittest.TestCase):
    def test_invite_link_strips_at_sign(self):
        self.assertEqual(invite_link("@elora_bot", 7), "https://t.me/elora_bot?start=7")

    def test_share_url_encodes_persian_and_specials(self):
        link = "https://t.me/elora_bot?start=7"
        text = "سلام & #vpn"
        url = share_url(link, text)
        text_part = url.split("&text=", 1)[1]
        self.assertIn("text=" + quote(text, safe=""), url)
        self.assertNotIn("&", text_part)
        self.assertNotIn("#", text_part)
        self.assertEqual(parse_qs(urlparse(url).query)["url"], [link])
        self.assertEqual(parse_qs(urlparse(url).query)["text"], [text])

    def test_render_invite_personalizes(self):
        settings = default_settings()
        link = invite_link("elora_bot", 7)
        message, keyboard = render_invite(settings, "elora_bot", 7, "<b>Ali")
        self.assertIn("&lt;b&gt;Ali", message)
        self.assertNotIn("<b>", message)
        self.assertIn(link, message)
        self.assertNotIn("{invite_link}", message)
        self.assertEqual(len(keyboard), 1)
        self.assertEqual(len(keyboard[0]), 1)
        button = keyboard[0][0]
        self.assertEqual(button["url"], share_url(link, settings.share_text))
        self.assertEqual(button["text"], settings.button_label)
        # the share button must pass the same validation as campaign buttons
        CampaignButton(**button)

    def test_share_url_places_link_at_macro(self):
        link = "https://t.me/elora_bot?start=7"
        url = share_url(link, "قبل {invite_link}\n& {invite_link} بعد")
        query = parse_qs(urlparse(url).query)
        self.assertEqual(query, {"url": [f"قبل {link}\n& {link} بعد"]})

    def test_render_invite_uses_macro_in_share_button(self):
        settings = default_settings().copy(update={"share_text": "a {invite_link} b"})
        _, keyboard = render_invite(settings, "elora_bot", 7, "Ali")
        button = keyboard[0][0]
        link = invite_link("elora_bot", 7)
        self.assertEqual(
            parse_qs(urlparse(button["url"]).query), {"url": [f"a {link} b"]}
        )
        CampaignButton(**button)


class TestCreateInviteCampaign(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine(extra_tables=[ConfigSetting.__table__])
        self.db = sessionmaker(bind=self.engine, expire_on_commit=False)()
        for n in (1, 2):
            self.db.add(
                User(
                    username=f"user{n}",
                    first_name=f"Name{n}",
                    telegram_chat_id=900 + n,
                    enable=True,
                    banned=False,
                )
            )
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_create_invite_campaign_each_user_gets_own_link(self):
        with patch.object(config, "BOT_USER_NAME", "@elora_bot"):
            campaign = create_invite_campaign(
                self.db, CampaignSegment.all, None, admin_username="admin"
            )
        settings = default_settings()
        self.assertEqual(campaign.total_recipients, 2)
        self.assertIn("{invite_link}", campaign.message)
        self.assertIsNone(campaign.keyboard)

        notifications = self.db.query(Notification).all()
        self.assertEqual(len(notifications), 2)
        messages = {n.message for n in notifications}
        self.assertEqual(len(messages), 2)
        for n in notifications:
            link = invite_link("elora_bot", n.user_id)
            self.assertIn(link, n.message)
            self.assertEqual(
                n.keyboard,
                [
                    [
                        {
                            "text": settings.button_label,
                            "url": share_url(link, settings.share_text),
                        }
                    ]
                ],
            )

    def test_missing_bot_username_refused(self):
        with patch.object(config, "BOT_USER_NAME", ""):
            with self.assertRaises(InviteNotConfiguredError):
                create_invite_campaign(
                    self.db, CampaignSegment.all, None, admin_username="admin"
                )
        self.assertEqual(self.db.query(Campaign).count(), 0)
        self.assertEqual(self.db.query(Notification).count(), 0)

    def test_bot_name_saved_in_settings_applies_without_restart(self):
        self.db.add(
            ConfigSetting(key="BOT_USER_NAME", value="@real_bot", value_type="str")
        )
        self.db.commit()
        with patch.object(config, "BOT_USER_NAME", "old_bot"):
            create_invite_campaign(
                self.db, CampaignSegment.all, None, admin_username="admin"
            )
        for n in self.db.query(Notification).all():
            self.assertIn(invite_link("real_bot", n.user_id), n.message)

    def test_bot_name_that_is_not_a_username_is_refused(self):
        for bad in ("https://t.me/elora_bot", "elora bot", "<b>elora_bot"):
            with patch.object(config, "BOT_USER_NAME", bad):
                with self.assertRaises(InviteNotConfiguredError):
                    create_invite_campaign(
                        self.db, CampaignSegment.all, None, admin_username="admin"
                    )
        self.assertEqual(self.db.query(Notification).count(), 0)

    def test_invite_twice_within_window_is_duplicate(self):
        with patch.object(config, "BOT_USER_NAME", "elora_bot"):
            create_invite_campaign(
                self.db, CampaignSegment.all, None, admin_username="admin"
            )
            with self.assertRaises(DuplicateCampaignError):
                create_invite_campaign(
                    self.db, CampaignSegment.all, None, admin_username="admin"
                )

    def test_create_campaign_without_personalize_unchanged(self):
        data = CampaignCreate(
            name="n",
            segment=CampaignSegment.all,
            message="Hi {first_name}",
            keyboard=[[{"text": "a", "url": "https://a.test"}]],
        )
        campaign = create_campaign(self.db, data, admin_username="admin")
        self.assertEqual(campaign.keyboard, [[{"text": "a", "url": "https://a.test"}]])
        notifications = self.db.query(Notification).order_by(Notification.user_id).all()
        self.assertEqual([n.message for n in notifications], ["Hi Name1", "Hi Name2"])
        for n in notifications:
            self.assertEqual(n.keyboard, campaign.keyboard)


if __name__ == "__main__":
    unittest.main()

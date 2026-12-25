import unittest
from datetime import datetime
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import sessionmaker
from telebot.apihelper import ApiTelegramException

import src.campaign.router as router
from src import app
from src.admins.schemas import Admin
from src.campaign.models import Campaign
from src.campaign.schemas import (
    CampaignCreate,
    CampaignSegment,
    CampaignStatus,
    SegmentCountRequest,
)
from src.config_setting.models import ConfigSetting
from src.users.models import User
from tests.campaign_db import make_engine


class TestCampaignRouter(unittest.TestCase):
    """Calls the endpoint functions directly: TestClient needs httpx, which the
    project does not install."""

    def setUp(self):
        self.engine = make_engine(extra_tables=[ConfigSetting.__table__])
        self.db = sessionmaker(bind=self.engine, expire_on_commit=False)()
        self.db.add(
            User(
                username="user0",
                first_name="Ali",
                telegram_chat_id=900,
                enable=True,
                banned=False,
            )
        )
        self.db.commit()
        self.admin = Admin(username="admin")

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_routes_are_registered(self):
        paths = app.openapi()["paths"]
        for path in [
            "/api/campaigns/preview_count",
            "/api/campaigns/test_send",
            "/api/campaigns/",
            "/api/campaigns/{campaign_id}",
            "/api/campaigns/{campaign_id}/cancel",
        ]:
            self.assertIn(path, paths)

    def test_unknown_campaign_is_404(self):
        with self.assertRaises(HTTPException) as get_ctx:
            router.get_campaign(999, db=self.db, admin=self.admin)
        self.assertEqual(get_ctx.exception.status_code, 404)

        with self.assertRaises(HTTPException) as cancel_ctx:
            router.cancel(999, db=self.db, admin=self.admin)
        self.assertEqual(cancel_ctx.exception.status_code, 404)

    def test_empty_segment_is_400(self):
        data = CampaignCreate(
            name="n", segment=CampaignSegment.has_balance, message="m"
        )
        with self.assertRaises(HTTPException) as ctx:
            router.create(data, db=self.db, admin=self.admin)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertTrue(ctx.exception.detail)

    def test_bad_body_is_422(self):
        # FastAPI turns this into 422; the request model rejects it first
        with self.assertRaises(ValidationError):
            SegmentCountRequest(segment="nope")

    def test_test_send_returns_error_text(self):
        error = ApiTelegramException(
            "sendMessage",
            None,
            {"error_code": 400, "description": "Bad Request: can't parse entities"},
        )
        data = CampaignCreate(name="n", segment=CampaignSegment.all, message="<b>x")
        with (
            patch("src.campaign.service.utils.bot") as bot,
            patch("src.campaign.service.TELEGRAM_ADMIN_ID", 1),
        ):
            bot.send_message.side_effect = error
            result = router.test_send(data, admin=self.admin)

        self.assertEqual(
            result,
            {"ok": False, "error": "Bad Request: can't parse entities"},
        )

    def test_list_offset_and_limit_are_validated(self):
        params = {
            p["name"]: p["schema"]
            for p in app.openapi()["paths"]["/api/campaigns/"]["get"]["parameters"]
        }
        self.assertEqual(params["offset"].get("minimum"), 0)
        self.assertEqual(params["limit"].get("minimum"), 1)
        self.assertEqual(params["limit"].get("maximum"), 100)

    def test_duplicate_submit_is_409(self):
        from src.campaign.service import DuplicateCampaignError

        data = CampaignCreate(name="p", segment=CampaignSegment.all, message="hi")
        with patch(
            "src.campaign.router.create_campaign",
            side_effect=DuplicateCampaignError(
                "An identical campaign is already sending"
            ),
        ):
            with self.assertRaises(HTTPException) as ctx:
                router.create(data, db=self.db, admin=self.admin)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(
            ctx.exception.detail, "An identical campaign is already sending"
        )

    def test_list_caps_limit(self):
        with patch("src.campaign.router.list_campaigns", return_value=([], 0)) as lst:
            router.list_all(offset=0, limit=500, db=self.db, admin=self.admin)
        self.assertEqual(lst.call_args.args[2], 100)

    def test_invite_route_is_registered(self):
        self.assertIn("/api/campaigns/invite", app.openapi()["paths"])

    def test_invite_bot_returns_name_without_at_sign(self):
        self.assertIn("/api/campaigns/invite/bot", app.openapi()["paths"])
        with patch("src.config.BOT_USER_NAME", "@elora_bot"):
            response = router.invite_bot(db=self.db, admin=self.admin)
        self.assertEqual(response, {"bot_user_name": "elora_bot"})

    def test_invite_without_bot_name_is_400(self):
        body = SegmentCountRequest(segment=CampaignSegment.all)
        with patch("src.config.BOT_USER_NAME", ""):
            with self.assertRaises(HTTPException) as ctx:
                router.create_invite(body, db=self.db, admin=self.admin)
        self.assertEqual(ctx.exception.status_code, 400)

    def test_invite_duplicate_is_409(self):
        from src.campaign.service import DuplicateCampaignError

        body = SegmentCountRequest(segment=CampaignSegment.all)
        with patch(
            "src.campaign.router.create_invite_campaign",
            side_effect=DuplicateCampaignError("dup"),
        ):
            with self.assertRaises(HTTPException) as ctx:
                router.create_invite(body, db=self.db, admin=self.admin)
        self.assertEqual(ctx.exception.status_code, 409)

    def test_invite_returns_pending_counts(self):
        campaign = Campaign(
            id=1,
            name="Invite Friends",
            segment=CampaignSegment.all,
            message="{invite_link}",
            total_recipients=3,
            created_by="admin",
            status=CampaignStatus.sending,
        )
        body = SegmentCountRequest(segment=CampaignSegment.all)
        with patch("src.campaign.router.create_invite_campaign", return_value=campaign):
            response = router.create_invite(body, db=self.db, admin=self.admin)
        self.assertEqual(response.counts["pending"], 3)
        self.assertEqual(response.message, "{invite_link}")


if __name__ == "__main__":
    unittest.main()

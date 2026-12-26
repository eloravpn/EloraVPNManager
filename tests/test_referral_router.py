import asyncio
import unittest

from pydantic import ValidationError
from sqlalchemy.orm import sessionmaker

from src.admins.models import AdminAuditLog
from src.admins.schemas import Admin
from src.config_setting.models import ConfigSetting
from src.config_setting.router import list_configs
from src.config_setting.service import get_setting, set_setting
from src.referral.router import get_referral_settings, put_referral_settings
from src.referral.settings import ReferralLevel, ReferralSettings
from tests.referral_db import make_engine


def _body(**overrides):
    kwargs = dict(
        levels=[
            ReferralLevel(from_count=0, points=1),
            ReferralLevel(from_count=10, points=2),
        ],
        friend_bonus=7,
        order_percent=9,
        monthly_cap=0,
        invite_message="سلام {first_name} {invite_link}",
        share_text="بیا با هم",
        button_label="اشتراک",
    )
    kwargs.update(overrides)
    return ReferralSettings(**kwargs)


class TestReferralRouter(unittest.TestCase):
    """Calls the endpoint functions directly: TestClient needs httpx, which the
    project does not install."""

    def setUp(self):
        self.engine = make_engine(extra_tables=[AdminAuditLog.__table__])
        self.db = sessionmaker(bind=self.engine, expire_on_commit=False)()
        self.admin = Admin(username="admin")

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_get_returns_defaults(self):
        settings = get_referral_settings(db=self.db, admin=self.admin)
        self.assertEqual(settings.friend_bonus, 5)
        self.assertEqual(settings.monthly_cap, 50)
        self.assertEqual(len(settings.levels), 3)

    def test_general_settings_list_omits_referral_keys(self):
        # the other settings tabs post back everything this list returns, as strings
        put_referral_settings(data=_body(), db=self.db, admin=self.admin, ip="")
        set_setting(self.db, "TELEGRAM_CHANNEL", "elora")

        rows = asyncio.run(list_configs(db=self.db, admin=self.admin))

        self.assertEqual([row.key for row in rows], ["TELEGRAM_CHANNEL"])

    def test_put_then_get_roundtrip(self):
        body = _body()
        saved = put_referral_settings(data=body, db=self.db, admin=self.admin, ip="")
        self.assertEqual(saved, body)
        self.assertEqual(get_referral_settings(db=self.db, admin=self.admin), body)

    def test_put_invalid_levels_is_rejected(self):
        # Unsorted levels fail model validation before the handler runs.
        with self.assertRaises(ValidationError):
            _body(
                levels=[
                    ReferralLevel(from_count=0, points=1),
                    ReferralLevel(from_count=10, points=2),
                    ReferralLevel(from_count=5, points=3),
                ]
            )
        self.assertIsNone(get_setting(self.db, "REFERRAL_LEVELS"))


if __name__ == "__main__":
    unittest.main()

import unittest
from unittest.mock import patch

from pydantic import ValidationError
from sqlalchemy.orm import sessionmaker

from tests.campaign_db import make_engine
from src.campaign.schemas import TEXT_LIMIT
from src.config_setting.models import ConfigSetting
from src.config_setting.service import set_setting
from src.referral.settings import (
    ReferralLevel,
    ReferralSettings,
    default_settings,
    load_settings,
    save_settings,
)


def _valid_kwargs(**overrides):
    kwargs = dict(
        levels=[
            ReferralLevel(from_count=0, points=5),
            ReferralLevel(from_count=31, points=15),
        ],
        friend_bonus=5,
        order_percent=5,
        monthly_cap=50,
        invite_message="سلام {first_name} {invite_link}",
        share_text="بیا با هم",
        button_label="اشتراک",
    )
    kwargs.update(overrides)
    return kwargs


class TestReferralSettings(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine(extra_tables=[ConfigSetting.__table__])
        self.db = sessionmaker(bind=self.engine)()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_defaults_when_nothing_stored(self):
        settings = load_settings(self.db)
        self.assertEqual(
            settings.levels,
            [
                ReferralLevel(from_count=0, points=5),
                ReferralLevel(from_count=31, points=15),
                ReferralLevel(from_count=81, points=25),
            ],
        )
        self.assertEqual(settings.friend_bonus, 5)
        self.assertEqual(settings.monthly_cap, 50)

    def test_large_env_points_do_not_break_loading(self):
        # prod paid more than 10000 points from .env before the bound existed
        env = {"REFERRAL_SCORE_30_TO_80": 50000}
        with patch(
            "src.referral.settings.get_config",
            lambda key, default, cast: env.get(key, default),
        ):
            self.assertEqual(load_settings(self.db).levels[1].points, 50000)

    def test_share_text_must_fit_the_share_button(self):
        # 322 Persian letters are the most the 2048 character button link holds
        ReferralSettings(**_valid_kwargs(share_text="س" * 322))
        with self.assertRaises(ValidationError):
            ReferralSettings(**_valid_kwargs(share_text="س" * 323))

    def test_stored_share_text_that_is_too_long_falls_back_to_default(self):
        set_setting(self.db, "INVITE_SHARE_TEXT", "س" * 400)
        self.assertEqual(
            load_settings(self.db).share_text, default_settings().share_text
        )

    def test_share_text_with_link_macro_must_fit_the_share_button(self):
        # 1935 letters fit here, 1932 without the macro: there is no "&text="
        ReferralSettings(**_valid_kwargs(share_text="{invite_link} " + "a" * 1935))
        with self.assertRaises(ValidationError):
            ReferralSettings(**_valid_kwargs(share_text="{invite_link} " + "a" * 1936))
        with self.assertRaises(ValidationError):
            ReferralSettings(
                **_valid_kwargs(share_text="{invite_link} " * 2 + "س" * 320)
            )

    def test_share_text_macro_rejects_broken_placement(self):
        for text in (
            "join:{invite_link}now",
            "join{invite_link}",
            "{invite_link}را",
            "{invite_link}_",
            "{invite_link}/now",
            "{invite_link}?ref=x",
            "{invite_link}=1",
            "{invite_link}.now",
            "  @elora_bot {invite_link}",
        ):
            with self.subTest(text=text):
                with self.assertRaises(ValidationError):
                    ReferralSettings(**_valid_kwargs(share_text=text))

    def test_share_text_macro_accepts_normal_placement(self):
        for text in (
            "{invite_link}",
            "join: {invite_link}.",
            "{invite_link}?",
            "a\n{invite_link}\nb",
        ):
            ReferralSettings(**_valid_kwargs(share_text=text))

    def test_share_text_without_macro_may_start_with_at(self):
        ReferralSettings(**_valid_kwargs(share_text="@elora_bot join"))

    def test_save_then_load_roundtrip(self):
        original = ReferralSettings(
            **_valid_kwargs(
                levels=[
                    ReferralLevel(from_count=0, points=1),
                    ReferralLevel(from_count=10, points=2),
                    ReferralLevel(from_count=20, points=3),
                    ReferralLevel(from_count=40, points=4),
                ],
                friend_bonus=7,
                order_percent=9,
                monthly_cap=0,
            )
        )
        save_settings(self.db, original)
        self.assertEqual(load_settings(self.db), original)

    def test_levels_must_start_at_zero_and_ascend(self):
        bad_levels = [
            [ReferralLevel(from_count=1, points=5)],
            [
                ReferralLevel(from_count=0, points=5),
                ReferralLevel(from_count=0, points=9),
            ],
            [
                ReferralLevel(from_count=0, points=5),
                ReferralLevel(from_count=10, points=9),
                ReferralLevel(from_count=5, points=12),
            ],
            [],
        ]
        for levels in bad_levels:
            with self.subTest(levels=levels):
                with self.assertRaises(ValidationError):
                    ReferralSettings(**_valid_kwargs(levels=levels))

    def test_invite_message_requires_link_macro(self):
        with self.assertRaises(ValidationError):
            ReferralSettings(**_valid_kwargs(invite_message="no link here"))

    def test_invite_message_within_campaign_length(self):
        with self.assertRaises(ValidationError):
            ReferralSettings(
                **_valid_kwargs(invite_message="x" * 5000 + " {invite_link}")
            )

    def test_corrupt_stored_value_falls_back_to_default(self):
        set_setting(self.db, "REFERRAL_LEVELS", "not json")
        settings = load_settings(self.db)
        self.assertEqual(settings.levels, default_settings().levels)
        self.assertEqual(settings.friend_bonus, 5)
        self.assertEqual(settings.monthly_cap, 50)


class TestInviteMessageLinkLength(unittest.TestCase):
    LINK = "{invite_link}"

    def test_template_overflowing_once_link_is_inserted_is_rejected(self):
        # 4096 raw characters, but the 64-character stand-in makes it longer
        message = "a" * (TEXT_LIMIT - len(self.LINK)) + self.LINK
        with self.assertRaises(ValidationError):
            ReferralSettings(**_valid_kwargs(invite_message=message))

    def test_template_shortened_by_sixty_is_accepted(self):
        message = "a" * (TEXT_LIMIT - len(self.LINK) - 60) + self.LINK
        ReferralSettings(**_valid_kwargs(invite_message=message))


class TestReferralUpperBounds(unittest.TestCase):
    def test_values_over_the_bounds_are_rejected(self):
        with self.assertRaises(ValidationError):
            ReferralLevel(from_count=0, points=1000001)
        with self.assertRaises(ValidationError):
            ReferralSettings(**_valid_kwargs(friend_bonus=1000001))
        with self.assertRaises(ValidationError):
            ReferralSettings(**_valid_kwargs(monthly_cap=100001))

    def test_values_at_the_bounds_are_accepted(self):
        ReferralLevel(from_count=0, points=1000000)
        ReferralSettings(**_valid_kwargs(friend_bonus=1000000, monthly_cap=100000))


if __name__ == "__main__":
    unittest.main()

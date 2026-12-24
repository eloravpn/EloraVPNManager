import base64
import unittest
import urllib.parse
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from src.subscription import router as sub_router
from src.subscription import service as sub_service

GB = 1024**3
MB = 1024**2


def _make_account(**overrides):
    defaults = {
        "uuid": "11111111-1111-4111-8111-111111111111",
        "email": "user@example.com",
        "user_title": "سرویس ویژه",
        "service_title": "Gold 50GB",
        "enable": True,
        "used_traffic": int(12.5 * GB),
        "data_limit": 50 * GB,
        "expired_at": datetime(2026, 12, 20, 12, 0, 0),  # naive UTC
        "host_zone_id": 1,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


class TestClientDetection(unittest.TestCase):
    def test_modern_clients_detected(self):
        modern_uas = [
            "V2Box/5.14.2",
            "Happ/2.3.1/ios",
            "Streisand/1.6.30",
            "HiddifyNext/2.0.5",
            "Shadowrocket/2100 CFNetwork/1400",
            "v2RayTun/3.12.0",
            "Karing/1.0.29",
            "sing-box/1.9.0",
            "ClashMeta/1.18.0",
            "NekoBox/1.3.0",
            "v2rayNG/1.8.18",
            "v2rayNG/1.9.12",
            "v2rayNG/2.0.0",
        ]
        for ua in modern_uas:
            with self.subTest(ua=ua):
                self.assertTrue(sub_service.supports_subscription_headers(ua))

    def test_legacy_and_unknown_clients_detected(self):
        legacy_uas = [
            None,
            "",
            "   ",
            "v2rayNG",
            "v2rayNG/1.8.5",
            "v2rayNG/1.8.17",
            "v2rayNG/1.7.38",
            "v2rayN/6.45",
            "v2rayN/7.0.0",
            "NekoRay/3.26",
            "Mozilla/5.0 (Linux; Android 11)",
            "Dalvik/2.1.0",
            "curl/8.4.0",
        ]
        for ua in legacy_uas:
            with self.subTest(ua=ua):
                self.assertFalse(sub_service.supports_subscription_headers(ua))


class TestSubscriptionHeaders(unittest.TestCase):
    def test_normal_account_headers(self):
        acc = _make_account()
        with (
            patch.object(
                sub_service.config, "SUBSCRIPTION_PROFILE_UPDATE_INTERVAL", 12
            ),
            patch.object(sub_service.config, "SUBSCRIPTION_SUPPORT_URL", ""),
            patch.object(sub_service.config, "BOT_USER_NAME", "@EloraBot"),
        ):
            headers = sub_service.build_subscription_headers(acc)

        expected_expire = int(
            datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        )
        self.assertEqual(
            headers["Subscription-Userinfo"],
            f"upload=0; download={int(12.5 * GB)}; total={50 * GB}; expire={expected_expire}",
        )
        self.assertTrue(headers["Profile-Title"].startswith("base64:"))
        decoded_title = base64.b64decode(
            headers["Profile-Title"].split("base64:", 1)[1]
        ).decode("utf-8")
        self.assertEqual(decoded_title, "سرویس ویژه")
        self.assertEqual(headers["Profile-Update-Interval"], "12")
        self.assertEqual(headers["Support-Url"], "https://t.me/EloraBot")
        self.assertEqual(headers["Profile-Web-Page-Url"], "https://t.me/EloraBot")
        self.assertIn('filename="subscription"', headers["Content-Disposition"])
        self.assertIn("filename*=UTF-8''", headers["Content-Disposition"])

    def test_unlimited_traffic_and_no_expiry(self):
        acc = _make_account(data_limit=0, expired_at=None, user_title=None)
        with (
            patch.object(sub_service.config, "SUBSCRIPTION_SUPPORT_URL", ""),
            patch.object(sub_service.config, "BOT_USER_NAME", ""),
        ):
            headers = sub_service.build_subscription_headers(acc)

        self.assertEqual(
            headers["Subscription-Userinfo"],
            f"upload=0; download={int(12.5 * GB)}; total=0; expire=0",
        )
        self.assertNotIn("Support-Url", headers)
        decoded_title = base64.b64decode(
            headers["Profile-Title"].split("base64:", 1)[1]
        ).decode("utf-8")
        self.assertEqual(decoded_title, "Gold 50GB")

    def test_support_url_rejects_invalid_scheme_and_strips_crlf(self):
        acc = _make_account()
        with (
            patch.object(
                sub_service.config, "SUBSCRIPTION_SUPPORT_URL", "javascript:alert(1)"
            ),
            patch.object(sub_service.config, "BOT_USER_NAME", ""),
        ):
            headers = sub_service.build_subscription_headers(acc)
        self.assertNotIn("Support-Url", headers)

        with patch.object(
            sub_service.config,
            "SUBSCRIPTION_SUPPORT_URL",
            "https://t.me/EloraSupport\r\nX-Injected: bad",
        ):
            headers = sub_service.build_subscription_headers(acc)
        self.assertNotIn("\r", headers["Support-Url"])
        self.assertNotIn("\n", headers["Support-Url"])

    def test_update_interval_clamped_to_positive(self):
        acc = _make_account()
        with patch.object(
            sub_service.config, "SUBSCRIPTION_PROFILE_UPDATE_INTERVAL", -5
        ):
            headers = sub_service.build_subscription_headers(acc)
        self.assertEqual(headers["Profile-Update-Interval"], "1")


class TestLegacyStatusFormatting(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)

    def test_active_normal_compact_persian(self):
        acc = _make_account(
            used_traffic=int(12.5 * GB),
            data_limit=50 * GB,
            expired_at=self.now + timedelta(days=14),
        )
        remark = sub_service.build_legacy_status_remark(acc, now=self.now)
        self.assertEqual(remark, "📊 12.5/50G | ⏳ 14 روز")
        self.assertLessEqual(len(remark), 30)

    def test_active_less_than_one_day(self):
        acc = _make_account(
            used_traffic=500 * MB,
            data_limit=50 * GB,
            expired_at=self.now + timedelta(hours=5),
        )
        remark = sub_service.build_legacy_status_remark(acc, now=self.now)
        self.assertEqual(remark, "📊 500M/50G | ⏳ امروز")
        self.assertLessEqual(len(remark), 30)

    def test_unlimited_traffic(self):
        acc = _make_account(
            used_traffic=10 * GB,
            data_limit=0,
            expired_at=self.now + timedelta(days=10),
        )
        remark = sub_service.build_legacy_status_remark(acc, now=self.now)
        self.assertEqual(remark, "📊 10G/∞ | ⏳ 10 روز")
        self.assertLessEqual(len(remark), 30)

    def test_unlimited_time(self):
        acc = _make_account(
            used_traffic=0,
            data_limit=20 * GB,
            expired_at=None,
        )
        remark = sub_service.build_legacy_status_remark(acc, now=self.now)
        self.assertEqual(remark, "📊 0/20G | ⏳ نامحدود")
        self.assertLessEqual(len(remark), 30)

    def test_expired_account(self):
        acc = _make_account(expired_at=self.now - timedelta(days=1))
        remark = sub_service.build_legacy_status_remark(acc, now=self.now)
        self.assertEqual(remark, "⛔ منقضی\u200e | 12.5/50G")
        self.assertLessEqual(len(remark), 30)

    def test_traffic_depleted_account(self):
        acc = _make_account(
            used_traffic=50 * GB,
            data_limit=50 * GB,
            expired_at=self.now + timedelta(days=10),
        )
        remark = sub_service.build_legacy_status_remark(acc, now=self.now)
        self.assertEqual(remark, "⛔ اتمام حجم\u200e | 50/50G")
        self.assertLessEqual(len(remark), 30)

    def test_disabled_account(self):
        acc = _make_account(enable=False)
        remark = sub_service.build_legacy_status_remark(acc, now=self.now)
        self.assertEqual(remark, "⛔ غیرفعال\u200e | 12.5/50G")
        self.assertLessEqual(len(remark), 30)

    def test_legacy_status_link_is_valid_vless(self):
        acc = _make_account(expired_at=self.now + timedelta(days=14))
        link = sub_service.build_legacy_status_link(acc, now=self.now)
        self.assertTrue(
            link.startswith(
                "vless://00000000-0000-0000-0000-000000000000@127.0.0.1:443?"
            )
        )
        fragment = link.split("#", 1)[1]
        decoded = urllib.parse.unquote(fragment)
        self.assertIn("12.5/50G", decoded)
        self.assertIn("14 روز", decoded)


class TestSubscriptionRouter(unittest.TestCase):
    def _mock_request(self, ua: str):
        return SimpleNamespace(headers={"user-agent": ua})

    def test_modern_client_gets_headers_without_top_node(self):
        acc = _make_account()
        with (
            patch.object(
                sub_router.account_service, "get_account_by_uuid", return_value=acc
            ),
            patch.object(sub_router, "get_inbound_configs", return_value=([], 0)),
        ):
            resp = sub_router.sub(
                uuid=acc.uuid,
                request=self._mock_request("V2Box/5.14.2"),
                plain=True,
                db=None,
            )

        self.assertIn("subscription-userinfo", resp.headers)
        self.assertIn("profile-title", resp.headers)
        self.assertNotIn("127.0.0.1:443", resp.body.decode("utf-8"))

    def test_legacy_client_gets_headers_and_top_node(self):
        acc = _make_account()
        with (
            patch.object(
                sub_router.account_service, "get_account_by_uuid", return_value=acc
            ),
            patch.object(sub_router, "get_inbound_configs", return_value=([], 0)),
        ):
            resp = sub_router.sub(
                uuid=acc.uuid,
                request=self._mock_request("v2rayNG/1.8.5"),
                plain=True,
                db=None,
            )

        self.assertIn("subscription-userinfo", resp.headers)
        body = resp.body.decode("utf-8")
        self.assertTrue(
            body.startswith(
                "vless://00000000-0000-0000-0000-000000000000@127.0.0.1:443"
            )
        )

    def test_info_query_override_works(self):
        acc = _make_account()
        with (
            patch.object(
                sub_router.account_service, "get_account_by_uuid", return_value=acc
            ),
            patch.object(sub_router, "get_inbound_configs", return_value=([], 0)),
        ):
            resp = sub_router.sub(
                uuid=acc.uuid,
                request=self._mock_request("Happ/2.3.1"),
                plain=True,
                info=True,
                db=None,
            )

        self.assertIn("127.0.0.1:443", resp.body.decode("utf-8"))

    def test_base64_default_response_for_legacy_client(self):
        acc = _make_account()
        with (
            patch.object(
                sub_router.account_service, "get_account_by_uuid", return_value=acc
            ),
            patch.object(sub_router, "get_inbound_configs", return_value=([], 0)),
        ):
            resp = sub_router.sub(
                uuid=acc.uuid,
                request=self._mock_request("v2rayN/6.45"),
                plain=False,
                db=None,
            )

        decoded = base64.b64decode(resp.body).decode("utf-8")
        self.assertTrue(
            decoded.startswith(
                "vless://00000000-0000-0000-0000-000000000000@127.0.0.1:443"
            )
        )

    def test_info_false_hides_top_node_on_legacy_client(self):
        acc = _make_account()
        with (
            patch.object(
                sub_router.account_service, "get_account_by_uuid", return_value=acc
            ),
            patch.object(sub_router, "get_inbound_configs", return_value=([], 0)),
        ):
            resp = sub_router.sub(
                uuid=acc.uuid,
                request=self._mock_request("v2rayN/6.45"),
                plain=True,
                info=False,
                db=None,
            )

        self.assertEqual(resp.body.decode("utf-8"), "")

    def test_missing_account_raises_404(self):
        from fastapi import HTTPException

        with patch.object(
            sub_router.account_service, "get_account_by_uuid", return_value=None
        ):
            with self.assertRaises(HTTPException) as ctx:
                sub_router.sub(
                    uuid="00000000-0000-4000-8000-000000000000",
                    request=self._mock_request("Happ/2.3.1"),
                    db=None,
                )
        self.assertEqual(ctx.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()

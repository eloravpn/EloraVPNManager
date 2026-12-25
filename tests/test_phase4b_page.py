"""Phase 4B (S-11): the page behind the subscription link; apps get what they got."""

import base64
import re
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from src.subscription import router as sub_router
from src.subscription import service as sub_service

GB = 1024**3
BROWSER = (
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36"
)
HTML = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
UUID = "11111111-1111-4111-8111-111111111111"
APPS = [
    "V2Box/5.14.2",
    "Happ/2.3.1/ios",
    "Streisand/1.6.30",
    "Shadowrocket/2100 CFNetwork/1400",
    "v2rayNG/1.8.18",
    "v2rayNG/1.8.5",
    "v2rayN/6.45",
    "NekoRay/3.26",
    "Dalvik/2.1.0 (Linux; U; Android 11)",
    "curl/8.4.0",
    "okhttp/4.12.0",
    "Mozilla/5.0 (Linux; Android 11) sing-box/1.9.0",
]


def account(**overrides):
    data = dict(
        uuid=UUID,
        email="user@example.com",
        user_title="سرویس ویژه",
        service_title="Gold",
        enable=True,
        used_traffic=10 * GB,
        data_limit=50 * GB,
        expired_at=datetime.utcnow() + timedelta(days=10, hours=1),
        host_zone_id=1,
    )
    data.update(overrides)
    return SimpleNamespace(**data)


class PageCase(unittest.TestCase):
    def setUp(self):
        self.acc = account()
        for target, value in (
            (
                sub_router.account_service,
                patch.object(
                    sub_router.account_service,
                    "get_account_by_uuid",
                    side_effect=lambda db, uuid: self.acc if uuid == UUID else None,
                ),
            ),
            (
                None,
                patch.object(sub_router, "get_inbound_configs", return_value=([], 0)),
            ),
            (
                None,
                patch.object(
                    sub_router.config, "SUBSCRIPTION_BASE_URL", "https://s.example/sub"
                ),
            ),
            (
                None,
                patch.object(
                    sub_service.config,
                    "SUBSCRIPTION_SUPPORT_URL",
                    "https://t.me/support",
                ),
            ),
        ):
            value.start()
            self.addCleanup(value.stop)

    def get(self, ua=None, accept=None, query=None, uuid=UUID):
        headers = {}
        if ua is not None:
            headers["user-agent"] = ua
        if accept is not None:
            headers["accept"] = accept
        try:
            r = sub_router.sub(
                uuid=uuid,
                request=SimpleNamespace(headers=headers),
                db=None,
                **(query or {}),
            )
        except HTTPException as error:
            return SimpleNamespace(status_code=error.status_code)
        return SimpleNamespace(
            status_code=r.status_code,
            content=r.body,
            text=r.body.decode(),
            headers=r.headers,
        )


class AppsKeepTodaysAnswerTest(PageCase):
    def test_apps_and_scripts_get_the_same_bytes_and_headers_with_any_accept(self):
        for ua in APPS + [BROWSER, None]:
            base = self.get(ua=ua, accept="*/*" if ua == BROWSER else None)
            self.assertNotIn("text/html", base.headers["content-type"], ua)
            for accept in (None, "*/*", "text/plain", "application/json"):
                with self.subTest(ua=ua, accept=accept):
                    r = self.get(ua=ua, accept=accept)
                    self.assertEqual(r.content, base.content)
                    self.assertEqual(dict(r.headers), dict(base.headers))

    def test_apps_that_send_html_in_accept_still_get_the_config(self):
        for ua in [
            a
            for a in APPS
            if a.startswith(
                (
                    "V2Box",
                    "Happ",
                    "Streisand",
                    "Shadowrocket",
                    "v2rayNG/1.8.18",
                    "Mozilla/5.0 (Linux; Android 11) sing",
                )
            )
        ]:
            with self.subTest(ua=ua):
                r = self.get(ua=ua, accept=HTML)
                self.assertNotIn("text/html", r.headers["content-type"])
                self.assertIn("subscription-userinfo", r.headers)

    def test_non_browser_agents_with_html_accept_keep_the_config(self):
        for ua in ("curl/8.4.0", "Dalvik/2.1.0", "v2rayN/6.45", None):
            with self.subTest(ua=ua):
                self.assertNotIn(
                    "text/html", self.get(ua=ua, accept=HTML).headers["content-type"]
                )

    def test_options_keep_the_config_even_in_a_browser(self):
        for query in (
            {"plain": True},
            {"info": False},
            {"info": True},
            {"q": "x"},
            {"resolve": True},
            {"develop": True},
            {"address": "a.b"},
            {"size": 5},
        ):
            with self.subTest(query=query):
                r = self.get(ua=BROWSER, accept=HTML, query=query)
                self.assertNotIn("text/html", r.headers["content-type"])

    def test_the_app_answer_is_marked_for_caches(self):
        h = self.get(ua="Happ/2.3.1", accept="*/*").headers
        self.assertEqual(h["vary"], "Accept, User-Agent")
        self.assertEqual(h["cache-control"], "no-store")

    def test_the_body_is_the_base64_config_as_before(self):
        r = self.get(ua="v2rayN/6.45", accept="*/*")
        self.assertTrue(base64.b64decode(r.content).decode().startswith("vless://"))

    def test_an_unknown_link_is_a_404_for_everyone(self):
        other = "22222222-2222-4222-8222-222222222222"
        for ua, accept in ((BROWSER, HTML), ("Happ/2", None)):
            self.assertEqual(
                self.get(ua=ua, accept=accept, uuid=other).status_code, 404
            )


class PageTest(PageCase):
    def page(self):
        r = self.get(ua=BROWSER, accept=HTML)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.headers["content-type"].startswith("text/html"))
        return r

    def test_headers(self):
        h = self.page().headers
        self.assertEqual(h["cache-control"], "no-store")
        self.assertEqual(h["referrer-policy"], "no-referrer")
        self.assertEqual(h["x-robots-tag"], "noindex")
        self.assertEqual(h["vary"], "Accept, User-Agent")
        csp = h["content-security-policy"]
        self.assertIn("default-src 'none'", csp)
        self.assertIn("img-src data:", csp)
        self.assertNotIn("unsafe-inline", csp)
        self.assertNotIn("http", csp)
        self.assertNotIn("subscription-userinfo", h)

    def test_inline_style_and_script_carry_the_nonce_of_the_policy(self):
        r = self.page()
        nonce = re.search(
            r"script-src 'nonce-([^']+)'", r.headers["content-security-policy"]
        ).group(1)
        self.assertIn(
            f"style-src 'nonce-{nonce}'", r.headers["content-security-policy"]
        )
        self.assertEqual(
            re.findall(r"<(?:script|style)\b[^>]*>", r.text),
            [f'<style nonce="{nonce}">', f'<script nonce="{nonce}">'],
        )
        self.assertNotRegex(
            r.text, r"\son\w+=|javascript:|style=|https?://(?!s\.example|t\.me)"
        )
        self.assertNotEqual(
            nonce,
            re.search(
                r"script-src 'nonce-([^']+)'",
                self.page().headers["content-security-policy"],
            ).group(1),
        )

    def test_shows_the_service_state_and_numbers(self):
        text = self.page().text
        for part in (
            "سرویس ویژه",
            "فعال",
            "11 روز",
            "10/50G",
            "کپی لینک",
            "پشتیبانی",
            "https://t.me/support",
            f"https://s.example/sub/{UUID}",
            'dir="rtl"',
            "width=device-width",
        ):
            self.assertIn(part, text)
        self.assertIn('<progress max="', text)

    def test_the_qr_is_inline_and_decodes_to_the_link(self):
        text = self.page().text
        m = re.search(r'src="data:image/png;base64,([^"]+)"', text)
        self.assertTrue(base64.b64decode(m.group(1)).startswith(b"\x89PNG"))
        self.assertEqual(len(re.findall(r"<img\b", text)), 1)

    def test_the_name_is_escaped_everywhere(self):
        self.acc = account(user_title="<script>alert(1)</script>\"'&")
        text = self.page().text
        self.assertNotIn("<script>alert", text)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", text)

    def test_a_link_with_markup_cannot_break_the_input(self):
        with patch.object(
            sub_router.config, "SUBSCRIPTION_BASE_URL", 'https://x/"><b>'
        ):
            text = self.page().text
        self.assertNotIn("<b>", text)

    def test_no_personal_data_or_balance(self):
        self.acc = account(
            user=SimpleNamespace(
                full_name="Ali Rezai",
                phone="09123456789",
                telegram_chat_id=7771234,
                balance=5555123,
            )
        )
        text = self.page().text
        for private in (
            "user@example.com",
            "Ali Rezai",
            "09123456789",
            "7771234",
            "5555123",
        ):
            self.assertNotIn(private, text)

    def test_disabled_ended_and_finished_services_still_show_their_state(self):
        cases = (
            (dict(enable=False), "غیرفعال"),
            (dict(expired_at=datetime.utcnow() - timedelta(days=1)), "منقضی‌شده"),
            (dict(used_traffic=60 * GB), "حجم تمام شده"),
        )
        for fields, state in cases:
            with self.subTest(state=state):
                self.acc = account(**fields)
                text = self.page().text
                self.assertIn(state, text)
                self.assertIn('class="state off"', text)

    def test_no_expiry_and_no_limit(self):
        self.acc = account(expired_at=None, data_limit=0, used_traffic=3 * GB)
        text = self.page().text
        self.assertIn("نامحدود", text)
        self.assertIn("3G/∞", text)
        self.assertNotIn("<progress", text)
        self.assertIn('class="state on"', text)

    def test_without_a_base_url_or_support_the_page_still_works(self):
        with (
            patch.object(sub_router.config, "SUBSCRIPTION_BASE_URL", ""),
            patch.object(sub_service.config, "SUBSCRIPTION_SUPPORT_URL", ""),
            patch.object(sub_service.config, "BOT_USER_NAME", ""),
        ):
            text = self.page().text
        self.assertNotIn("<img", text)
        self.assertNotIn("<script", text)


if __name__ == "__main__":
    unittest.main()

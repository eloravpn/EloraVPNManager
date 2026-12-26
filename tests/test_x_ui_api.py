import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import requests
from fastapi import HTTPException

from src import config
from src.hosts.schemas import InboundFlow
from src.hosts.check import check_host
from src.hosts.schemas import HostConnection, HostType
from src.inbounds.refresh import contact_error
from src.inbounds.schemas import InboundFlow, InboundType
from src.inbounds import accounts
from src.jobs import account_jobs
from src.middleware import router as middleware_router
from src.middleware.x_ui import MHSANAEI, XUI, XUIAuthenticationError, _PanelSession
from tests import test_host_check


def _make_db_host(**overrides) -> SimpleNamespace:
    """A host as the database returns it."""
    data = {
        "id": 1,
        "host_zone_id": 1,
        "name": "DE-1",
        "domain": "panel.example.com",
        "port": 2053,
        "username": "admin",
        "password": "secret",
        "ip": "192.0.2.10",
        "api_path": "/secretpath/panel/api/",
        "enable": True,
        "master": True,
        "type": HostType.x_ui_sanaei,
    }
    data.update(overrides)
    return SimpleNamespace(**data)


def _make_connection(**overrides) -> HostConnection:
    return HostConnection.from_orm(_make_db_host(**overrides))


class TestRedirectsOfARealServer(test_host_check.CheckCase):
    panel = test_host_check.RealClientTest.panel
    old_path = test_host_check.RealClientTest.old_path
    assert_sign_in = test_host_check.RealClientTest.assert_sign_in

    def test_a_redirect_to_another_server_is_refused(self):
        seen = []
        other = self.panel(seen=seen)
        for code in (302, 307):
            for target in (
                f"http://127.0.0.1:{other}",  # another port
                f"http://localhost:{other}",
                f"https://127.0.0.1:{other}",
            ):
                port = self.panel(redirect=(code, target))
                for login in ({}, {"username": "bearer"}):
                    conn = self.old_path(port, **login)
                    with self.subTest(code=code, target=target, login=login):
                        for timeout in (None, 4):  # the jobs' client, the bounded one
                            with self.assertRaises(XUIAuthenticationError) as raised:
                                MHSANAEI(host=conn, timeout=timeout)
                            self.assertEqual(raised.exception.kind, "redirect")
                            self.assertEqual(
                                contact_error(raised.exception),
                                test_host_check.REDIRECT_MESSAGE,
                            )
                        self.assert_sign_in(check_host(conn), "fail")
        self.assertEqual(seen, [])

    def test_a_later_redirect_to_another_server_is_no_answer(self):
        seen = []
        other = self.panel(seen=seen)
        port = self.panel()
        for login in ({}, {"username": "bearer"}):
            for timeout in (None, 4):
                client = MHSANAEI(host=self.conn(port=port, **login), timeout=timeout)
                self.addCleanup(client.close)
                moved = self.panel(redirect=(307, f"http://127.0.0.1:{other}"))
                client._base_api_url = f"http://127.0.0.1:{moved}/old/p/panel/api"
                self.assertIsNone(client.list_inbounds())
                self.assertIsNone(client.get_inbound(1))
                self.assertFalse(client.bulk_delete_clients(["1_bob"]))
        self.assertEqual(seen, [])

    def test_a_redirect_on_the_same_server_still_works(self):
        port = self.panel(redirect=(307, ""))
        for timeout in (None, 4):
            for login in ({}, {"username": "bearer"}):
                client = MHSANAEI(host=self.old_path(port, **login), timeout=timeout)
                self.addCleanup(client.close)
                self.assertEqual(client.list_inbounds(), [test_host_check.inbound(1)])


class TestRedirectTarget(unittest.TestCase):
    def target(self, url, location):
        response = requests.Response()
        response.url, response.status_code = url, 302
        response.headers["Location"] = location
        return _PanelSession().get_redirect_target(response)

    def test_the_same_server(self):
        for url, location in (
            ("http://p.example.com/a", "/b"),
            ("http://p.example.com/a", "b"),
            ("http://p.example.com/a", "//P.example.com/b"),
            ("http://p.example.com/a", "http://p.example.com:80/b"),
            ("https://p.example.com:443/a", "https://p.example.com/b"),
            ("https://[2001:db8::1]:2053/a", "https://[2001:db8::1]:2053/b"),
        ):
            with self.subTest(url=url, location=location):
                self.assertEqual(self.target(url, location), location)

    def test_another_server(self):
        for url, location in (
            ("http://p.example.com/a", "https://p.example.com/a"),
            ("https://p.example.com/a", "http://p.example.com/a"),
            ("http://p.example.com:2053/a", "https://p.example.com:2053/a"),
            ("https://p.example.com:2053/a", "https://p.example.com/a"),
            ("https://p.example.com/a", "https://q.example.com/a"),
            ("https://p.example.com/a", "//q.example.com/a"),
            ("https://p.example.com/a", "https://p.example.com@q.example.com/a"),
            ("https://p.example.com/a", "https://p.example.com:x/a"),
            ("https://p.example.com/a", "https://[p.example.com/a"),
        ):
            with self.subTest(url=url, location=location):
                with self.assertRaises(XUIAuthenticationError) as raised:
                    self.target(url, location)
                self.assertEqual(raised.exception.kind, "redirect")
                self.assertNotIn("example.com", str(raised.exception))


def _json_response(status_code: int = 200, payload=None, text: str = ""):
    resp = MagicMock()
    resp.status_code = status_code
    if payload is not None:
        resp.json.return_value = payload
        resp.text = json.dumps(payload)
    else:
        resp.json.side_effect = ValueError("No JSON")
        resp.text = text
    return resp


class TestMHSANAEIAuthAndSession(unittest.TestCase):
    @patch("src.middleware.x_ui._PanelSession")
    def test_cookie_login_uses_json_csrf_and_normalizes_trailing_slash(
        self, mock_session_cls
    ):
        session = MagicMock()
        mock_session_cls.return_value = session
        session.get.side_effect = [
            _json_response(200, {"success": True, "obj": "pre-csrf-123"}),
            _json_response(200, {"success": True, "obj": "post-csrf-456"}),
        ]
        session.post.return_value = _json_response(
            200, {"success": True, "msg": "Logged in successfully"}
        )

        host = _make_connection(api_path="/KJa8N6aEWlUSrsuCOs/panel/api/")
        client = MHSANAEI(host=host)

        self.assertEqual(
            client._base_api_url,
            "https://panel.example.com:2053/KJa8N6aEWlUSrsuCOs/panel/api",
        )
        self.assertEqual(
            client._base_panel_url,
            "https://panel.example.com:2053/KJa8N6aEWlUSrsuCOs",
        )
        self.assertEqual(client._csrf_token, "post-csrf-456")

        # Verify login sent JSON body + pre-login X-CSRF-Token on the same session
        login_call = session.post.call_args
        self.assertEqual(
            login_call.args[0],
            "https://panel.example.com:2053/KJa8N6aEWlUSrsuCOs/login",
        )
        self.assertEqual(
            login_call.kwargs["json"],
            {"username": "admin", "password": "secret"},
        )
        self.assertEqual(login_call.kwargs["headers"]["X-CSRF-Token"], "pre-csrf-123")
        self.assertEqual(session.get.call_count, 2)

    @patch("src.middleware.x_ui._PanelSession")
    def test_a_refused_login_says_why_without_the_reply(self, mock_session_cls):
        refused = {"success": False, "msg": "planted secret"}
        session = mock_session_cls.return_value
        session.get.return_value = _json_response(200, {"success": True, "obj": "t1"})
        two_factor_on = _json_response(200, {"success": True, "obj": True})
        two_factor_off = _json_response(200, {"success": True, "obj": False})
        plain_http = "Client sent an HTTP request to an HTTPS server.\n"
        for kind, answers in (
            ("credentials", [_json_response(200, refused), two_factor_off]),
            ("credentials", [_json_response(400, refused), two_factor_off]),
            ("credentials", [_json_response(200, refused), requests.Timeout()]),
            ("credentials", [_json_response(200, refused), _json_response(403)]),
            (
                "credentials",
                [
                    _json_response(200, refused),
                    XUIAuthenticationError("planted secret", "redirect"),
                ],
            ),
            ("two_factor", [_json_response(200, refused), two_factor_on]),
            ("path", [_json_response(404, text="planted secret")]),
            ("path", [_json_response(404, refused)]),
            ("path", [_json_response(401, text="planted secret")]),
            ("path", [_json_response(200, text="<html>planted secret")]),
            ("path", [_json_response(200, {"other": "planted secret"})]),
            ("plain_http", [_json_response(400, text=plain_http)]),
            ("unavailable", [_json_response(500, refused)]),
            ("unavailable", [_json_response(502, text="planted secret")]),
        ):
            with self.subTest(kind=kind, answers=answers):
                session.post.side_effect = answers
                with self.assertLogs("uvicorn.default", "ERROR") as logs:
                    with self.assertRaises(XUIAuthenticationError) as ctx:
                        MHSANAEI(host=_make_connection())
                self.assertEqual(ctx.exception.kind, kind)
                shown = str(ctx.exception) + "".join(logs.output)
                self.assertNotIn("secret", shown)
                self.assertIn(f"(HTTP {answers[0].status_code})", logs.output[0])

        session.post.side_effect = [_json_response(200, refused), two_factor_on]
        with self.assertLogs("uvicorn.default", "ERROR"):
            with self.assertRaises(XUIAuthenticationError):
                MHSANAEI(host=_make_connection())
        url = session.post.call_args.args[0]
        self.assertEqual(
            url, "https://panel.example.com:2053/secretpath/getTwoFactorEnable"
        )
        headers = session.post.call_args.kwargs["headers"]
        self.assertEqual(headers["X-CSRF-Token"], "t1")

    @patch("src.middleware.x_ui._PanelSession")
    def test_a_refused_token_is_not_a_wrong_path(self, mock_session_cls):
        session = mock_session_cls.return_value
        host = _make_connection(username="bearer", password="scoped-token-xyz")
        for status, kind in (
            (401, "token"),
            (404, "path"),
            (200, "path"),
            (503, "unavailable"),
        ):
            session.request.return_value = _json_response(status, text="planted")
            with self.assertLogs("uvicorn.default", "ERROR") as logs:
                with self.assertRaises(XUIAuthenticationError) as ctx:
                    MHSANAEI(host=host)
            self.assertEqual(ctx.exception.kind, kind)
            shown = str(ctx.exception) + "".join(logs.output)
            self.assertNotIn("planted", shown)
            self.assertNotIn("scoped-token-xyz", shown)
        # x-ui answers a wrong token with 404 without this header
        headers = session.request.call_args.kwargs["headers"]
        self.assertEqual(headers["X-Requested-With"], "XMLHttpRequest")

    @patch("src.middleware.x_ui._PanelSession")
    def test_a_lost_connection_is_not_a_refused_sign_in(self, mock_session_cls):
        session = mock_session_cls.return_value
        session.get.side_effect = requests.ConnectionError("planted reply")
        session.post.side_effect = requests.ConnectionError()
        session.request.side_effect = requests.Timeout()
        with self.assertLogs("uvicorn.default", "WARNING") as logs:
            with self.assertRaises(requests.ConnectionError):
                MHSANAEI(host=_make_connection())
        self.assertIn("ConnectionError", logs.output[0])
        self.assertNotIn("planted", "".join(logs.output))
        with self.assertRaises(requests.Timeout):
            MHSANAEI(host=_make_connection(username="bearer"))

    @patch("src.middleware.x_ui._PanelSession")
    def test_signing_in_logs_no_address(self, mock_session_cls):
        session = mock_session_cls.return_value
        ok = _json_response(200, {"success": True, "obj": "t1"})
        session.get.return_value = session.post.return_value = ok
        connection = _make_connection()
        with self.assertLogs("uvicorn.default", "DEBUG") as logs:
            xui = MHSANAEI(host=connection)
        shown = "".join(logs.output)
        self.assertNotIn(connection.domain, shown)
        self.assertNotIn(xui._base_api_url, shown)
        self.assertNotIn("://", shown)

    @patch("src.middleware.x_ui._PanelSession")
    def test_every_request_uses_the_given_timeout(self, mock_session_cls):
        session = mock_session_cls.return_value
        ok = _json_response(200, {"success": True, "obj": "t1"})
        session.get.return_value = session.post.return_value = ok
        session.request.return_value = ok
        for given, used in ((None, config.X_UI_REQUEST_TIMEOUT), (1.5, 1.5)):
            session.reset_mock()
            xui = XUI(host=_make_connection(), timeout=given)
            xui.api.get_status()
            xui.api.list_inbounds()
            XUI(host=_make_connection(username="bearer"), timeout=given)
            calls = (
                session.get.call_args_list
                + session.post.call_args_list
                + session.request.call_args_list
            )
            self.assertEqual({c.kwargs["timeout"] for c in calls}, {used})
            xui.api.list_inbounds(timeout=9)
            self.assertEqual(session.request.call_args.kwargs["timeout"], 9)

        for login in ({}, {"username": "bearer"}):
            session.reset_mock()
            xui = XUI(host=_make_connection(**login), timeout=20, sign_in_timeout=4)
            calls = (
                session.get.call_args_list
                + session.post.call_args_list
                + session.request.call_args_list
            )
            self.assertEqual({c.kwargs["timeout"] for c in calls}, {4})
            xui.api.get_inbound(1)
            self.assertEqual(session.request.call_args.kwargs["timeout"], 20)

    @patch("src.middleware.x_ui._PanelSession")
    def test_bearer_token_skips_login_and_csrf_and_verifies_status(
        self, mock_session_cls
    ):
        session = MagicMock()
        mock_session_cls.return_value = session
        session.request.return_value = _json_response(
            200, {"success": True, "msg": "", "obj": {"xray": {"state": "running"}}}
        )

        host = _make_connection(username="bearer", password="scoped-token-xyz")
        client = MHSANAEI(host=host)

        session.get.assert_not_called()
        session.post.assert_not_called()
        session.request.assert_called_once()
        req_kwargs = session.request.call_args.kwargs
        self.assertEqual(req_kwargs["method"], "GET")
        self.assertTrue(req_kwargs["url"].endswith("/panel/api/server/status"))
        self.assertEqual(
            req_kwargs["headers"]["Authorization"], "Bearer scoped-token-xyz"
        )
        self.assertIsNone(client._csrf_token)

    def test_franzkafkayu_accepts_host_kwarg(self):
        host = _make_connection(type=HostType.x_ui_kafka)
        wrapper = XUI(host=host)
        self.assertIsNotNone(wrapper.api)


class TestMHSANAEIEndpoints(unittest.TestCase):
    def setUp(self):
        patcher = patch("src.middleware.x_ui._PanelSession")
        self.addCleanup(patcher.stop)
        mock_session_cls = patcher.start()
        self.session = MagicMock()
        mock_session_cls.return_value = self.session
        self.session.get.side_effect = [
            _json_response(200, {"success": True, "obj": "pre-token"}),
            _json_response(200, {"success": True, "obj": "post-token"}),
        ]
        self.session.post.return_value = _json_response(
            200, {"success": True, "msg": "ok"}
        )
        self.client = MHSANAEI(host=_make_connection())

    def test_get_status(self):
        self.session.request.return_value = _json_response(
            200, {"success": True, "obj": {"panelVersion": "3.5.0"}}
        )
        self.assertEqual(self.client.get_status(), {"panelVersion": "3.5.0"})
        self.assertTrue(
            self.session.request.call_args.kwargs["url"].endswith("/server/status")
        )
        for payload in ({"success": True, "obj": None}, {"success": False, "obj": {}}):
            self.session.request.return_value = _json_response(200, payload)
            self.assertIsNone(self.client.get_status())
        self.session.request.side_effect = requests.Timeout()
        with self.assertRaises(requests.Timeout):
            self.client.get_status()

    def test_list_inbounds(self):
        for payload, expected in (
            ({"success": True, "obj": [{"id": 1}]}, [{"id": 1}]),
            ({"success": True, "obj": None}, []),
            ({"success": True, "obj": {}}, None),
            ({"success": False, "obj": []}, None),
        ):
            self.session.request.return_value = _json_response(200, payload)
            self.assertEqual(self.client.list_inbounds(), expected)
        self.assertTrue(
            self.session.request.call_args.kwargs["url"].endswith("/inbounds/list")
        )
        self.session.request.return_value = _json_response(200, text="<html>")
        with self.assertLogs("uvicorn.default", "WARNING"):
            self.assertIsNone(self.client.list_inbounds())
        self.session.request.side_effect = requests.ConnectionError("planted reply")
        with self.assertLogs("uvicorn.default", "WARNING") as logs:
            self.assertIsNone(self.client.list_inbounds())
        self.assertIn("ConnectionError", logs.output[0])
        self.assertNotIn("planted", "".join(logs.output))

    def test_list_options(self):
        for payload, expected in (
            ({"success": True, "obj": [{"id": 1}]}, [{"id": 1}]),
            ({"success": False, "obj": []}, None),
        ):
            self.session.request.return_value = _json_response(200, payload)
            self.assertEqual(self.client.list_options(timeout=3), expected)
        sent = self.session.request.call_args.kwargs
        self.assertTrue(sent["url"].endswith("/panel/api/inbounds/options"))
        self.assertEqual((sent["method"], sent["timeout"]), ("GET", 3))
        self.session.request.side_effect = requests.ConnectionError("planted")
        with self.assertLogs("uvicorn.default", "WARNING") as logs:
            self.assertIsNone(self.client.list_options())
        self.assertNotIn("planted", "".join(logs.output))

    def test_a_failed_request_does_not_log_the_reply(self):
        self.session.request.return_value = _json_response(500, text="planted")
        with self.assertLogs("uvicorn.default", "WARNING") as logs:
            self.assertIsNone(self.client.list_inbounds())
        self.assertIn("500", logs.output[0])
        self.assertNotIn("planted", "".join(logs.output))

    def test_get_inbound_is_none_on_any_failure(self):
        obj = {"id": 5}
        self.session.request.return_value = _json_response(
            200, {"success": True, "obj": obj}
        )
        self.assertEqual(self.client.get_inbound(5), obj)
        for payload in ({"success": False, "obj": obj}, {"success": True, "obj": []}):
            self.session.request.return_value = _json_response(200, payload)
            self.assertIsNone(self.client.get_inbound(5))
        self.session.request.side_effect = requests.ConnectionError("planted")
        with self.assertLogs("uvicorn.default", "WARNING") as logs:
            self.assertIsNone(self.client.get_inbound(5))
        self.assertIn("ConnectionError", logs.output[0])
        self.assertNotIn("planted", "".join(logs.output))

    def test_add_client_omits_alter_id_and_supports_trojan_password(self):
        self.session.request.return_value = _json_response(
            200, {"success": True, "msg": "Client added"}
        )

        ok = self.client.add_client(
            inbound_id=3,
            email="3_alice@example.com",
            uuid="uuid-1234",
            ip_limit=2,
            flow=InboundFlow.xtls_rprx_vision,
            protocol=InboundType.Trojan,
        )

        self.assertTrue(ok)
        call_kwargs = self.session.request.call_args.kwargs
        self.assertEqual(call_kwargs["method"], "POST")
        self.assertTrue(call_kwargs["url"].endswith("/panel/api/clients/add"))
        self.assertEqual(call_kwargs["headers"]["X-CSRF-Token"], "post-token")
        self.assertEqual(call_kwargs["headers"]["Accept"], "application/json")
        body = call_kwargs["json"]
        self.assertEqual(body["inboundIds"], [3])
        self.assertNotIn("alterId", body["client"])
        self.assertNotIn("subId", body["client"])
        self.assertEqual(body["client"]["id"], "uuid-1234")
        self.assertEqual(body["client"]["password"], "uuid-1234")
        self.assertEqual(body["client"]["flow"], "xtls-rprx-vision")
        self.assertEqual(body["client"]["tgId"], 0)

    def test_update_client_partial_semantics_omits_unset_fields(self):
        self.session.request.return_value = _json_response(
            200, {"success": True, "msg": "Client updated"}
        )

        ok = self.client.update_client(
            inbound_id=3,
            email="3_user+tag@example.com",
            uuid="uuid-1234",
            enable=False,
            ip_limit=3,
            flow=None,
        )

        self.assertTrue(ok)
        call_kwargs = self.session.request.call_args.kwargs
        self.assertTrue(
            call_kwargs["url"].endswith(
                "/panel/api/clients/update/3_user%2Btag%40example.com"
            )
        )
        body = call_kwargs["json"]
        self.assertEqual(
            body,
            {
                "email": "3_user+tag@example.com",
                "id": "uuid-1234",
                "enable": False,
                "limitIp": 3,
            },
        )
        self.assertNotIn("totalGB", body)
        self.assertNotIn("expiryTime", body)
        self.assertNotIn("flow", body)
        self.assertNotIn("alterId", body)

    def test_reserved_dot_email_uses_query_param_alias_on_update_and_delete(self):
        self.session.request.return_value = _json_response(
            200, {"success": True, "msg": "ok"}
        )

        self.assertTrue(
            self.client.update_client(inbound_id=1, email=".", enable=False)
        )
        upd_kwargs = self.session.request.call_args.kwargs
        self.assertTrue(upd_kwargs["url"].endswith("/panel/api/clients/update"))
        self.assertEqual(upd_kwargs["params"], {"email": "."})

        self.assertTrue(self.client.delete_client(inbound_id=1, email=".."))
        del_kwargs = self.session.request.call_args.kwargs
        self.assertTrue(del_kwargs["url"].endswith("/panel/api/clients/del"))
        self.assertEqual(del_kwargs["params"], {"email": ".."})

    def test_reset_clients_traffic_scopes_to_inbound_via_bulk_reset(self):
        self.session.request.side_effect = [
            _json_response(
                200,
                {
                    "success": True,
                    "obj": {
                        "id": 7,
                        "settings": {
                            "clients": [
                                {"email": "7_u1", "enable": True},
                                {"email": "7_u2", "enable": True},
                            ]
                        },
                    },
                },
            ),
            _json_response(200, {"success": True, "obj": {"affected": 2}}),
        ]

        self.assertTrue(self.client.reset_clients_traffic(inbound_id=7))
        self.assertEqual(self.session.request.call_count, 2)
        second_call = self.session.request.call_args_list[1].kwargs
        self.assertTrue(
            second_call["url"].endswith("/panel/api/clients/bulkResetTraffic")
        )
        self.assertEqual(second_call["json"], {"emails": ["7_u1", "7_u2"]})

    def test_bulk_set_flow_sends_none_to_clear_it(self):
        self.session.request.return_value = _json_response(200, {"success": True})
        for flow, value in (
            (InboundFlow.xtls_rprx_vision, "xtls-rprx-vision"),
            (None, "none"),
            ("", "none"),
        ):
            self.assertTrue(self.client.bulk_set_flow(["1_a", "1_a", "1_b"], flow))
            sent = self.session.request.call_args.kwargs
            self.assertTrue(sent["url"].endswith("/panel/api/clients/bulkAdjust"))
            self.assertEqual(sent["json"], {"emails": ["1_a", "1_b"], "flow": value})

        self.session.request.return_value = _json_response(404, {})
        self.assertFalse(self.client.bulk_set_flow(["1_a"], None))

    def test_get_inbound_clients_returns_empty_list_when_settings_empty_and_none_on_error(
        self,
    ):
        self.session.request.side_effect = [
            _json_response(
                200,
                {
                    "success": True,
                    "obj": {"id": 5, "settings": {"decryption": "none"}},
                },
            ),
            _json_response(
                200,
                {"success": False, "msg": "Inbound not found", "obj": None},
            ),
        ]

        empty_clients = self.client.get_inbound_clients(5)
        self.assertEqual(empty_clients, [])

        missing_inbound = self.client.get_inbound_clients(999)
        self.assertIsNone(missing_inbound)

    def test_delete_client_supports_direct_email_and_trojan_password_lookup(self):
        # Direct email delete skips GET /inbounds/get/{id}
        self.session.request.return_value = _json_response(
            200, {"success": True, "msg": "Client deleted"}
        )
        self.assertTrue(
            self.client.delete_client(inbound_id=2, uuid="u-1", email="2_bob")
        )
        self.assertEqual(self.session.request.call_count, 1)
        self.assertTrue(
            self.session.request.call_args.kwargs["url"].endswith(
                "/panel/api/clients/del/2_bob"
            )
        )

        # Fallback lookup matches Trojan password when email is omitted
        self.session.request.reset_mock()
        self.session.request.side_effect = [
            _json_response(
                200,
                {
                    "success": True,
                    "obj": {
                        "id": 2,
                        "settings": {
                            "clients": [
                                {
                                    "email": "2_trojan_user",
                                    "password": "trojan-secret-uuid",
                                }
                            ]
                        },
                    },
                },
            ),
            _json_response(200, {"success": True, "msg": "Client deleted"}),
        ]
        self.assertTrue(
            self.client.delete_client(inbound_id=2, uuid="trojan-secret-uuid")
        )
        self.assertEqual(self.session.request.call_count, 2)
        self.assertTrue(
            self.session.request.call_args_list[1]
            .kwargs["url"]
            .endswith("/panel/api/clients/del/2_trojan_user")
        )

    def test_remove_inbound_clients_uses_bulk_del_and_skips_unmanaged(self):
        self.session.request.side_effect = [
            _json_response(
                200,
                {
                    "success": True,
                    "obj": {
                        "id": 4,
                        "settings": {
                            "clients": [
                                {"email": "standalone", "password": "pw1"},
                                {"email": "4_acc1", "password": "pw2"},
                                {"email": "4_acc2", "id": "id3"},
                            ]
                        },
                    },
                },
            ),
            _json_response(
                200, {"success": True, "obj": {"deleted": 2, "skipped": []}}
            ),
        ]

        with self.assertLogs("uvicorn.default", "INFO") as logs:
            self.assertTrue(self.client.remove_inbound_clients(4))
        self.assertIn("3 client(s) in inbound 4", logs.output[0])
        for private in ("pw1", "pw2", "id3", "4_acc1", "4_acc2", "standalone"):
            self.assertNotIn(private, "".join(logs.output))
        bulk_call = self.session.request.call_args_list[1].kwargs
        self.assertTrue(bulk_call["url"].endswith("/panel/api/clients/bulkDel"))
        self.assertEqual(
            bulk_call["json"],
            {"emails": ["4_acc1", "4_acc2"], "keepTraffic": False},
        )

    def test_post_403_refreshes_csrf_token_on_same_session_and_retries_once(self):
        self.session.get.side_effect = [
            _json_response(200, {"success": True, "obj": "rotated-csrf-999"})
        ]
        self.session.request.side_effect = [
            _json_response(403, None, text=""),
            _json_response(200, {"success": True, "msg": "Client added"}),
        ]

        ok = self.client.add_client(inbound_id=1, email="1_cyhkoq", uuid="u-cyhkoq")
        self.assertTrue(ok)
        self.assertEqual(self.client._csrf_token, "rotated-csrf-999")
        self.assertEqual(self.session.request.call_count, 2)
        retry_headers = self.session.request.call_args_list[1].kwargs["headers"]
        self.assertEqual(retry_headers["X-CSRF-Token"], "rotated-csrf-999")


class TestMiddlewareRouterAndAccountJobs(unittest.TestCase):
    def test_router_delete_all_clients_404_when_inbound_missing(self):
        with patch.object(
            middleware_router.inbounds_service, "get_inbound", return_value=None
        ):
            with self.assertRaises(HTTPException) as ctx:
                middleware_router.delete_all_inbound_clients(
                    inbound_id=99, db=MagicMock(), admin=MagicMock()
                )
        self.assertEqual(ctx.exception.status_code, 404)

    def test_sync_new_accounts_caches_host_session_and_batches_bulk_create(self):
        host_obj = _make_db_host()
        inb1 = SimpleNamespace(
            id=10,
            key=1,
            remark="VLESS-1",
            host_id=1,
            enable=True,
            flow=InboundFlow.xtls_rprx_vision,
            protocol="vless",
            host=_make_db_host(),
        )
        inb2 = SimpleNamespace(
            id=11,
            key=2,
            remark="Trojan-2",
            host_id=1,
            enable=True,
            flow=None,
            protocol="trojan",
            host=_make_db_host(),
        )
        active = [
            SimpleNamespace(
                id=1,
                email="acc1",
                uuid="u-1",
                enable=True,
                host_zone_id=1,
                ip_limit=2,
                expired_at=None,
            ),
            SimpleNamespace(
                id=2,
                email="acc2",
                uuid="u-2",
                enable=True,
                host_zone_id=1,
                ip_limit=0,
                expired_at=None,
            ),
        ]

        fake_api = MagicMock()
        fake_api.clients_in.side_effect = [
            [{"email": "1_acc1", "id": "u-1"}],  # inbound 1 already has acc1
            [],  # inbound 2 is brand-new empty inbound
        ]
        fake_api.get_account_email_prefix.side_effect = (
            MHSANAEI.get_account_email_prefix
        )
        fake_api.build_client_entry.side_effect = MHSANAEI.build_client_entry
        fake_xui = SimpleNamespace(api=fake_api, close=MagicMock())

        fake_db_ctx = MagicMock()
        fake_db_ctx.__enter__.return_value = MagicMock()
        fake_db_ctx.__exit__.return_value = False

        with (
            patch.object(account_jobs, "GetDB", return_value=fake_db_ctx),
            patch.object(account_jobs, "get_accounts", return_value=active),
            patch.object(account_jobs, "get_inbounds", return_value=([inb1, inb2], 2)),
            patch.object(account_jobs, "apply_reply", return_value=True),
            patch.object(account_jobs, "get_host", return_value=host_obj),
            patch.object(accounts, "XUI", return_value=fake_xui) as mock_xui_cls,
        ):
            account_jobs.sync_new_accounts()

        # Host was authenticated only ONCE across both inbounds!
        self.assertEqual(mock_xui_cls.call_count, 1)
        self.assertEqual(fake_api.bulk_add_clients.call_count, 2)

        inb1_batch = fake_api.bulk_add_clients.call_args_list[0].args[0]
        self.assertEqual(len(inb1_batch), 1)
        self.assertEqual(inb1_batch[0]["client"]["email"], "1_acc2")
        self.assertEqual(inb1_batch[0]["client"]["flow"], "xtls-rprx-vision")

        inb2_batch = fake_api.bulk_add_clients.call_args_list[1].args[0]
        self.assertEqual(len(inb2_batch), 2)
        self.assertEqual(inb2_batch[0]["client"]["password"], "u-1")
        self.assertNotIn("flow", inb2_batch[0]["client"])

    def test_clean_up_inbounds_uses_bulk_enable_disable_and_delete(self):
        host_obj = _make_db_host()
        inb = SimpleNamespace(
            id=10,
            key=3,
            remark="Trojan-3",
            host_id=1,
            enable=True,
            flow=None,
            flow_pending=None,
            settings=None,
            protocol="trojan",
            host=_make_db_host(),
        )

        fake_api = MagicMock()
        fake_api.clients_in.return_value = [
            {"email": "3_to_disable", "password": "u-1", "enable": True},
            {"email": "3_to_enable", "password": "u-2", "enable": False},
            {"email": "3_wrong_zone", "password": "u-3", "enable": True},
            {"email": "3_deleted_acc", "password": "u-4", "enable": True},
            {"email": "unmanaged", "password": "u-5", "enable": True},
        ]
        fake_api.extract_client_uuid.side_effect = MHSANAEI.extract_client_uuid
        fake_api.get_account_real_email.side_effect = MHSANAEI.get_account_real_email
        fake_api.bulk_disable_clients.return_value = True
        fake_api.bulk_enable_clients.return_value = True
        fake_api.bulk_delete_clients.return_value = True
        fake_xui = SimpleNamespace(api=fake_api, close=MagicMock())

        db_accounts = {
            ("u-1", "to_disable"): SimpleNamespace(id=1, enable=False, host_zone_id=1),
            ("u-2", "to_enable"): SimpleNamespace(id=2, enable=True, host_zone_id=1),
            ("u-3", "wrong_zone"): SimpleNamespace(enable=False, host_zone_id=2),
        }

        def _lookup_acc(db, uuid, email):
            return db_accounts.get((uuid, email))

        fake_db_ctx = MagicMock()
        fake_db_ctx.__enter__.return_value = MagicMock()
        fake_db_ctx.__exit__.return_value = False

        with (
            patch.object(account_jobs, "GetDB", return_value=fake_db_ctx),
            patch.object(account_jobs, "get_inbounds", return_value=([inb], 1)),
            patch.object(account_jobs, "apply_reply", return_value=True),
            patch.object(account_jobs, "get_host", return_value=host_obj),
            patch.object(accounts, "XUI", return_value=fake_xui),
            patch.object(
                account_jobs, "get_account_by_uuid_and_email", side_effect=_lookup_acc
            ),
        ):
            account_jobs.clean_up_inbounds()

        fake_api.bulk_disable_clients.assert_called_once_with(["3_to_disable"])
        fake_api.bulk_enable_clients.assert_called_once_with(["3_to_enable"])
        fake_api.bulk_delete_clients.assert_called_once_with(
            ["3_wrong_zone", "3_deleted_acc"], keep_traffic=False
        )

    def test_get_account_real_email_preserves_underscores_and_rejects_non_numeric_prefix(
        self,
    ):
        self.assertEqual(
            MHSANAEI.get_account_real_email("12_qa_active_normal@elora.local"),
            "qa_active_normal@elora.local",
        )
        self.assertEqual(
            MHSANAEI.get_account_real_email("5_test_trial_user"),
            "test_trial_user",
        )
        self.assertIsNone(MHSANAEI.get_account_real_email("manual_admin_client"))
        self.assertIsNone(MHSANAEI.get_account_real_email("standalone"))
        self.assertIsNone(MHSANAEI.get_account_real_email(""))

    def test_get_xui_for_host_passes_the_stored_password(self):
        with patch.object(accounts, "XUI") as mock_xui_cls:
            account_jobs._get_xui_for_host(MagicMock(), 1, {}, _make_db_host())
        self.assertEqual(mock_xui_cls.call_args.kwargs["host"].password, "secret")

    def test_a_token_that_cannot_be_sent_is_not_logged(self):
        host = _make_db_host(username="bearer", password="t0ken\nrest")
        cache = {}
        with self.assertLogs("uvicorn.default", "ERROR") as logs:
            self.assertIsNone(
                account_jobs._get_xui_for_host(MagicMock(), 1, cache, host)
            )
        self.assertEqual(cache, {1: None})
        self.assertIn("host DE-1: InvalidHeader", logs.output[0])
        self.assertNotIn("t0ken", "".join(logs.output))

    def test_other_connection_errors_keep_their_message(self):
        with (
            patch.object(
                accounts,
                "XUI",
                side_effect=XUIAuthenticationError("Our words", "path"),
            ),
            self.assertLogs("uvicorn.default", "ERROR") as logs,
        ):
            account_jobs._get_xui_for_host(MagicMock(), 1, {}, _make_db_host())
        self.assertIn("host DE-1: Our words", logs.output[0])

    def test_router_delete_all_clients_success_and_failure(self):
        fake_inbound = SimpleNamespace(id=5, key=7, host_id=1, remark="r", paused=False)
        fake_host = _make_db_host()
        fake_api = MagicMock()
        fake_api.remove_inbound_clients.return_value = True
        fake_xui = MagicMock()
        fake_xui.__enter__.return_value = SimpleNamespace(api=fake_api)
        fake_xui.__exit__.return_value = False

        with (
            patch.object(
                middleware_router.inbounds_service,
                "get_inbound",
                return_value=fake_inbound,
            ),
            patch.object(middleware_router.service, "get_host", return_value=fake_host),
            patch.object(accounts, "XUI", return_value=fake_xui),
            patch.object(middleware_router, "record_now"),
        ):
            ok_res = middleware_router.delete_all_inbound_clients(
                inbound_id=5, db=MagicMock(), admin=MagicMock()
            )
            self.assertEqual(ok_res["result"], "SUCCESS")

            fake_api.remove_inbound_clients.return_value = False
            err_res = middleware_router.delete_all_inbound_clients(
                inbound_id=5, db=MagicMock(), admin=MagicMock()
            )
            self.assertEqual(err_res["result"], "ERROR")
            self.assertEqual(err_res["error_type"], "XUIDeleteError")

            for error, message in (
                (requests.ConnectionError("planted reply"), "ConnectionError"),
                (XUIAuthenticationError("Our own words", "path"), "Our own words"),
            ):
                fake_api.remove_inbound_clients.side_effect = error
                with self.assertLogs("uvicorn.default", "ERROR") as logs:
                    err_res = middleware_router.delete_all_inbound_clients(
                        inbound_id=5, db=MagicMock(), admin=MagicMock()
                    )
                self.assertEqual(err_res["error_type"], type(error).__name__)
                self.assertEqual(err_res["message"], message)
                self.assertIn(message, logs.output[0])
                self.assertNotIn("planted", logs.output[0])


if __name__ == "__main__":
    unittest.main()

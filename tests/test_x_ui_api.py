import json
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from src.hosts.schemas import HostResponse, HostType
from src.inbounds.schemas import InboundFlow, InboundType
from src.jobs import account_jobs
from src.middleware import router as middleware_router
from src.middleware.x_ui import MHSANAEI, XUI, XUIAuthenticationError


def _make_host_response(**overrides) -> HostResponse:
    now = datetime(2026, 12, 6, 10, 0, 0)
    data = {
        "id": 1,
        "host_zone_id": 1,
        "host_zone": {
            "id": 1,
            "name": "Zone-DE",
            "description": "Germany",
            "max_account": 100,
            "enable": True,
            "created_at": now,
            "modified_at": now,
        },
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
        "created_at": now,
        "modified_at": now,
    }
    data.update(overrides)
    return HostResponse(**data)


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
    @patch("src.middleware.x_ui.requests.Session")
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

        host = _make_host_response(api_path="/KJa8N6aEWlUSrsuCOs/panel/api/")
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

    @patch("src.middleware.x_ui.requests.Session")
    def test_login_failure_http_400_raises_auth_error(self, mock_session_cls):
        session = MagicMock()
        mock_session_cls.return_value = session
        session.get.return_value = _json_response(200, {"success": True, "obj": "t1"})
        session.post.return_value = _json_response(
            400, {"success": False, "msg": "Wrong username or password"}
        )

        with self.assertRaises(XUIAuthenticationError) as ctx:
            MHSANAEI(host=_make_host_response())
        self.assertIn("Wrong username or password", str(ctx.exception))

    @patch("src.middleware.x_ui.requests.Session")
    def test_login_failure_http_200_success_false_raises_auth_error(
        self, mock_session_cls
    ):
        session = MagicMock()
        mock_session_cls.return_value = session
        session.get.return_value = _json_response(200, {"success": True, "obj": "t1"})
        session.post.return_value = _json_response(
            200, {"success": False, "msg": "Invalid 2FA code"}
        )

        with self.assertRaises(XUIAuthenticationError) as ctx:
            MHSANAEI(host=_make_host_response())
        self.assertIn("Invalid 2FA code", str(ctx.exception))

    @patch("src.middleware.x_ui.requests.Session")
    def test_bearer_token_skips_login_and_csrf_and_verifies_status(
        self, mock_session_cls
    ):
        session = MagicMock()
        mock_session_cls.return_value = session
        session.request.return_value = _json_response(
            200, {"success": True, "msg": "", "obj": {"xray": {"state": "running"}}}
        )

        host = _make_host_response(username="bearer", password="scoped-token-xyz")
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
        host = _make_host_response(type=HostType.x_ui_kafka)
        wrapper = XUI(host=host)
        self.assertIsNotNone(wrapper.api)


class TestMHSANAEIEndpoints(unittest.TestCase):
    def setUp(self):
        patcher = patch("src.middleware.x_ui.requests.Session")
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
        self.client = MHSANAEI(host=_make_host_response())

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

        self.assertTrue(self.client.remove_inbound_clients(4))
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
    def test_router_test_connection_returns_error_on_auth_failure(self):
        fake_host = _make_host_response()
        with (
            patch.object(middleware_router.service, "get_host", return_value=fake_host),
            patch.object(
                middleware_router,
                "XUI",
                side_effect=XUIAuthenticationError("Wrong username or password"),
            ),
        ):
            res = middleware_router.test_host_connection(
                host_id=1, db=MagicMock(), admin=MagicMock()
            )
        self.assertEqual(res["result"], "ERROR")
        self.assertEqual(res["error_type"], "XUIAuthenticationError")
        self.assertIn("Wrong username or password", res["message"])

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
        host_obj = _make_host_response()
        inb1 = SimpleNamespace(
            id=10,
            key=1,
            remark="VLESS-1",
            host_id=1,
            enable=True,
            flow=InboundFlow.xtls_rprx_vision,
            type=InboundType.VLESS,
            host=SimpleNamespace(id=1, name="DE-1", enable=True, host_zone_id=1),
        )
        inb2 = SimpleNamespace(
            id=11,
            key=2,
            remark="Trojan-2",
            host_id=1,
            enable=True,
            flow=None,
            type=InboundType.Trojan,
            host=SimpleNamespace(id=1, name="DE-1", enable=True, host_zone_id=1),
        )
        accounts = [
            SimpleNamespace(
                email="acc1",
                uuid="u-1",
                enable=True,
                host_zone_id=1,
                ip_limit=2,
                expired_at=None,
            ),
            SimpleNamespace(
                email="acc2",
                uuid="u-2",
                enable=True,
                host_zone_id=1,
                ip_limit=0,
                expired_at=None,
            ),
        ]

        fake_api = MagicMock()
        fake_api.get_inbound_clients.side_effect = [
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
            patch.object(account_jobs, "get_accounts", return_value=accounts),
            patch.object(account_jobs, "get_inbounds", return_value=([inb1, inb2], 2)),
            patch.object(account_jobs, "get_host", return_value=host_obj),
            patch.object(account_jobs.HostResponse, "from_orm", return_value=host_obj),
            patch.object(account_jobs, "XUI", return_value=fake_xui) as mock_xui_cls,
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
        host_obj = _make_host_response()
        inb = SimpleNamespace(
            id=10,
            key=3,
            remark="Trojan-3",
            host_id=1,
            enable=True,
            flow=None,
            type=InboundType.Trojan,
            host=SimpleNamespace(id=1, name="DE-1", enable=True, host_zone_id=1),
        )

        fake_api = MagicMock()
        fake_api.get_inbound_clients.return_value = [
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
            ("u-1", "to_disable"): SimpleNamespace(enable=False, host_zone_id=1),
            ("u-2", "to_enable"): SimpleNamespace(enable=True, host_zone_id=1),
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
            patch.object(account_jobs, "get_host", return_value=host_obj),
            patch.object(account_jobs.HostResponse, "from_orm", return_value=host_obj),
            patch.object(account_jobs, "XUI", return_value=fake_xui),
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

    def test_router_delete_all_clients_success_and_failure(self):
        fake_inbound = SimpleNamespace(id=5, key=7, host_id=1, remark="r")
        fake_host = _make_host_response()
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
            patch.object(
                middleware_router.HostResponse, "from_orm", return_value=fake_host
            ),
            patch.object(middleware_router, "XUI", return_value=fake_xui),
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


if __name__ == "__main__":
    unittest.main()

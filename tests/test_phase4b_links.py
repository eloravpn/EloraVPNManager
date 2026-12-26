"""Phase 4B (S-09): a customer replaces the subscription link, the usage stays."""

import unittest
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from src import config
from src.accounts import service as account_service
from src.accounts.models import Account
from src.jobs import account_jobs
from src.middleware.x_ui import MHSANAEI
from src.telegram.user import messages
from tests.test_phase3_screens import OTHER, ScreensCase

OLD = "11111111-1111-4111-8111-111111111111"
NEW = "22222222-2222-4222-8222-222222222222"


def run_cleanup(clients, accounts_by_email, zone=1, uuid_match=(), update_ok=True):
    """Run the cleanup over one inbound; returns the fake x-ui api."""
    inbound = SimpleNamespace(
        id=10,
        key=3,
        remark="r",
        host_id=1,
        enable=True,
        flow=None,
        flow_pending=None,
        settings=None,
        protocol="trojan",
        host=SimpleNamespace(id=1, name="DE", enable=True, host_zone_id=zone),
    )
    api = MagicMock()
    api.clients_in.return_value = clients
    api.extract_client_uuid.side_effect = MHSANAEI.extract_client_uuid
    api.get_account_real_email.side_effect = MHSANAEI.get_account_real_email
    api.update_client.return_value = update_ok
    api.bulk_delete_clients.return_value = True
    api.bulk_disable_clients.return_value = True
    api.bulk_enable_clients.return_value = True
    ctx = MagicMock()
    ctx.__enter__.return_value = MagicMock()
    ctx.__exit__.return_value = False
    exact = {(u, e): a for (u, e), a in uuid_match}
    with (
        patch.object(account_jobs, "GetDB", return_value=ctx),
        patch.object(account_jobs, "get_inbounds", return_value=([inbound], 1)),
        patch.object(account_jobs, "apply_reply", return_value=True),
        patch.object(
            account_jobs,
            "_get_xui_for_host",
            return_value=SimpleNamespace(api=api, close=MagicMock()),
        ),
        patch.object(
            account_jobs,
            "get_account_by_uuid_and_email",
            side_effect=lambda db, uuid, email: exact.get((uuid, email)),
        ),
        patch.object(
            account_jobs,
            "get_account_by_email",
            side_effect=lambda db, email: accounts_by_email.get(email),
        ),
    ):
        account_jobs.clean_up_inbounds()
    return api


def acc(uuid_=NEW, enable=True, zone=1, ip_limit=2):
    return SimpleNamespace(
        id=5, uuid=uuid_, enable=enable, host_zone_id=zone, ip_limit=ip_limit
    )


class CleanupReplacedLinkTest(unittest.TestCase):
    def test_a_changed_uuid_is_updated_and_never_deleted(self):
        api = run_cleanup(
            [{"email": "3_bob", "password": OLD, "enable": True}], {"bob": acc()}
        )
        api.update_client.assert_called_once_with(
            inbound_id=3,
            email="3_bob",
            uuid=NEW,
            enable=True,
            ip_limit=2,
            flow=None,
            protocol="trojan",
        )
        api.bulk_delete_clients.assert_not_called()

    def test_a_disabled_service_stays_disabled(self):
        api = run_cleanup(
            [{"email": "3_bob", "password": OLD, "enable": True}],
            {"bob": acc(enable=False)},
        )
        self.assertIs(api.update_client.call_args.kwargs["enable"], False)
        api.bulk_delete_clients.assert_not_called()
        api.bulk_enable_clients.assert_not_called()

    def test_a_failed_update_is_logged_not_deleted_and_tried_again(self):
        clients = [{"email": "3_bob", "password": OLD, "enable": True}]
        for _ in range(2):  # the next run asks again
            with patch.object(account_jobs.logger, "error") as error:
                api = run_cleanup(clients, {"bob": acc()}, update_ok=False)
            api.update_client.assert_called_once()
            api.bulk_delete_clients.assert_not_called()
            self.assertEqual(error.call_count, 1)
            self.assertNotIn(OLD, str(error.call_args))
            self.assertNotIn(NEW, str(error.call_args))

    def test_an_unknown_email_is_still_deleted(self):
        api = run_cleanup([{"email": "3_gone", "password": OLD}], {})
        api.update_client.assert_not_called()
        api.bulk_delete_clients.assert_called_once_with(["3_gone"], keep_traffic=False)

    def test_a_wrong_zone_is_still_deleted(self):
        api = run_cleanup(
            [{"email": "3_bob", "password": OLD}], {"bob": acc(zone=2)}, zone=1
        )
        api.update_client.assert_not_called()
        api.bulk_delete_clients.assert_called_once_with(["3_bob"], keep_traffic=False)

    def test_no_readable_credential_behaves_as_today(self):
        for client in (
            {"email": "3_bob", "enable": True},
            {"email": "3_bob", "password": "", "enable": True},
            {"email": "3_bob", "password": "****", "enable": True},
            {"email": "3_bob", "password": "not-a-uuid", "enable": True},
        ):
            with self.subTest(client=client):
                api = run_cleanup([client], {"bob": acc()})
                api.update_client.assert_not_called()
                api.bulk_delete_clients.assert_called_once()

    def test_a_matching_client_is_not_touched(self):
        a = acc(uuid_=OLD)
        api = run_cleanup(
            [{"email": "3_bob", "password": OLD, "enable": True}],
            {"bob": a},
            uuid_match=[((OLD, "bob"), a)],
        )
        api.update_client.assert_not_called()
        api.bulk_delete_clients.assert_not_called()

    def test_each_protocol_credential_key_is_read(self):
        for key in ("id", "password"):
            with self.subTest(key=key):
                api = run_cleanup([{"email": "3_bob", key: OLD}], {"bob": acc()})
                api.update_client.assert_called_once()


class ReplaceServiceTest(ScreensCase):
    def test_replaces_once_and_keeps_usage(self):
        a = self.account(used_traffic=5000)
        old = a.uuid
        before = a.modified_at
        new = account_service.replace_account_uuid(self.db, a.id, old[:8])
        self.assertIsNotNone(new)
        self.assertNotEqual(new, old)
        self.assertIsNone(account_service.replace_account_uuid(self.db, a.id, old[:8]))
        self.db.expire_all()
        row = self.db.get(Account, a.id)
        self.assertEqual(row.uuid, new)
        self.assertEqual(row.used_traffic, 5000)
        self.assertIsNotNone(row.modified_at)

    def test_disabled_and_short_or_wildcard_prefix_change_nothing(self):
        a = self.account(enable=False)
        old = a.uuid
        self.assertIsNone(account_service.replace_account_uuid(self.db, a.id, old[:8]))
        b = self.account()
        for bad in ("", "abc", "%" * 8, "_" * 8):
            self.assertIsNone(account_service.replace_account_uuid(self.db, b.id, bad))


class ReplaceLinkBotTest(ScreensCase):
    def setUp(self):
        super().setUp()
        patcher = patch.object(config, "SUBSCRIPTION_BASE_URL", "https://s.example/sub")
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(self.user.qrcode, "make")
        self.make = patcher.start()
        self.addCleanup(patcher.stop)

    def uuid_of(self, a):
        self.db.expire_all()
        return self.db.get(Account, a.id).uuid

    def keyboard_data(self):
        markup = self.bot.edit_message_text.call_args.kwargs["reply_markup"]
        return [b.callback_data for row in markup.keyboard for b in row]

    def test_the_button_shows_only_for_an_enabled_service(self):
        on = self.account()
        self.press(f"account_detail:{on.id}")
        self.assertIn(f"replace_link:{on.id}", self.keyboard_data())
        off = self.account(enable=False)
        self.press(f"account_detail:{off.id}")
        self.assertNotIn(f"replace_link:{off.id}", self.keyboard_data())

    def test_the_confirmation_changes_nothing_and_fits_the_limit(self):
        a = self.account()
        old = a.uuid
        self.press(f"replace_link:{a.id}")
        self.assertEqual(self.uuid_of(a), old)
        data = self.keyboard_data()
        self.assertIn(f"replace_link_ok:{a.id}:{old[:8]}", data)
        for item in data:
            self.assertLessEqual(len(item.encode()), 64)
        self.assertLessEqual(len(f"replace_link_ok:{10**18}:{'a' * 8}".encode()), 64)

    def test_replace_sends_the_new_link_and_qr_and_logs_nothing_secret(self):
        a = self.account()
        old = a.uuid
        with (
            patch.object(self.user.logger, "error") as error,
            patch.object(self.user.logger, "info") as info,
        ):
            self.press(f"replace_link_ok:{a.id}:{old[:8]}")
        new = self.uuid_of(a)
        self.assertNotEqual(new, old)
        text = self.bot.edit_message_text.call_args.kwargs["text"]
        self.assertIn(f"https://s.example/sub/{new}", text)
        self.assertNotIn(old, text)
        self.make.assert_called_once_with(f"https://s.example/sub/{new}")
        self.bot.send_photo.assert_called_once()
        for log in (error, info):
            for call in log.call_args_list:
                self.assertNotIn(new, str(call))
                self.assertNotIn(old, str(call))

    def test_a_double_tap_replaces_once(self):
        a = self.account()
        old = a.uuid
        self.press(f"replace_link_ok:{a.id}:{old[:8]}")
        first = self.uuid_of(a)
        self.press(f"replace_link_ok:{a.id}:{old[:8]}")
        self.assertEqual(self.uuid_of(a), first)
        self.assertEqual(self.bot.send_photo.call_count, 1)
        self.assertEqual(self.toasts()[-1], messages.REPLACE_LINK_GONE)

    def test_another_customers_service_is_refused(self):
        a = self.account(user_id=2)
        old = a.uuid
        self.press(f"replace_link:{a.id}")
        self.press(f"replace_link_ok:{a.id}:{old[:8]}")
        self.assertEqual(self.uuid_of(a), old)
        self.bot.send_photo.assert_not_called()

    def test_a_disabled_service_is_refused(self):
        a = self.account(enable=False)
        old = a.uuid
        self.press(f"replace_link_ok:{a.id}:{old[:8]}")
        self.assertEqual(self.uuid_of(a), old)

    def test_forged_buttons_change_nothing(self):
        a = self.account()
        old = a.uuid
        for data in (
            f"replace_link_ok:{a.id}",
            f"replace_link_ok:{a.id}:zz",
            f"replace_link_ok:{a.id}:%%%%%%%%",
            f"replace_link_ok:{a.id}:{old[:8]}:x",
            "replace_link_ok:../1:" + old[:8],
        ):
            self.press(data)
        self.assertEqual(self.uuid_of(a), old)

    def test_a_stale_confirmation_after_another_change_is_refused(self):
        a = self.account()
        old = a.uuid
        a.uuid = str(uuid.uuid4())
        self.db.commit()
        changed = a.uuid
        self.press(f"replace_link_ok:{a.id}:{old[:8]}")
        self.assertEqual(self.uuid_of(a), changed)


if __name__ == "__main__":
    unittest.main()

"""What the panel's own actions leave in the activity log."""

import asyncio
import os
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from sqlalchemy.orm import sessionmaker

import src.activity.service as activity
import src.middleware.router as middleware
from src.accounts import service as accounts
from src.accounts.models import Account
from src.accounts.router import router as account_router
from src.activity.actor import Actor, acting
from src.activity.models import ActivityLog
from src.admins import service as admins
from src.admins.schemas import Admin
from src.admins.throttle import Throttle
from src.auto_message.models import AutoMessage
from src.auto_message.router import auto_message_router
from src.auto_message.schemas import DEFAULTS, AutoMessageKind
from src.campaign.router import campaign_router
from src.discount import service as discounts
from src.discount.router import discount_router
from src.hosts.models import Host, HostZone
from src.hosts.router import host_router, host_zone_router
from src.inbounds import accounts as server_accounts
from src.inbounds.models import Inbound, InboundConfig, InboundLink
from src.inbounds.router import router as inbound_router
from src.notification.models import Notification
from src.notification.router import notification_router
from src.notification.schemas import NotificationStatus, NotificationType
from src.users.router import router as user_router
from tests.admin_db import ADMIN_TABLES, PASSWORD, make_admin
from tests.asgi import make_app, request
from tests.discount_db import DiscountTestCase, make_engine

BOSS = Actor("admin", "boss")
UUID = "11111111-1111-4111-8111-111111111111"


class PanelCase(DiscountTestCase):
    router = None

    def setUp(self):
        self.engine = make_engine(
            [
                *ADMIN_TABLES,
                Host.__table__,
                Inbound.__table__,
                InboundConfig.__table__,
                InboundLink.__table__,
            ]
        )
        # as in production: src/database.py
        self.db = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False
        )()
        self.db.add(HostZone(id=1, name="z", description="d", max_account=5))
        self.db.commit()
        self.db.info["actor"] = BOSS  # what Admin.get_current does
        self._seq = 0

        @contextmanager
        def own_session():
            with sessionmaker(bind=self.engine)() as db:
                yield db

        patcher = patch.object(activity, "GetDB", own_session)
        patcher.start()
        self.addCleanup(patcher.stop)

    def call(self, method, path, body=None, params=None, status=200):
        app = make_app(self.router, self.db)
        code, data = request(app, method, "/api" + path, params=params, body=body)
        self.assertEqual(code, status, data)
        return data

    def rows(self, *actions):
        self.db.rollback()  # what was not committed does not count
        rows = self.db.query(ActivityLog).order_by(ActivityLog.id).all()
        self.assertEqual([row.action for row in rows], list(actions))
        for row in rows:
            self.assertEqual((row.actor_type, row.actor_name), BOSS)
        return rows

    def text(self):
        return " ".join(
            f"{row.summary} {row.details} {row.search_text}"
            for row in self.db.query(ActivityLog)
        )

    def user(self, **fields):
        user = self.make_user()
        for name, value in dict(first_name="Ali", **fields).items():
            setattr(user, name, value)
        self.db.commit()
        return user

    def account(self, user, **fields):
        self._seq += 1
        values = dict(
            user_id=user.id,
            host_zone_id=1,
            uuid=UUID[:-1] + str(self._seq),
            email=f"acc{self._seq}",
            enable=True,
            data_limit=100 * 1024**3,
            used_traffic=0,
            ip_limit=0,
            expired_at=datetime.utcnow() + timedelta(days=3),
            started_at=datetime.utcnow(),
            service_title="Gold",
            user_title="mine",
        )
        account = Account(**{**values, **fields})
        self.db.add(account)
        self.db.commit()
        return account


class CustomersTest(PanelCase):
    router = user_router

    def body(self, **fields):
        return dict(username="newone", first_name="Sara", **fields)

    def test_new(self):
        inviter = self.user()
        user = self.call(
            "POST", "/users/", self.body(password="p4ssw0rd", referral_user_id=1)
        )
        (row,) = self.rows("customer.registered")
        self.assertEqual((row.user_id, row.user_name), (user["id"], "Sara"))
        self.assertEqual(row.details, {"inviter_id": inviter.id})
        self.assertNotIn("p4ssw0rd", self.text())

    def test_edit_and_ban(self):
        user = self.user()
        path = f"/users/{user.id}"
        same = dict(
            id=user.id,
            username=user.username,
            first_name="Ali",
            telegram_chat_id=user.telegram_chat_id,
        )
        self.call("PUT", path, same)
        self.rows()  # nothing changed
        self.call("PUT", path, dict(same, banned=True))
        self.call("PUT", path, dict(same, phone_number="0912", first_name="Reza"))
        banned, unbanned, edited = self.rows(
            "customer.banned", "customer.unbanned", "customer.edited"
        )
        self.assertEqual({r.user_id for r in (banned, edited, unbanned)}, {user.id})
        self.assertIsNone(banned.details)
        self.assertEqual(
            edited.details,
            {
                "changed": {"first_name": ["Ali", "Reza"]},
                "also_changed": ["phone_number"],
            },
        )
        self.assertNotIn("0912", self.text())

    def test_delete(self):
        user = self.user()
        self.call("DELETE", f"/users/{user.id}")
        (row,) = self.rows("customer.deleted")
        self.assertEqual((row.user_id, row.user_name), (user.id, "Ali"))


class AccountsTest(PanelCase):
    router = account_router

    def body(self, account, **fields):
        names = (
            "id user_id host_zone_id uuid data_limit email user_title ip_limit "
            "enable started_at expired_at service_title"
        ).split()
        values = {name: getattr(account, name) for name in names}
        for name in ("started_at", "expired_at"):
            values[name] = values[name].isoformat()
        return dict(values, **fields)

    def test_edit(self):
        account = self.account(self.user())
        path = f"/accounts/{account.id}"
        # an empty service_title keeps the old one
        self.call("PUT", path, self.body(account, service_title=None))
        self.rows()
        self.call("PUT", path, self.body(account, enable=False))
        self.call(
            "PUT",
            path,
            self.body(account, enable=True, ip_limit=3, uuid=UUID, user_title="secret"),
        )
        disabled, enabled, edited = self.rows(
            "account.disabled", "account.enabled", "account.edited"
        )
        for row in (disabled, enabled, edited):
            self.assertEqual((row.user_id, row.account_id), (1, account.id))
        self.assertEqual(edited.details["changed"], {"ip_limit": [0, 3]})
        self.assertEqual(sorted(edited.details["also_changed"]), ["user_title", "uuid"])
        self.assertNotIn(UUID[:8], self.text())
        self.assertNotIn("secret", self.text())

    def test_bulk_extend_leaves_a_skipped_account_out(self):
        user = self.user()
        first, bad, last = (self.account(user) for _ in range(3))
        bad.email = ""  # refused by AccountModify
        self.db.commit()
        self.call("PUT", "/accounts/bulk_extend", params={"extend_day": 2})
        rows = self.rows("account.extended", "account.extended")
        self.assertEqual({r.account_id for r in rows}, {first.id, last.id})
        for row in rows:
            self.assertEqual(list(row.details["changed"]), ["expired_at"])

    def test_reset_traffic(self):
        account = self.account(self.user(), used_traffic=7)
        self.call("POST", f"/accounts/{account.id}/reset_traffic")
        (row,) = self.rows("account.traffic_reset")
        self.assertEqual((row.user_id, row.account_id), (1, account.id))
        self.assertEqual(row.details, {"used_traffic": 7})

    def test_rename_without_the_name(self):
        account = self.account(self.user())
        accounts.update_account_user_title(self.db, account, "my private name")
        (row,) = self.rows("account.renamed")
        self.assertEqual((row.user_id, row.account_id), (1, account.id))
        self.assertNotIn("private", self.text())

    def test_replace_link(self):
        account = self.account(self.user())
        self.assertIsNone(accounts.replace_account_uuid(self.db, account.id, "x" * 8))
        self.rows()
        new = accounts.replace_account_uuid(self.db, account.id, UUID[:8])
        (row,) = self.rows("account.link_replaced")
        self.assertEqual((row.user_id, row.account_id), (1, account.id))
        for secret in (new, new[:8], UUID[:8]):
            self.assertNotIn(secret, self.text())


class DiscountsTest(PanelCase):
    router = discount_router

    def test_life_of_an_offer(self):
        service = self.make_service()
        self.db.commit()
        body = dict(
            name="Winter",
            kind="shared",
            discount_type="percent",
            discount_value=20,
            code="WINTER20",
        )
        offer_id = self.call("POST", "/discounts/", body)["id"]
        path = f"/discounts/{offer_id}"
        self.call("PUT", path, body)  # nothing changed
        self.call(
            "PUT",
            path,
            dict(body, discount_value=30, all_services=False, service_ids=[service.id]),
        )
        self.call("POST", path + "/pause")
        self.call("POST", path + "/pause")  # already paused
        self.call("POST", path + "/resume")
        self.call("DELETE", path)
        rows = self.rows(
            "discount.created",
            "discount.edited",
            "discount.paused",
            "discount.resumed",
            "discount.deleted",
        )
        for row in rows:
            self.assertIn("Winter", row.summary)
            self.assertEqual(row.details["offer_id"], offer_id)
        self.assertEqual(
            rows[1].details["changed"],
            {
                "discount_value": [20, 30],
                "all_services": [True, False],
                "service_ids": [[], [service.id]],
            },
        )

    def saved(self):
        user = self.user()
        offer = self.make_offer(name="Winter")
        self.make_code(offer, "WINTER20")
        self.db.commit()
        return user

    def test_customer_saves_a_code(self):
        user = self.saved()
        discounts.save_code(self.db, user, "WINTER20")
        (row,) = self.rows("discount.code_saved")
        self.assertEqual(row.user_id, user.id)
        self.assertIn("Winter", row.summary)

    def test_two_messages_save_at_once(self):
        user = self.saved()
        # the other message inserted its row after this one looked
        discounts.save_code(self.db, user, "WINTER20")
        self.db.query(ActivityLog).delete()
        self.db.commit()
        self.db.expunge_all()
        user = self.db.merge(user)
        get = self.db.get

        def blind(model, key, **options):
            if model is discounts.DiscountSavedCode:
                return None
            return get(model, key, **options)

        with patch.object(self.db, "get", blind):
            discounts.save_code(self.db, user, "WINTER20")
        self.rows("discount.code_saved")


class MessagesTest(PanelCase):
    router = campaign_router

    def test_campaign(self):
        self.user(), self.user()
        body = dict(name="Sale", segment="all", message="hello there")
        campaign = self.call("POST", "/campaigns/", body)
        path = f"/campaigns/{campaign['id']}/cancel"
        self.call("POST", path)
        self.call("POST", path)  # nothing left to cancel
        created, canceled = self.rows("campaign.created", "campaign.canceled")
        self.assertEqual(
            created.details, {"campaign_id": campaign["id"], "recipients": 2}
        )
        self.assertEqual(
            canceled.details, {"campaign_id": campaign["id"], "messages": 2}
        )
        self.assertNotIn("hello", self.text())

    def test_auto_message(self):
        self.router = auto_message_router
        kind = AutoMessageKind.win_back
        self.db.add(AutoMessage(kind=kind, enabled=False, **DEFAULTS[kind]))
        self.db.commit()
        body = dict(DEFAULTS[kind], enabled=False)
        self.call("PUT", "/auto-messages/win_back", body)
        self.rows()
        self.call(
            "PUT",
            "/auto-messages/win_back",
            dict(body, days=40, message=body["message"] + "bye"),
        )
        (row,) = self.rows("auto_message.edited")
        self.assertEqual(
            row.details,
            {
                "kind": "win_back",
                "changed": {"days": [30, 40]},
                "also_changed": ["message"],
            },
        )
        self.assertNotIn("bye", self.text())


class NotificationsTest(PanelCase):
    router = notification_router

    def test_life_of_a_notification(self):
        user = self.user()
        body = dict(user_id=user.id, level=0, message="private", type="general")
        saved = self.call("POST", "/notifications/", body)
        path = f"/notifications/{saved['id']}"
        self.call("PUT", path, dict(body, id=saved["id"]))  # nothing changed
        self.call("PUT", path, dict(body, id=saved["id"], approve=True, message="b"))
        self.call("DELETE", path)
        rows = self.rows(
            "notification.created", "notification.edited", "notification.deleted"
        )
        self.assertEqual({row.user_id for row in rows}, {user.id})
        self.assertEqual(
            rows[1].details,
            {
                "notification_id": saved["id"],
                "changed": {"approve": [False, True]},
                "also_changed": ["message"],
            },
        )
        self.assertNotIn("private", self.text())

    def test_bulk_is_one_entry(self):
        users = [self.user().id, self.user().id]
        body = {
            "user_ids": users,
            "notification": dict(user_id=0, level=0, message="m", type="general"),
        }
        self.call("POST", "/notifications/bulk_send", body)
        (row,) = self.rows("notification.created")
        self.assertIsNone(row.user_id)
        self.assertEqual(row.details, {"count": 2})

    def press(self, name, send=None, edit=None):
        """The admin's button under a message that waits for approval."""
        # its decorators need a bot
        bot = MagicMock()
        bot.callback_query_handler = bot.message_handler = lambda **_: lambda f: f
        with patch("src.telegram.bot", bot, create=True):
            import importlib
            import sys

            sys.modules.pop("src.telegram.admin.admin_handlers", None)
            handlers = importlib.import_module("src.telegram.admin.admin_handlers")
        self.addCleanup(sys.modules.pop, handlers.__name__, None)
        bot.send_message.side_effect = send
        bot.edit_message_text.side_effect = edit
        row = Notification(
            user_id=self.user().id,
            level=0,
            message="private",
            type=NotificationType.general,
            status=NotificationStatus.pending,
            approve=False,
        )
        self.db.add(row)
        self.db.commit()

        @contextmanager
        def same_session():
            yield self.db

        # the bot names the admin before the handler runs: src/activity/bot.py
        with patch.object(handlers, "GetDB", same_session), acting(*BOSS):
            getattr(handlers, name)(
                SimpleNamespace(
                    from_user=SimpleNamespace(id=1),
                    data=f"{name}:{row.id}",
                    message=SimpleNamespace(chat=SimpleNamespace(id=1), message_id=1),
                )
            )
        return row

    def test_approve(self):
        notification = self.press("approve_notification")
        (row,) = self.rows("notification.approved")
        self.assertEqual((row.user_id, row.result), (notification.user_id, "ok"))
        self.assertEqual(row.details, {"notification_id": notification.id})

    def test_approve_that_does_not_arrive(self):
        self.press("approve_notification", send=RuntimeError("private"))
        (row,) = self.rows("notification.approved")
        self.assertEqual(row.result, "failed")
        self.assertEqual(row.details["reason"], "RuntimeError")
        self.assertNotIn("private", self.text())

    def test_approve_when_only_the_admin_s_own_message_fails(self):
        notification = self.press("approve_notification", edit=RuntimeError("x"))
        (row,) = self.rows("notification.approved")
        self.assertEqual(row.result, "ok")
        self.assertEqual(notification.status, NotificationStatus.sent)

    def test_decline(self):
        notification = self.press("decline_notification")
        (row,) = self.rows("notification.declined")
        self.assertEqual(row.user_id, notification.user_id)


class ServersTest(PanelCase):
    router = host_router

    HOST = dict(
        host_zone_id=1,
        name="Berlin",
        domain="secret.example",
        port=443,
        username="root-name",
        password="old-password",
        ip="203.0.113.9",
        api_path="/hidden",
        enable=True,
        master=False,
    )
    INBOUND = dict(
        remark="Main",
        host_id=1,
        key=1,
        enable=True,
        flow=None,
    )
    LINK = dict(
        remark="Link",
        inbound_id=1,
        port=443,
        domain="secret.example",
        host="h",
        sni="s",
        address="a",
        path="/hidden",
        pbk="public-key",
        sid="1",
        spx="/",
        enable=True,
        develop=False,
    )

    def no_secrets(self):
        for secret in ("password", "root-name", "secret.example", "203.0", "hidden"):
            text = self.text().replace("also_changed': ['password']", "")
            self.assertNotIn(secret, text)

    def life(self, path, body, change, copy=False, saved=None):
        saved = saved or self.call("POST", path, body)["id"]
        one = f"{path}{saved}"
        self.call("PUT", one, dict(body, id=saved))  # nothing changed
        self.call("PUT", one, dict(body, id=saved, **change))
        if copy:
            self.call("POST", one + "/copy")
        self.call("DELETE", one)
        return saved

    def test_host(self):
        host_id = self.life(
            "/hosts/", self.HOST, dict(password="new-password", port=8443), copy=True
        )
        created, edited, copied, deleted = self.rows(
            "host.created", "host.edited", "host.copied", "host.deleted"
        )
        self.assertEqual(
            edited.details,
            {
                "host_id": host_id,
                "changed": {"port": [443, 8443]},
                "also_changed": ["password"],
            },
        )
        self.assertEqual(copied.details["copy_of"], host_id)
        self.assertIn("Berlin", deleted.summary)
        self.no_secrets()

    def test_zone(self):
        self.router = host_zone_router
        body = dict(name="Europe", description="d", max_account=5, enable=True)
        zone_id = self.life("/host-zones/", body, dict(max_account=9))
        _, edited, _ = self.rows("zone.created", "zone.edited", "zone.deleted")
        self.assertEqual(
            edited.details,
            {"host_zone_id": zone_id, "changed": {"max_account": [5, 9]}},
        )

    def add_host(self):
        self.db.add(Host(id=1, **self.HOST))
        self.db.commit()

    def test_inbound(self):
        self.router = inbound_router
        self.add_host()
        self.db.add(Inbound(id=1, **self.INBOUND))
        self.db.commit()
        with (
            patch.object(server_accounts, "sign_in"),
            patch.object(server_accounts, "delete_accounts"),
        ):
            self.life("/inbounds/", self.INBOUND, dict(remark="Other", key=2), saved=1)
        edited, _ = self.rows("inbound.edited", "inbound.deleted")
        self.assertEqual(edited.details["changed"], {"remark": ["Main", "Other"]})
        self.assertEqual(edited.details["also_changed"], ["key"])
        self.no_secrets()

    def test_inbound_link(self):
        self.router = inbound_router
        self.add_host()
        self.db.add(Inbound(id=1, **self.INBOUND))
        self.db.commit()
        self.life(
            "/inbound-links/",
            self.LINK,
            dict(pbk="other-key", alpns=["h2"], enable=False),
            copy=True,
        )
        _, edited, copied, _ = self.rows(
            "inbound_link.created",
            "inbound_link.edited",
            "inbound_link.copied",
            "inbound_link.deleted",
        )
        self.assertEqual(edited.details["changed"], {"enable": [True, False]})
        self.assertEqual(sorted(edited.details["also_changed"]), ["alpn", "pbk"])
        self.assertIn("copy_of", copied.details)
        self.no_secrets()
        self.assertNotIn("-key", self.text())

    def clients_deleted(self, **remove):
        self.add_host()
        self.db.add(Inbound(id=1, **self.INBOUND))
        self.db.commit()
        self.router = middleware.middleware_router
        xui = MagicMock()
        xui.return_value.__enter__.return_value.api.remove_inbound_clients = MagicMock(
            **remove
        )
        with patch.object(server_accounts, "XUI", xui):
            self.call("POST", "/middleware/inbounds/1/delete-all-clients")
        (row,) = self.rows("inbound.clients_deleted")
        self.assertIn("Main", row.summary)
        self.no_secrets()
        return row

    def test_clients_deleted(self):
        self.assertEqual(self.clients_deleted(return_value=True).result, "ok")

    def test_clients_not_deleted(self):
        self.assertEqual(self.clients_deleted(return_value=False).result, "failed")

    def test_clients_not_deleted_for_an_error(self):
        row = self.clients_deleted(side_effect=RuntimeError("root-name"))
        self.assertEqual(row.result, "failed")
        self.assertEqual(row.details["reason"], "RuntimeError")


class AdminTest(PanelCase):
    def sign_in(self, password=PASSWORD):
        make_admin(self.db, "boss")
        self.db.info.clear()  # nobody is signed in yet
        patcher = patch.object(admins, "throttle", Throttle())
        patcher.start()
        self.addCleanup(patcher.stop)
        return admins.sign_in(self.db, "boss", password, "1.1.1.1")

    def test_sign_in(self):
        self.assertTrue(self.sign_in())
        self.rows("admin.signed_in")
        self.assertNotIn(PASSWORD, self.text())

    def test_failed_sign_in_is_not_recorded(self):
        with self.assertRaises(admins.HTTPException):
            self.sign_in("wrong")
        self.rows()

    def test_sign_in_works_without_the_log(self):
        ActivityLog.__table__.drop(self.engine)
        self.assertTrue(self.sign_in())

    def test_restart(self):
        with patch.dict(os.environ, {"ELORA_CHECK_MODE": "1"}):
            import src

        with patch("os.kill") as kill:
            asyncio.run(src.restart_server(admin=Admin(username="boss")))
        kill.assert_called_once()
        self.rows("system.restarted")


if __name__ == "__main__":
    unittest.main()

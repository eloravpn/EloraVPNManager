import json
import unittest
import uuid
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import requests
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import event
from sqlalchemy.orm import Session

import src.hosts.router as hosts_router
from src.accounts.models import Account, AccountUsedTraffic
from src.admins.schemas import Admin
from src.hosts.models import Host, HostZone
from src.hosts.schemas import (
    HostCheckRequest,
    HostCreate,
    HostModify,
    HostResponse,
)
from src.inbounds import accounts, refresh
from src.inbounds.models import Inbound, InboundLink
from src.inbounds.refresh import apply_list, apply_reply, record_contact, refresh_host
from src.inbounds.schemas import InboundModify, InboundType
from src.inbounds.service import update_inbound
from src.jobs import account_jobs
from src.middleware import router as middleware_router
from src.middleware.x_ui import MHSANAEI, SIGN_IN_MESSAGES, XUIAuthenticationError
from tests.discount_db import make_engine
from tests.test_phase1_jobs_capacity import _Db

OLD = datetime(2026, 1, 1)
NO_ANSWER = "x-ui did not answer."
CHANGES = (
    "bulk_add_clients",
    "bulk_enable_clients",
    "bulk_disable_clients",
    "bulk_delete_clients",
    "update_client",
    "delete_client",
)


def reply(key=1, protocol="vless", clients=(), **changes):
    return {
        "id": key,
        "remark": f"In {key}",
        "protocol": protocol,
        "port": 443,
        "enable": True,
        "settings": {"clients": list(clients), "decryption": "pl4nted"},
        "streamSettings": {
            "network": "tcp",
            "security": "reality",
            "realitySettings": {
                "privateKey": "pl4nted",
                "serverNames": ["s.example.com"],
                "settings": {"publicKey": "public"},
            },
        },
        **changes,
    }


class RefreshCase(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine(
            [
                table.__table__
                for table in (AccountUsedTraffic, Host, Inbound, InboundLink)
            ]
        )
        self.addCleanup(self.engine.dispose)
        self.db = self.session()
        self.db.add(HostZone(id=1, name="zone", description="d", max_account=9))
        self.host = self.add_host(1)
        self.writes = []
        self.fail_for = None  # an inbound id whose UPDATE fails
        event.listen(self.engine, "before_cursor_execute", self.watch)
        self.api = self.fake_api()

    def session(self):
        # as src/database.py makes it
        db = Session(self.engine, autoflush=False, expire_on_commit=False)
        self.addCleanup(db.close)
        return db

    def watch(self, conn, cursor, statement, parameters, context, many):
        if statement.startswith("UPDATE"):
            self.writes.append(statement)
            if self.fail_for and self.fail_for in parameters:
                raise RuntimeError("pl4nted")

    def add_host(self, id_, **values):
        host = Host(
            **{
                "id": id_,
                "host_zone_id": 1,
                "name": f"Host {id_}",
                "domain": f"h{id_}.example.com",
                "ip": f"192.0.2.{id_}",
                "port": 2053,
                "username": "admin",
                "password": "s3cret",
                "api_path": "/p/panel/api",
                "enable": True,
                "master": True,
                "created_at": OLD,
                "modified_at": OLD,
                **values,
            }
        )
        self.db.add(host)
        self.db.commit()
        return host

    def add_inbound(self, key=1, protocol=None, **values):
        inbound = Inbound(
            **{
                "id": key * 1000,
                "host_id": 1,
                "key": key,
                "remark": f"in {key}",
                "enable": True,
                "settings": protocol and {"protocol": protocol, "enable": True},
                "created_at": OLD,
                "modified_at": OLD,
                **values,
            }
        )
        self.db.add(inbound)
        self.db.commit()
        return inbound

    def add_account(self, email="bob", **values):
        account = Account(
            **{
                "email": email,
                "uuid": str(uuid.uuid4()),
                "enable": True,
                "host_zone_id": 1,
                "ip_limit": 1,
                "used_traffic": 0,
                "data_limit": 0,
                **values,
            }
        )
        self.db.add(account)
        self.db.commit()
        return account

    def fake_api(self, **replies):
        """`get` answers by x-ui id, the list is what list_inbounds returns."""
        api = MagicMock()
        self.replies = {}
        api.get_inbound.side_effect = lambda key: self.replies.get(key)
        api.list_inbounds.return_value = None
        api.list_options.return_value = None
        for name in (
            "clients_in",
            "extract_client_uuid",
            "get_account_real_email",
            "get_account_email_prefix",
            "build_client_entry",
        ):
            getattr(api, name).side_effect = getattr(MHSANAEI, name)
        return api

    def saved(self, inbound_id=1000):
        """The row as the database holds it."""
        with Session(self.engine) as db:
            return db.get(Inbound, inbound_id)

    def saved_host(self, host_id=1):
        with Session(self.engine) as db:
            return db.get(Host, host_id)

    def items_after_a_delete(self, inbound_id):
        """x-ui's list; the inbound is deleted as soon as the list is used."""

        engine = self.engine

        class Items(list):
            def __iter__(self):
                with Session(engine) as other:
                    other.query(Inbound).filter(Inbound.id == inbound_id).delete()
                    other.commit()
                return super().__iter__()

        return Items([reply(1), reply(2), reply(3)])

    def run_job(self, job, error=None):
        with (
            patch.object(account_jobs, "GetDB", _Db(self.db)),
            patch.object(
                accounts,
                "XUI",
                side_effect=error,
                return_value=SimpleNamespace(api=self.api),
            ) as self.xui_class,
            self.assertLogs("uvicorn.default", "INFO") as logs,
        ):
            job()
        self.assertNotIn("pl4nted", "".join(logs.output))

    def added(self):
        return [
            (entry["inboundIds"][0], entry["client"]["email"])
            for call in self.api.bulk_add_clients.call_args_list
            for entry in call.args[0]
        ]

    def assert_no_account_changed(self):
        for name in CHANGES:
            getattr(self.api, name).assert_not_called()


class ApplyReplyTest(RefreshCase):
    def test_the_settings_are_saved_without_server_secrets(self):
        inbound = self.add_inbound()
        client = {"email": "1_bob", "id": "pl4nted"}
        self.assertTrue(apply_reply(self.db, inbound, reply(clients=[client])))
        saved = self.saved()
        self.assertEqual((saved.settings["port"], saved.protocol), (443, "vless"))
        self.assertEqual(saved.settings["reality"]["public_key"], "public")
        text = json.dumps(saved.settings)
        for secret in ("pl4nted", "privateKey", "clients", "decryption"):
            self.assertNotIn(secret, text)
        self.assertEqual(inbound.settings, saved.settings)

    def test_only_a_change_is_written_and_modified_at_stays(self):
        inbound = self.add_inbound()
        for port, writes in ((443, 1), (443, 1), (8443, 2), (8443, 2)):
            self.assertTrue(apply_reply(self.db, inbound, reply(port=port)))
            self.assertEqual(len(self.writes), writes)
            self.assertEqual(self.saved().settings["port"], port)
        self.assertFalse(self.db.dirty)
        self.db.commit()
        self.assertEqual(self.saved().modified_at, OLD)

    def test_the_first_read_takes_over_the_protocol_of_x_ui(self):
        inbound = self.add_inbound(type=InboundType.VLESS)
        self.assertTrue(apply_reply(self.db, inbound, reply(protocol="trojan")))
        for row in (inbound, self.saved()):
            self.assertEqual((row.protocol, row.paused), ("trojan", False))

    def test_another_protocol_pauses_until_the_old_one_is_back(self):
        inbound = self.add_inbound(protocol="trojan")
        copy = dict(inbound.settings)
        for _ in range(2):
            self.assertFalse(apply_reply(self.db, inbound, reply(protocol="vmess")))
        self.assertEqual(len(self.writes), 1)
        for row in (inbound, self.saved()):
            self.assertEqual((row.settings, row.other_protocol), (copy, "vmess"))
            self.assertTrue(row.paused)
        self.assertTrue(apply_reply(self.db, inbound, reply(protocol="trojan")))
        self.assertFalse(self.saved().paused)
        self.assertEqual(self.saved().modified_at, OLD)

    def test_after_a_change_of_key_the_next_reply_is_a_first_read(self):
        inbound = self.add_inbound(protocol="trojan", other_protocol="vmess")
        update_inbound(
            self.db,
            inbound,
            InboundModify(id=1000, remark="in", host_id=1, key=7),
        )
        self.assertTrue(apply_reply(self.db, inbound, reply(7, protocol="vmess")))
        self.assertEqual(self.saved().protocol, "vmess")

    def test_a_first_read_during_an_edit_does_not_survive_a_change_of_target(self):
        self.db.expunge_all()
        self.add_inbound()
        admin = self.session()
        row = admin.get(Inbound, 1000)  # nothing is saved yet
        job_row = self.db.get(Inbound, 1000)
        apply_reply(self.db, job_row, reply(protocol="trojan"))
        apply_reply(self.db, job_row, reply(protocol="vless"))
        apply_list(self.db, [job_row], [])
        update_inbound(
            admin, row, InboundModify(id=1000, remark="in", key=7, host_id=1)
        )
        saved = self.saved()
        self.assertEqual(
            (saved.settings, saved.missing_since, saved.other_protocol),
            (None, None, None),
        )
        self.assertTrue(apply_reply(admin, row, reply(7, protocol="vmess")))
        self.assertEqual(self.saved().x_ui_state, "ok")

    def test_an_inbound_that_is_off_in_x_ui_is_not_paused(self):
        inbound = self.add_inbound()
        self.assertTrue(apply_reply(self.db, inbound, reply(enable=False)))
        self.assertEqual((self.saved().paused, self.saved().x_ui_state), (False, "off"))

    def test_an_inbound_on_a_node_gets_the_nodes_address(self):
        option = {"id": 1, "nodeAddress": "node.example.com"}
        inbound = self.add_inbound()
        apply_reply(self.db, inbound, reply(nodeId=2), option)
        self.assertEqual(self.saved().settings["address"], "node.example.com")
        other = self.add_inbound(2)
        rows = [None, {"id": 2, "nodeAddress": "two.example.com"}]
        apply_list(self.db, [other], [reply(2, nodeId=2)], rows)
        self.assertEqual(self.saved(2000).settings["address"], "two.example.com")

    def test_the_node_address_stays_when_options_fail(self):
        inbound = self.add_inbound()
        node = {"nodeAddress": "node.example.com"}
        own = {"shareAddrStrategy": "custom", "shareAddr": "own.example.com"}
        for changes, option, address in (
            ({"nodeId": 2}, node, "node.example.com"),
            ({"nodeId": 2}, None, "node.example.com"),
            ({"nodeId": 2, "listen": "192.0.2.9"}, None, "node.example.com"),
            ({"nodeId": 2, **own}, None, "own.example.com"),
            ({"nodeId": 2}, {"nodeAddress": ""}, "own.example.com"),
            ({"nodeId": 2}, node, "node.example.com"),
            ({"listen": "192.0.2.9"}, None, "192.0.2.9"),
            ({"nodeId": None}, None, None),
        ):
            with self.subTest(changes=changes, option=option):
                self.assertTrue(apply_reply(self.db, inbound, reply(**changes), option))
                self.assertEqual(self.saved().settings["address"], address)

    def test_an_unreadable_reply_changes_nothing(self):
        for key, missing, changes in (
            (1, None, {"settings": "{pl4nted"}),
            (2, OLD, {"settings": "{pl4nted"}),
            (3, None, {"protocol": ""}),
            (4, OLD, {"protocol": ["pl4nted"]}),
        ):
            inbound = self.add_inbound(key, protocol="trojan", missing_since=missing)
            obj = reply(key, **{"protocol": "trojan", **changes})
            with self.assertLogs("uvicorn.default", "WARNING") as logs:
                allowed = apply_reply(self.db, inbound, obj)
            self.assertEqual(allowed, missing is None)
            self.assertIn(f"{key}000", logs.output[0])
            self.assertIn("UnreadableInbound", logs.output[0])
            self.assertNotIn("pl4nted", logs.output[0])
        self.assertEqual(self.writes, [])

    def test_another_protocol_pauses_also_when_the_rest_is_unreadable(self):
        inbound = self.add_inbound(protocol="trojan")
        copy = dict(inbound.settings)
        obj = reply(protocol="vmess", port=None, streamSettings="{pl4nted")
        self.assertFalse(apply_reply(self.db, inbound, obj))
        saved = self.saved()
        self.assertEqual((saved.settings, saved.other_protocol), (copy, "vmess"))

    def test_a_missing_id_that_is_back_with_another_protocol_is_not_missing(self):
        inbound = self.add_inbound(protocol="trojan", missing_since=OLD)
        self.assertFalse(apply_reply(self.db, inbound, reply(protocol="vmess")))
        for row in (inbound, self.saved()):
            self.assertEqual((row.x_ui_state, row.missing_since), ("other_type", None))

    def test_a_failed_save_keeps_the_decision_and_the_session(self):
        self.fail_for = 1000
        for protocol, allowed in (("trojan", True), ("vmess", False)):
            self.db.rollback()
            inbound = self.db.get(Inbound, 1000) or self.add_inbound(protocol="trojan")
            with (
                self.assertLogs("uvicorn.default", "ERROR") as logs,
                # PostgreSQL refuses every later statement without it
                patch.object(self.db, "rollback", wraps=self.db.rollback) as rollback,
            ):
                self.assertEqual(
                    apply_reply(self.db, inbound, reply(protocol=protocol)), allowed
                )
            rollback.assert_called_once_with()
            self.assertIn("RuntimeError", logs.output[0])
            self.assertNotIn("pl4nted", logs.output[0])
        self.assertEqual(self.saved().settings, {"protocol": "trojan", "enable": True})
        self.assertFalse(self.saved().paused)

    def test_an_edited_or_deleted_inbound_is_not_judged(self):
        for change in ({"key": 9}, {"host_id": 2}, None):
            self.db.query(Inbound).delete()
            self.db.expunge_all()
            inbound = self.add_inbound()
            with Session(self.engine) as other:
                row = other.query(Inbound)
                row.update(change) if change else row.delete()
                other.commit()
            self.assertFalse(apply_reply(self.db, inbound, reply()))
            apply_list(self.db, [inbound], [])
            if change:
                self.assertEqual(
                    (self.saved().settings, self.saved().missing_since), (None, None)
                )

    def test_an_equal_reply_is_not_judged_after_an_edit_or_a_delete(self):
        for change in ({"key": 9}, {"host_id": 2}, None):
            with self.subTest(change):
                self.db.query(Inbound).delete()
                self.db.expunge_all()
                inbound = self.add_inbound()
                self.assertTrue(apply_reply(self.db, inbound, reply()))
                self.db.expunge(inbound)  # as the jobs do
                with Session(self.engine) as other:
                    row = other.query(Inbound)
                    row.update(change) if change else row.delete()
                    other.commit()
                self.writes.clear()
                self.assertFalse(apply_reply(self.db, inbound, reply()))
                self.assertEqual(self.writes, [])
                self.assertFalse(self.db.in_transaction())

    def test_a_failed_look_at_an_equal_inbound_is_like_a_failed_save(self):
        inbound = self.add_inbound()
        self.assertTrue(apply_reply(self.db, inbound, reply()))
        self.db.expunge(inbound)
        with (
            patch.object(self.db, "query", side_effect=RuntimeError("pl4nted")),
            patch.object(self.db, "rollback", wraps=self.db.rollback) as rollback,
            self.assertLogs("uvicorn.default", "ERROR") as logs,
        ):
            self.assertTrue(apply_reply(self.db, inbound, reply()))
        rollback.assert_called_once_with()
        self.assertIn("RuntimeError", logs.output[0])
        self.assertNotIn("pl4nted", logs.output[0])

    def test_values_that_would_break_the_list_are_not_saved(self):
        def path(text):
            return {"network": "ws", "wsSettings": {"path": text}}

        def mask(value):
            udp = [{"type": "noise", "settings": {"pl4nted": value}}]
            return {"network": "tcp", "finalmask": {"udp": udp}}

        for key, stream, readable in (
            (1, path("/\ud800"), False),
            (6, path("/a\x00b"), False),
            (2, mask(float("nan")), False),
            (3, path("/" + "x" * 65536), False),
            (4, path("/" + "ی" * 32768), False),  # bytes count, not characters
            (5, path("/" + "x" * 60000), True),
        ):
            for missing in (None, OLD):
                with self.subTest(key=key, missing=missing):
                    self.db.query(Inbound).delete()
                    self.db.expunge_all()
                    inbound = self.add_inbound(
                        key, protocol="vless", missing_since=missing
                    )
                    self.writes.clear()
                    allowed = apply_reply(
                        self.db, inbound, reply(key, streamSettings=stream)
                    )
                    self.assertEqual(allowed, readable or missing is None)
                    self.assertEqual(len(self.writes), int(readable))

    def test_a_broken_protocol_text_pauses_and_can_be_saved(self):
        for protocol, saved in (
            ("vm\ud800\x00ess", "vm??ess"),
            ("\ud800", "?"),
            ("x" * 70000, "x" * 64),
        ):
            with self.subTest(protocol[:9]):
                self.db.query(Inbound).delete()
                self.db.expunge_all()
                inbound = self.add_inbound(protocol="trojan")
                for _ in range(2):
                    self.assertFalse(
                        apply_reply(self.db, inbound, reply(protocol=protocol))
                    )
                self.assertEqual(self.saved().other_protocol, saved)

    def test_a_reply_about_another_inbound_changes_nothing(self):
        inbound = self.add_inbound(protocol="trojan")
        copy = dict(inbound.settings)
        for obj in (
            reply(2, protocol="trojan"),
            reply(2, protocol="vmess"),
            reply(None, protocol="trojan"),
        ):
            self.assertFalse(apply_reply(self.db, inbound, obj))
        self.assertEqual(self.writes, [])
        self.assertEqual(self.saved().settings, copy)
        self.assertFalse(self.saved().paused)


class ApplyListTest(RefreshCase):
    def test_found_inbounds_are_read_and_the_others_are_missing(self):
        first = self.add_inbound(1, missing_since=OLD)
        second = self.add_inbound(2, protocol="vless")
        third = self.add_inbound(3, protocol="vless", missing_since=OLD)
        unreadable = self.add_inbound(4)
        with self.assertLogs("uvicorn.default", "WARNING"):
            apply_list(
                self.db,
                [first, second, third, unreadable],
                [None, reply(1), {"id": 4}],
            )
        self.assertEqual(self.saved(1000).x_ui_state, "ok")
        self.assertIsNotNone(self.saved(2000).missing_since)
        self.assertTrue(second.paused)
        self.assertEqual(self.saved(2000).settings["protocol"], "vless")
        self.assertEqual(self.saved(3000).missing_since, OLD)
        self.assertEqual(self.saved(4000).x_ui_state, "not_read")
        for id_ in (1000, 2000, 3000):
            self.assertEqual(self.saved(id_).modified_at, OLD)


class RecordContactTest(RefreshCase):
    def test_an_error_keeps_the_last_contact_and_a_contact_clears_the_error(self):
        record_contact(self.db, 1, None)
        contact = self.saved_host().last_contact_at
        self.assertIsNotNone(contact)
        changed = []
        event.listen(
            self.engine,
            "after_cursor_execute",
            lambda *args: changed.append(args[1].rowcount),
        )
        for _ in range(2):
            record_contact(self.db, 1, NO_ANSWER)
        self.assertEqual(changed, [1, 0])  # the same error is not written again
        host = self.saved_host()
        self.assertEqual((host.last_contact_at, host.last_error), (contact, NO_ANSWER))
        record_contact(self.db, 1, None)
        self.assertIsNone(self.saved_host().last_error)
        self.assertEqual(self.saved_host().modified_at, OLD)

    def test_a_failed_save_is_rolled_back_and_does_not_raise(self):
        self.fail_for = 1
        with (
            self.assertLogs("uvicorn.default", "ERROR") as logs,
            patch.object(self.db, "rollback", wraps=self.db.rollback) as rollback,
        ):
            record_contact(self.db, 1, None)
        rollback.assert_called_once_with()
        self.assertNotIn("pl4nted", logs.output[0])


class SyncNewAccountsTest(RefreshCase):
    def sync(self, error=None):
        self.run_job(account_jobs.sync_new_accounts, error)

    def test_accounts_are_added_with_the_protocol_of_x_ui(self):
        self.add_inbound(type=InboundType.VLESS)
        account = self.add_account()
        self.replies[1] = reply(protocol="trojan")
        self.sync()
        ((entry,),) = self.api.bulk_add_clients.call_args.args
        self.assertEqual(entry["client"]["password"], account.uuid)
        self.assertEqual(self.saved().protocol, "trojan")

    def test_nothing_is_added_to_another_protocol(self):
        self.add_inbound(protocol="trojan")
        self.add_account()
        self.replies[1] = reply(protocol="vmess")
        self.sync()
        self.assert_no_account_changed()
        self.assertEqual(self.saved().other_protocol, "vmess")
        self.assertIsNotNone(self.saved_host().last_contact_at)

    def test_nothing_is_added_when_another_protocol_is_all_that_can_be_read(self):
        self.add_inbound(protocol="trojan")
        self.add_account()
        self.replies[1] = reply(protocol="vmess", port=None)  # its clients are readable
        self.sync()
        self.assert_no_account_changed()
        self.assertEqual(self.saved().other_protocol, "vmess")

    def test_only_a_list_without_the_id_marks_an_inbound_missing(self):
        self.add_account()
        for key, items, missing in (
            (1, [reply(9)], True),
            (2, [], True),
            (3, [reply(3)], False),
            (4, None, False),
        ):
            self.db.query(Inbound).delete()
            self.db.commit()
            self.add_inbound(key, protocol="vless")
            self.api.list_inbounds.return_value = items
            self.sync()
            self.assertEqual(bool(self.saved(key * 1000).missing_since), missing, key)
        self.assert_no_account_changed()

    def test_a_missing_inbound_works_again_when_it_is_back(self):
        self.add_inbound(protocol="vless", missing_since=OLD)
        self.add_account()
        self.replies[1] = reply()
        self.sync()
        self.assertEqual(self.added(), [(1, "1_bob")])
        self.assertFalse(self.saved().paused)

    def test_the_list_is_asked_once_per_host_also_when_it_fails(self):
        self.add_host(2)
        for key, host_id in ((1, 1), (2, 1), (3, 2), (4, 2)):
            self.add_inbound(key, host_id=host_id)
        for items in (None, []):
            self.api.list_inbounds.reset_mock()
            self.api.list_inbounds.return_value = items
            self.sync()
            self.assertEqual(self.api.list_inbounds.call_count, 2)

    def test_options_are_asked_once_per_host_and_only_for_nodes(self):
        for key in (1, 2):
            self.add_inbound(key)
            self.replies[key] = reply(key)
        self.sync()
        self.api.list_options.assert_not_called()

        self.replies = {key: reply(key, nodeId=2) for key in (1, 2)}
        self.sync()  # it fails
        self.api.list_options.assert_called_once_with()
        self.assertIsNone(self.saved_host().last_error)

        self.api.list_options.reset_mock()
        self.api.list_options.return_value = [
            {"id": key, "nodeAddress": f"n{key}.example.com"} for key in (1, 2)
        ]
        self.sync()
        self.api.list_options.assert_called_once_with()
        self.run_job(account_jobs.clean_up_inbounds)
        self.api.list_options.assert_called_once_with()
        for key in (1, 2):
            self.assertEqual(
                self.saved(key * 1000).settings["address"], f"n{key}.example.com"
            )

    def test_a_broken_reply_does_not_stop_the_next_inbound(self):
        self.add_inbound(1)
        self.add_inbound(2)
        self.add_account()
        self.replies = {1: reply(1, settings="{pl4nted"), 2: reply(2)}
        self.sync()
        self.assertEqual(self.added(), [(2, "2_bob")])

    def test_a_failed_save_does_not_stop_this_or_the_next_inbound(self):
        self.add_inbound(1, type=InboundType.VLESS)
        self.add_inbound(2)
        bob, gone = self.add_account(), self.add_account("gone")
        self.replies = {1: reply(1, protocol="trojan"), 2: reply(2)}
        self.fail_for = 1000

        def get(key):
            # deleted during the run: a reload of its row would raise
            with Session(self.engine) as other:
                other.query(Account).filter(Account.email == "gone").delete()
                other.commit()
            return self.replies[key]

        self.api.get_inbound.side_effect = get
        self.sync()
        self.assertEqual(
            self.added(),
            [(1, "1_bob"), (1, "1_gone"), (2, "2_bob"), (2, "2_gone")],
        )
        first = self.api.bulk_add_clients.call_args_list[0].args[0][0]
        self.assertIn("password", first["client"])
        self.assertIsNone(self.saved(1000).settings)
        self.assertIsNotNone(self.saved(2000).settings)

    def test_an_unreachable_host_pauses_nothing(self):
        self.add_inbound(protocol="vless")
        self.add_account()
        self.sync()
        self.assertFalse(self.saved().paused)
        self.assert_no_account_changed()
        self.assertEqual(self.saved_host().last_error, NO_ANSWER)
        self.assertIsNone(self.saved_host().last_contact_at)

    def test_one_inbound_that_was_read_is_a_contact(self):
        for key in (1, 2, 3):
            self.add_inbound(key)
        self.replies[2] = reply(2)
        self.sync()
        host = self.saved_host()
        self.assertIsNotNone(host.last_contact_at)
        self.assertIsNone(host.last_error)
        self.assertEqual(host.modified_at, OLD)
        host_writes = [w for w in self.writes if w.startswith("UPDATE host ")]
        self.assertEqual(len(host_writes), 1)

    def test_the_list_alone_is_a_contact(self):
        self.add_inbound()
        self.api.list_inbounds.return_value = []
        self.sync()
        self.assertIsNotNone(self.saved_host().last_contact_at)

    def test_a_failed_sign_in_saves_only_our_own_text(self):
        self.add_inbound(protocol="vless")
        token = SIGN_IN_MESSAGES["token"]
        for error, saved in (
            (XUIAuthenticationError(token, "token"), token),
            (requests.ConnectionError("pl4nted token"), NO_ANSWER),
            (requests.exceptions.InvalidHeader("pl4nted token"), NO_ANSWER),
        ):
            self.sync(error)
            self.assertEqual(self.saved_host().last_error, saved)
        self.assertFalse(self.saved().paused)

    def test_a_host_that_is_off_is_not_contacted(self):
        self.add_host(2, enable=False)
        self.add_inbound(host_id=2)
        for job in (
            account_jobs.sync_new_accounts,
            account_jobs.clean_up_inbounds,
            account_jobs.sync_accounts_traffic,
        ):
            self.run_job(job)
            self.xui_class.assert_not_called()
        host = self.saved_host(2)
        self.assertEqual((host.last_contact_at, host.last_error), (None, None))


class OtherJobsTest(RefreshCase):
    def clients(self):
        """One client for each change that the cleanup makes."""
        off = self.add_account("off", enable=False)
        on = self.add_account("on")
        self.add_account("moved")
        return [
            {"email": "1_off", "id": off.uuid, "enable": True},
            {"email": "1_on", "id": on.uuid, "enable": False},
            {"email": "1_moved", "id": str(uuid.uuid4()), "enable": True},
            {"email": "1_gone", "id": str(uuid.uuid4()), "enable": True},
        ]

    def test_the_cleanup_judges_its_own_reply(self):
        self.add_inbound(protocol="trojan")
        clients = self.clients()
        self.replies[1] = reply(protocol="vmess", clients=clients)
        self.run_job(account_jobs.clean_up_inbounds)
        self.assert_no_account_changed()
        self.assertEqual(self.saved().other_protocol, "vmess")

        self.replies[1] = reply(protocol="trojan", clients=clients)
        self.run_job(account_jobs.clean_up_inbounds)
        self.api.bulk_disable_clients.assert_called_once_with(["1_off"])
        self.api.bulk_enable_clients.assert_called_once_with(["1_on"])
        self.api.bulk_delete_clients.assert_called_once_with(
            ["1_gone"], keep_traffic=False
        )
        self.assertEqual(self.api.update_client.call_args.kwargs["protocol"], "trojan")

    def test_the_cleanup_goes_on_after_a_failed_save(self):
        self.add_inbound(1)
        self.add_inbound(2)
        self.fail_for = 1000
        for key in (1, 2):
            gone = {"email": f"{key}_gone", "id": str(uuid.uuid4())}
            self.replies[key] = reply(key, clients=[gone])
        self.run_job(account_jobs.clean_up_inbounds)
        self.assertEqual(
            [c.args[0] for c in self.api.bulk_delete_clients.call_args_list],
            [["1_gone"], ["2_gone"]],
        )

    def test_the_cleanup_skips_an_inbound_it_cannot_read(self):
        self.add_inbound(protocol="vless")
        for broken in (None, reply(settings="{pl4nted")):
            self.replies[1] = broken
            self.run_job(account_jobs.clean_up_inbounds)
        self.assert_no_account_changed()
        self.assertFalse(self.saved().paused)

    def test_one_account_is_not_changed_on_a_paused_inbound(self):
        self.add_inbound(1, protocol="vless", missing_since=OLD)
        self.add_inbound(2, protocol="vless", other_protocol="vmess")
        self.add_inbound(3, protocol="trojan")
        account = self.add_account()
        self.run_job(
            lambda: account_jobs.update_client_in_all_inbounds(self.db, account, True)
        )
        self.run_job(
            lambda: account_jobs.delete_client_in_all_inbounds(self.db, account)
        )
        for name in ("update_client", "delete_client"):
            call = getattr(self.api, name).call_args_list
            self.assertEqual([c.kwargs["inbound_id"] for c in call], [3])
        self.assertEqual(self.api.update_client.call_args.kwargs["protocol"], "trojan")

    def test_traffic_is_still_counted_on_a_paused_inbound(self):
        self.add_inbound(protocol="vless", missing_since=OLD)
        self.add_account()
        self.api.get_inbound_client_stats.return_value = [
            {"email": "1_bob", "up": 10, "down": 20}
        ]
        with patch.object(account_jobs.config, "GLOBAL_TRAFFIC_RATIO", 1):
            self.run_job(account_jobs.sync_accounts_traffic)
        with Session(self.engine) as db:
            self.assertEqual(db.query(Account).one().used_traffic, 30)


class RefreshHostTest(RefreshCase):
    def refresh(self, items=None, error=None):
        self.api.list_inbounds.return_value = items
        xui = MagicMock(api=self.api)
        xui.__enter__.return_value = xui
        with patch.object(
            refresh, "XUI", side_effect=error, return_value=xui
        ) as self.xui_class:
            result = refresh_host(self.db, self.host)
        self.assertEqual(self.saved_host().last_error, result)
        self.assertEqual(self.saved_host().modified_at, OLD)
        return result

    def test_every_inbound_is_refreshed_in_bounded_time(self):
        self.add_inbound(1)
        self.add_inbound(2, enable=False)
        self.assertIsNone(self.refresh([reply(1), reply(2)]))
        self.assertEqual(self.saved(2000).x_ui_state, "ok")
        self.assertIsNotNone(self.saved_host().last_contact_at)
        self.assertEqual(self.xui_class.call_args.kwargs["timeout"], 4)
        self.api.list_inbounds.assert_called_once_with(timeout=10)

    def test_options_are_asked_only_for_its_own_inbounds_on_nodes(self):
        self.add_inbound(1)
        self.api.list_options.return_value = [
            {"id": 1, "nodeAddress": "node.example.com"}
        ]
        self.refresh([reply(1), reply(2, nodeId=2)])
        self.api.list_options.assert_not_called()
        self.refresh([reply(1, nodeId=2)])
        self.api.list_options.assert_called_once_with(timeout=10)
        self.assertEqual(self.saved().settings["address"], "node.example.com")

    def test_an_empty_list_marks_all_missing(self):
        self.add_inbound(1)
        self.add_inbound(2)
        self.assertIsNone(self.refresh([]))
        self.assertTrue(self.saved(1000).paused and self.saved(2000).paused)

    def test_an_inbound_added_during_the_request_is_not_missing(self):
        def answer(timeout):
            with Session(self.engine) as other:
                other.add(Inbound(id=5000, host_id=1, key=5, remark="new"))
                other.commit()
            return []

        self.api.list_inbounds.side_effect = answer
        self.refresh()
        self.assertIsNone(self.saved(5000).missing_since)

    def test_an_answer_of_the_old_address_says_nothing_about_the_new_one(self):
        self.add_inbound(1)
        self.db.expunge_all()
        self.host = self.db.get(Host, 1)

        def move(timeout=None):
            with Session(self.engine) as other:
                other.query(Host).update({"port": 2054, "modified_at": OLD})
                other.commit()
            return []

        self.api.list_inbounds.side_effect = move
        with patch.object(
            refresh, "XUI", return_value=MagicMock(api=self.api)
        ) as xui_class:
            xui_class.return_value.__enter__.return_value = xui_class.return_value
            refresh_host(self.db, self.host)
        self.assertIsNone(self.saved().missing_since)
        self.assertIsNone(self.saved_host().last_contact_at)

        # the host is at 2054 now: the check of a saved host does the same
        def check_host(*args, on_list):
            with Session(self.engine) as other:
                other.query(Host).update({"port": 2055})
                other.commit()
            on_list([])

        with patch.object(middleware_router, "check_host", check_host):
            middleware_router.test_host_connection(1, db=self.db, admin=None)
        self.assertIsNone(self.saved().missing_since)
        self.assertIsNone(self.saved_host().last_contact_at)

    def test_a_failed_save_and_a_deleted_inbound_do_not_stop_the_others(self):
        for key in (1, 2, 3):
            self.add_inbound(key)
        self.fail_for = 1000
        with self.assertLogs("uvicorn.default", "ERROR"):
            self.assertIsNone(self.refresh(self.items_after_a_delete(2000)))
        self.assertEqual(self.saved(3000).x_ui_state, "ok")

    def test_a_failure_changes_no_inbound(self):
        self.add_inbound(protocol="vless")
        path = SIGN_IN_MESSAGES["path"]
        self.assertEqual(self.refresh(None), NO_ANSWER)
        for error, text in (
            (requests.ConnectionError("pl4nted"), NO_ANSWER),
            (XUIAuthenticationError(path, "path"), path),
        ):
            with self.assertLogs("uvicorn.default", "WARNING") as logs:
                self.assertEqual(self.refresh(None, error), text)
            self.assertNotIn("pl4nted", "".join(logs.output))
        self.assertEqual(self.saved().settings, {"protocol": "vless", "enable": True})
        self.assertFalse(self.saved().paused)
        self.assertIsNone(self.saved_host().last_contact_at)


class RoutesTest(RefreshCase):
    def setUp(self):
        super().setUp()
        self.xui = MagicMock(api=self.api)
        self.xui.__enter__.return_value = self.xui
        patcher = patch.object(refresh, "XUI", return_value=self.xui)
        self.xui_class = patcher.start()
        self.addCleanup(patcher.stop)

    def refresh(self, host_id=1):
        host = middleware_router.refresh_host_inbounds(host_id, db=self.db, admin=None)
        return HostResponse.from_orm(host)

    def test_refresh(self):
        self.add_inbound()
        self.api.list_inbounds.return_value = [reply()]
        body = self.refresh()
        self.assertIsNotNone(body.last_contact_at)
        self.assertIsNone(body.last_error)
        self.assertEqual(self.saved().x_ui_state, "ok")

        self.xui_class.side_effect = requests.ConnectionError("pl4nted")
        with self.assertLogs("uvicorn.default", "WARNING"):
            self.assertEqual(self.refresh().last_error, NO_ANSWER)

        with self.assertRaises(HTTPException) as raised:
            self.refresh(9)
        self.assertEqual(raised.exception.status_code, 404)

    def test_a_host_deleted_during_its_refresh_is_404(self):
        def answer(timeout):
            with Session(self.engine) as other:
                other.query(Host).delete()
                other.commit()
            return []

        self.api.list_inbounds.side_effect = answer
        with self.assertRaises(HTTPException) as raised:
            self.refresh()
        self.assertEqual(
            (raised.exception.status_code, raised.exception.detail),
            (404, "Host not found"),
        )

    def test_refresh_needs_an_owner(self):
        (route,) = [
            route
            for route in middleware_router.middleware_router.routes
            if route.path.endswith("/refresh")
        ]
        self.assertIn(Admin.get_owner, [d.call for d in route.dependant.dependencies])

    def check(self, call, items):
        def check_host(*args, on_list=None):
            if on_list and items is not None:
                on_list(items)

        with patch.object(middleware_router, "check_host", check_host):
            call()

    def test_the_check_of_a_saved_host_refreshes(self):
        self.add_inbound(1)
        self.add_inbound(2, enable=False)

        def call():
            middleware_router.test_host_connection(1, db=self.db, admin=None)

        self.check(call, None)
        self.assertEqual(self.writes, [])
        self.check(call, [reply(1)])
        self.assertEqual(self.saved(1000).x_ui_state, "ok")
        self.assertEqual(self.saved(2000).x_ui_state, "missing")
        self.assertIsNotNone(self.saved_host().last_contact_at)

    def test_the_check_goes_on_after_a_failed_save_and_a_deleted_inbound(self):
        for key in (1, 2, 3):
            self.add_inbound(key, links=[InboundLink(remark="link", port=443)])
        self.db.expunge_all()  # as in a new request
        self.fail_for = 1000
        with self.assertLogs("uvicorn.default", "ERROR"):
            self.check(
                lambda: middleware_router.test_host_connection(
                    1, db=self.db, admin=None
                ),
                self.items_after_a_delete(2000),
            )
        self.assertEqual(self.saved(3000).x_ui_state, "ok")

    def test_the_check_of_an_unsaved_host_writes_nothing(self):
        self.add_inbound()
        body = HostCheckRequest.from_orm(self.host)
        self.check(
            lambda: middleware_router.test_unsaved_host_connection(
                body, db=self.db, admin=None
            ),
            [],
        )
        self.assertEqual(self.writes, [])

    def save(self, method, schema, *args, **changes):
        """Saves the host and returns the work left for after the answer."""
        # the zone endpoints have the same names, so go through the routes
        (endpoint,) = [
            route.endpoint
            for route in hosts_router.host_router.routes
            if method in route.methods
        ]
        fields = HostModify.__fields__.keys() & Host.__table__.columns.keys()
        saved = {name: getattr(self.host, name) for name in fields}
        body = schema(**{**saved, **changes})
        tasks = BackgroundTasks()
        endpoint(*args, body, tasks, db=self.db, admin=None)
        self.xui_class.assert_not_called()
        return tasks.tasks

    def test_saving_a_host_that_is_on_refreshes_it_in_its_own_session(self):
        self.add_inbound()
        self.api.list_inbounds.return_value = [reply()]
        end, task = self.save("PUT", HostModify, 1, name="New")
        self.assertEqual((self.saved_host().name, task.args), ("New", (1,)))
        self.assertEqual(end.func, self.db.commit)  # before x-ui is asked
        with patch.object(refresh, "GetDB", _Db(self.session())):
            task.func(*task.args)
        self.assertEqual(self.saved().x_ui_state, "ok")
        self.assertIsNotNone(self.saved_host().last_contact_at)

    def test_a_new_host_is_refreshed_and_one_that_is_off_is_not(self):
        new = dict(name="N", domain="n.example.com", ip="192.0.2.99", password="p")
        self.assertEqual(len(self.save("POST", HostCreate, **new)), 2)
        new = dict(name="O", domain="o.example.com", ip="192.0.2.98", password="p")
        self.assertEqual(self.save("POST", HostCreate, enable=False, **new), [])
        self.assertEqual(self.save("PUT", HostModify, 1, enable=False), [])

    def test_a_failing_refresh_after_a_save_only_logs_its_class(self):
        with (
            patch.object(refresh, "GetDB", side_effect=RuntimeError("pl4nted")),
            self.assertLogs("uvicorn.default", "ERROR") as logs,
        ):
            refresh.refresh_saved_host(1)
        self.assertIn("RuntimeError", logs.output[0])
        self.assertNotIn("pl4nted", logs.output[0])

    def test_no_transaction_is_open_while_x_ui_is_asked(self):
        self.add_inbound()
        open_ = []

        def sign_in(**values):
            open_.append(self.db.in_transaction())
            return self.xui

        self.xui_class.side_effect = sign_in
        with patch.object(refresh, "GetDB", _Db(self.db)):
            refresh.refresh_saved_host(1)
        self.assertEqual(open_, [False])

    def test_a_host_deleted_before_its_refresh_is_not_contacted(self):
        with patch.object(refresh, "GetDB", _Db(self.db)):
            refresh.refresh_saved_host(9)
        self.xui_class.assert_not_called()


if __name__ == "__main__":
    unittest.main()

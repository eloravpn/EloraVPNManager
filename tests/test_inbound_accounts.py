"""Turning off, counting and deleting accounts of an inbound, next to the jobs."""

import unittest
from contextlib import contextmanager
from datetime import datetime
from unittest.mock import patch

import requests
from sqlalchemy.orm import Session

from src import config
from src.accounts.models import Account, AccountUsedTraffic
from src.activity.models import ActivityLog
from src.hosts.models import Host, HostZone
from src.hosts.schemas import HostType, InboundFlow, PickedInbound
from src.inbounds import accounts, refresh
from src.inbounds.accounts import (
    NotReached,
    accounts_are_off,
    count_traffic,
    delete_accounts,
    host_lock,
    still_on,
    turn_off_waiting,
)
from src.inbounds.models import Inbound
from src.inbounds.schemas import InboundModify
from src.inbounds.service import edit_picked, update_inbound
from src.jobs import account_jobs
from src.middleware.x_ui import MHSANAEI, XUIAuthenticationError
from tests.test_inbound_refresh import OLD, RefreshCase, reply
from tests.test_phase1_jobs_capacity import _Db

EDITED = datetime(2026, 2, 2)
VISION = "xtls-rprx-vision"


class FreshDb(_Db):
    """Like the new session that GetDB() makes: it knows no row yet."""

    def __enter__(self):
        self.db.expunge_all()
        return self.db


class XUI:
    """An x-ui server that keeps its clients. It is also its own `api`."""

    clients_in = staticmethod(MHSANAEI.clients_in)
    extract_client_uuid = staticmethod(MHSANAEI.extract_client_uuid)
    get_account_real_email = staticmethod(MHSANAEI.get_account_real_email)
    get_account_email_prefix = staticmethod(MHSANAEI.get_account_email_prefix)
    build_client_entry = staticmethod(MHSANAEI.build_client_entry)

    def __init__(self, test):
        self.test = test
        self.api = self
        self.inbounds = {}  # by x-ui id: the clients by email
        self.protocols = {}
        self.calls = []
        self.hooks = {}  # by call: run once, before it
        self.after = {}  # by call: run each time, after it
        self.skipped = set()  # emails that no bulk call changes
        self.reset_enables = False  # as older versions do
        self.down = False
        self.gone = {}  # traffic rows whose client no longer exists, by email
        self.broken = set()  # ids that cannot be read, but are listed

    def add(self, key, *emails, enable=True, up=0, down=0, uuid="u", flow=""):
        for email in emails:
            self.inbounds.setdefault(key, {})[email] = {
                "id": uuid,
                "enable": enable,
                "up": up,
                "down": down,
                "flow": flow,
            }

    def client(self, email):
        if email in self.gone:
            return self.gone[email]
        for clients in self.inbounds.values():
            if email in clients:
                return clients[email]

    def assert_no_transaction(self, name):
        self.test.assertFalse(self.test.db.in_transaction(), name)

    def _call(self, name, *args):
        self.calls.append((name, *args))
        if name in self.hooks:
            self.hooks.pop(name)()

    def _done(self, name):
        if name in self.after:
            self.after[name]()

    def _change(self, name, emails, change):
        """Success also when a client was skipped."""
        # who changes clients holds the lock, and no transaction
        self.test.assertTrue(host_lock(1).locked(), name)
        self.assert_no_transaction(name)
        self._call(name, tuple(emails))
        if self.down:
            return False
        for email in emails:
            if email not in self.skipped and self.client(email):
                change(email)
        self._done(name)
        return not self.down

    def get_inbound(self, key):
        self.assert_no_transaction("get_inbound")
        self._call("get_inbound", key)
        if self.down or key in self.broken or key not in self.inbounds:
            return None
        clients = self.inbounds[key]
        return reply(
            key,
            protocol=self.protocols.get(key, "vless"),
            clients=[
                {"email": email, **{k: c[k] for k in ("id", "enable", "flow")}}
                for email, c in clients.items()
            ],
            clientStats=[
                {"email": email, "up": c["up"], "down": c["down"]}
                for email, c in {**clients, **self.gone}.items()
            ],
        )

    def get_inbound_client_stats(self, key):
        obj = self.get_inbound(key)
        return obj and obj["clientStats"]

    def list_inbounds(self, timeout=None):
        return None if self.down else [reply(key) for key in self.inbounds]

    def get_status(self):
        self._call("status")
        if self.down:
            raise requests.ConnectionError("pl4nted")
        return {}

    def list_options(self, timeout=None):
        return None

    def _reset(self, email):
        client = self.client(email)
        client.update(up=0, down=0)
        if self.reset_enables:
            client["enable"] = True

    def reset_client_traffic(self, inbound_id, email):
        return self._change("reset", [email], self._reset)

    def bulk_reset_traffic(self, emails):
        return self._change("bulk_reset", emails, self._reset)

    def bulk_disable_clients(self, emails):
        return self._change(
            "disable", emails, lambda e: self.client(e).update(enable=False)
        )

    def bulk_enable_clients(self, emails):
        return self._change(
            "enable", emails, lambda e: self.client(e).update(enable=True)
        )

    def bulk_set_flow(self, emails, flow):
        value = MHSANAEI._normalize_flow(flow) or ""
        return self._change("flow", emails, lambda e: self.client(e).update(flow=value))

    def bulk_delete_clients(self, emails, keep_traffic=False):
        self.test.assertFalse(keep_traffic)

        def delete(email):
            for clients in self.inbounds.values():
                clients.pop(email, None)

        return self._change("delete", emails, delete)

    def bulk_add_clients(self, entries):
        self.test.assertTrue(host_lock(1).locked())
        self.assert_no_transaction("add")
        self._call("add")
        for entry in entries:
            client = entry["client"]
            self.add(
                entry["inboundIds"][0],
                client["email"],
                uuid=client["id"],
                flow=client.get("flow", ""),
            )
        return True

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def names(self):
        return [call[0] for call in self.calls]


class AccountsCase(RefreshCase):
    def setUp(self):
        super().setUp()
        self.xui = XUI(self)
        self.sign_ins = 0
        accounts._failed.clear()
        accounts._locks.clear()
        for patcher in (
            patch.object(config, "GLOBAL_TRAFFIC_RATIO", 1),
            patch.object(accounts, "GetDB", FreshDb(self.db)),
            patch.object(account_jobs, "GetDB", FreshDb(self.db)),
            patch.object(accounts, "XUI", self.sign_in),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def sign_in(self, host, **limits):
        self.xui.assert_no_transaction("sign_in")
        self.sign_ins += 1
        if self.xui.down:
            raise requests.ConnectionError("pl4nted")
        return self.xui

    def add_inbound(self, key=1, protocol="vless", **values):
        self.xui.inbounds.setdefault(key, {})
        return super().add_inbound(key, protocol, **values)

    def elsewhere(self, model, id_, **values):
        """A change by another session, as by a request of an admin."""
        with Session(self.engine) as other:
            other.query(model).filter(model.id == id_).update(values)
            other.commit()

    def switch(self, on, id_=1000):
        self.elsewhere(
            Inbound,
            id_,
            enable=on,
            accounts_off=None if on else accounts.ACCOUNTS_OFF_PENDING,
        )

    @contextmanager
    def locked(self):
        with host_lock(1), self.assertLogs("uvicorn.default") as logs:
            accounts.logger.warning("one line at least")
            yield logs
        self.assertNotIn("pl4nted", "".join(logs.output))

    def off(self, inbound, call=accounts_are_off):
        with self.locked():
            return call(self.db, self.xui, inbound)

    def used(self, email="bob"):
        with Session(self.engine) as db:
            account = db.query(Account).filter(Account.email == email).one()
            rows = db.query(AccountUsedTraffic).filter_by(account_id=account.id)
            self.assertLessEqual({row.host_zone_id for row in rows}, {1})
            logged = sum(row.upload + row.download for row in rows)
            return account.used_traffic, logged

    def entries(self):
        with Session(self.engine) as db:
            return [
                row.details
                for row in db.query(ActivityLog).filter_by(
                    action="inbound.accounts_off"
                )
            ]


class TurnOffTest(AccountsCase):
    def setUp(self):
        super().setUp()
        self.bob, self.eve = self.add_account("bob"), self.add_account("eve")
        self.inbound = self.add_inbound()

    def test_disable_count_and_prove(self):
        self.xui.add(1, "1_bob", up=10, down=20)
        self.xui.add(1, "1_eve", "someone", "x_1", up=5)
        self.assertTrue(self.off(self.inbound))
        self.assertEqual(
            self.xui.calls,
            [
                ("get_inbound", 1),
                ("disable", ("1_bob", "1_eve")),
                ("get_inbound", 1),
                ("bulk_reset", ("1_bob", "1_eve")),
                ("get_inbound", 1),
            ],
        )
        self.assertEqual((self.used("bob"), self.used("eve")), ((30, 30), (5, 5)))
        for other in ("someone", "x_1"):
            client = self.xui.client(other)
            self.assertEqual((client["enable"], client["up"]), (True, 5))

    def test_the_ratio_and_an_empty_counter(self):
        self.elsewhere(Account, self.bob.id, used_traffic=None)
        self.xui.add(1, "1_bob", up=10, down=20)
        with patch.object(config, "GLOBAL_TRAFFIC_RATIO", 1.5):
            self.assertTrue(self.off(self.inbound))
        self.assertEqual(self.used(), (45, 45))

    def test_a_client_that_x_ui_skips_is_not_off(self):
        self.xui.add(1, "1_bob", "1_eve")
        self.xui.skipped = {"1_bob"}
        self.assertFalse(self.off(self.inbound))
        self.assertEqual(self.xui.names().count("get_inbound"), 4)
        self.assertFalse(self.xui.client("1_eve")["enable"])

    def test_a_skipped_reset_is_never_charged(self):
        self.xui.add(1, "1_bob", "1_eve", enable=False, up=7)
        self.xui.skipped = {"1_bob"}
        for _ in range(3):
            self.assertFalse(self.off(self.inbound))
        self.assertEqual((self.used("bob"), self.used("eve")), ((0, 0), (7, 7)))
        self.xui.skipped = set()
        self.assertTrue(self.off(self.inbound))
        self.assertEqual(self.used("bob"), (7, 7))

    def test_a_reset_without_an_answer_that_worked_is_charged_once(self):
        self.xui.add(1, "1_bob", enable=False, up=7)
        with patch.object(
            self.xui,
            "bulk_reset_traffic",
            side_effect=lambda emails: self.xui._reset(*emails),
        ):
            self.assertTrue(self.off(self.inbound))
        self.assertEqual(self.used(), (7, 7))

    def test_a_reset_that_cannot_be_proven_is_not_charged(self):
        self.xui.add(1, "1_bob", enable=False, up=7)
        self.xui.after["bulk_reset"] = lambda: setattr(self.xui, "down", True)
        with self.assertRaises(NotReached), self.locked() as logs:
            accounts_are_off(self.db, self.xui, self.inbound)
        self.assertEqual(self.used(), (0, 0))
        self.assertIn(
            f"accounts [{self.bob.id}], it is not counted", "".join(logs.output)
        )

    def test_a_reset_that_is_carried_out_late_is_charged(self):
        self.xui.add(1, "1_bob", enable=False, up=7)
        self.xui.skipped = {"1_bob"}

        def late():
            self.xui.client("1_bob").update(up=0)

        def still_there():
            # enabled again, so this read asks for no second reset
            self.xui.client("1_bob").update(enable=True)
            self.xui.hooks["get_inbound"] = late

        self.xui.hooks["bulk_reset"] = lambda: self.xui.hooks.update(
            get_inbound=still_there
        )
        self.off(self.inbound)
        self.assertEqual(self.used(), (7, 7))

    def test_a_late_flush_of_one_direction_does_not_hide_a_reset(self):
        self.xui.add(1, "1_bob", enable=False, up=7, down=2)
        flush = [30]
        self.xui.after["bulk_reset"] = lambda: self.xui.client("1_bob").update(
            down=flush.pop() if flush else 0
        )
        self.assertTrue(self.off(self.inbound))
        self.assertEqual(self.used(), (39, 39))

    def test_every_end_without_proof_names_the_accounts(self):
        self.xui.add(1, "1_bob", enable=False, up=7)
        self.xui.skipped = {"1_bob"}
        with self.locked() as logs:
            self.assertFalse(accounts_are_off(self.db, self.xui, self.inbound))
        self.assertIn(
            f"accounts [{self.bob.id}], it is not counted", "".join(logs.output)
        )

        self.xui.hooks["bulk_reset"] = lambda: self.xui.client("1_bob").update(up="?")
        with self.locked() as logs:
            self.assertTrue(accounts_are_off(self.db, self.xui, self.inbound))
        self.assertEqual(self.used(), (0, 0))  # a row nobody can read proves nothing
        self.assertIn(
            f"accounts [{self.bob.id}], it is not counted", "".join(logs.output)
        )

    def test_a_traffic_row_without_a_client_is_tried_once(self):
        self.xui.gone["1_bob"] = {"up": 7, "down": 0}
        self.xui.skipped = {"1_bob"}
        self.assertTrue(self.off(self.inbound))
        self.assertEqual(self.xui.names().count("bulk_reset"), 1)
        self.assertEqual(self.used(), (0, 0))

        self.xui.skipped = set()
        self.assertTrue(self.off(self.inbound))
        self.assertEqual(self.used(), (7, 7))

    def test_older_x_ui_enables_on_reset(self):
        self.xui.add(1, "1_bob", up=7)
        self.xui.reset_enables = True
        self.assertTrue(self.off(self.inbound))
        self.assertFalse(self.xui.client("1_bob")["enable"])
        self.assertEqual(self.used(), (7, 7))

    def test_traffic_that_never_ends_leaves_the_client_disabled(self):
        self.xui.add(1, "1_bob", up=7)
        self.xui.reset_enables = True
        more = lambda: self.xui.client("1_bob").update(up=3)
        self.xui.after = {"disable": more, "bulk_reset": more}
        self.assertFalse(self.off(self.inbound))
        self.assertFalse(self.xui.client("1_bob")["enable"])
        self.assertNotEqual(self.xui.names()[-1], "bulk_reset")
        self.xui.after = {}
        self.assertTrue(self.off(self.inbound))

    def test_last_bytes_after_the_reset_are_counted_too(self):
        self.xui.add(1, "1_bob", up=7)
        late = [2]

        def add():
            self.xui.client("1_bob")["up"] = late.pop() if late else 0

        self.xui.after["bulk_reset"] = add
        self.off(self.inbound)
        self.assertTrue(self.off(self.inbound))
        self.assertEqual(self.used(), (9, 9))

    def test_traffic_of_a_disabled_or_unknown_account_does_not_block(self):
        self.elsewhere(Account, self.bob.id, enable=False)
        self.xui.add(1, "1_bob", "1_gone", up=7)
        self.assertTrue(self.off(self.inbound))
        self.assertEqual((self.used(), self.xui.client("1_bob")["up"]), ((0, 0), 7))
        self.assertFalse(self.xui.client("1_gone")["enable"])

    def test_traffic_that_another_host_adds_meanwhile_is_kept(self):
        self.xui.add(1, "1_bob", enable=False, up=7)
        other = lambda: self.elsewhere(Account, self.bob.id, used_traffic=100)
        for name, count in (
            ("bulk_reset", lambda: accounts_are_off(self.db, self.xui, self.inbound)),
            (
                "reset",
                lambda: count_traffic(
                    self.db, self.xui, self.inbound, [{"email": "1_bob", "up": 7}]
                ),
            ),
        ):
            self.xui.hooks[name] = other
            with self.locked():
                self.assertTrue(count())
            self.assertEqual(self.used()[0], 107)

    def test_one_failed_save_does_not_lose_the_others(self):
        self.xui.add(1, "1_bob", "1_eve", enable=False, up=7)
        self.fail_for = self.bob.id
        with self.locked() as logs:
            self.assertTrue(accounts_are_off(self.db, self.xui, self.inbound))
        self.assertEqual((self.used("bob"), self.used("eve")), ((0, 0), (7, 7)))
        self.assertIn(f"account {self.bob.id} is lost", "".join(logs.output))

    def test_no_answer_is_not_off(self):
        self.xui.add(1, "1_bob")
        self.xui.broken = {1}  # still in the list
        for call in (accounts_are_off, delete_accounts):
            with self.assertRaises(NotReached):
                self.off(self.inbound, call)
        self.xui.broken, self.xui.down = set(), True
        for call in (accounts_are_off, delete_accounts):
            with self.assertRaises(NotReached):
                self.off(self.inbound, call)

    def test_a_reply_that_cannot_be_read_is_not_off(self):
        for changes in ({"settings": ""}, {"settings": "{pl4nted"}, {"id": 2}):
            with (
                patch.object(
                    self.xui, "get_inbound", return_value={**reply(1), **changes}
                ),
                self.assertRaises(NotReached),
            ):
                self.off(self.inbound)

    def test_an_inbound_that_x_ui_no_longer_has_is_finished(self):
        del self.xui.inbounds[1]
        self.assertTrue(self.off(self.inbound))
        self.assertTrue(self.off(self.inbound, delete_accounts))

    def test_our_accounts_in_an_inbound_of_another_type_are_ours(self):
        self.xui.add(1, "1_bob", "someone", up=7)
        self.xui.protocols[1] = "trojan"
        self.assertTrue(self.off(self.inbound))
        self.assertFalse(self.xui.client("1_bob")["enable"])
        self.assertEqual(self.used(), (7, 7))
        self.assertTrue(self.off(self.inbound, delete_accounts))
        self.assertEqual(list(self.xui.inbounds[1]), ["someone"])
        self.assertTrue(self.xui.client("someone")["enable"])

    def test_another_type_without_readable_clients_has_none(self):
        for changes in (
            {"settings": ""},
            {"settings": "{pl4nted"},
            {"settings": {"peers": [1]}},
            {"settings": {"clients": [None, {"email": 5}]}},
        ):
            with (
                self.subTest(changes),
                patch.object(
                    self.xui,
                    "get_inbound",
                    return_value={**reply(1, protocol="wireguard"), **changes},
                ),
            ):
                self.assertTrue(self.off(self.inbound))
                self.assertTrue(self.off(self.inbound, delete_accounts))

    def test_a_bad_traffic_row_stops_nothing(self):
        self.xui.add(1, "1_bob", "1_eve", up=7)
        real = self.xui.get_inbound
        bad = [
            None,
            "pl4nted",
            {"up": 1},
            {"email": ["1_bob"], "up": 1},
            *(
                {"email": "1_bob", "up": up, "down": 0}
                for up in ("7", None, True, -1, 1.5, 2**63, float("nan"), float("inf"))
            ),
        ]
        for row in bad:
            with self.subTest(row):
                self.xui.client("1_eve").update(enable=True, up=7)
                before = self.used("eve")[0]

                def get_inbound(key):
                    obj = real(key)
                    rows = [r for r in obj["clientStats"] if r["email"] != "1_bob"]
                    return {**obj, "clientStats": [row, *rows]}

                with patch.object(self.xui, "get_inbound", get_inbound):
                    self.assertTrue(self.off(self.inbound))
                self.assertFalse(self.xui.client("1_eve")["enable"])
                self.assertEqual(self.used("eve")[0], before + 7)
        self.assertEqual(self.used(), (0, 0))
        with patch.object(
            self.xui, "get_inbound", lambda key: {**real(key), "clientStats": 5}
        ):
            self.assertTrue(self.off(self.inbound))

    def test_only_traffic_of_this_inbound_and_zone_is_counted(self):
        self.db.add(HostZone(id=2, name="z", description="d", max_account=9))
        self.db.commit()
        self.elsewhere(Account, self.eve.id, host_zone_id=2)
        self.xui.add(1, "2_bob", "1_eve", "01_bob", up=7)
        stats = self.xui.get_inbound_client_stats(1)
        with self.locked() as logs:
            self.assertTrue(count_traffic(self.db, self.xui, self.inbound, stats))
        self.assertNotIn("reset", self.xui.names())
        self.assertIn("Inbound 1000: traffic of a client", "".join(logs.output))
        for name in ("bob", "eve"):
            self.assertNotIn(name, "".join(logs.output))
            self.assertEqual(self.used(name), (0, 0))

    def test_an_email_counts_once_per_read(self):
        self.xui.add(1, "1_bob", up=7)
        stats = self.xui.get_inbound_client_stats(1) * 2
        with self.locked():
            self.assertTrue(count_traffic(self.db, self.xui, self.inbound, stats))
        self.assertEqual(self.used(), (7, 7))

    def test_without_a_saved_protocol_nothing_is_compared(self):
        self.elsewhere(Inbound, 1000, settings=None)
        self.db.expire_all()
        self.xui.add(1, "1_bob")
        self.xui.protocols[1] = "trojan"
        self.assertTrue(self.off(self.inbound))
        self.assertFalse(self.xui.client("1_bob")["enable"])


class CountTest(AccountsCase):
    def setUp(self):
        super().setUp()
        self.names = [f"a{number}" for number in range(4)]
        for name in self.names:
            self.add_account(name)
        self.inbound = self.add_inbound()
        self.xui.add(1, *(f"1_{name}" for name in self.names), up=7)

    def count(self):
        stats = self.xui.get_inbound_client_stats(1)
        with self.locked():
            return count_traffic(self.db, self.xui, self.inbound, stats)

    def test_a_dead_host_is_not_asked_for_every_client(self):
        self.xui.hooks["reset"] = lambda: setattr(self.xui, "down", True)
        self.assertFalse(self.count())
        self.assertEqual(self.xui.names(), ["get_inbound", "reset", "status"])

    def test_a_host_that_stalls_on_resets_is_left(self):
        clock, asked = [0.0], []

        def reset(inbound_id, email):
            asked.append(email)
            clock[0] += 25
            return False

        with (
            patch.object(accounts.time, "monotonic", lambda: clock[0]),
            patch.object(self.xui, "reset_client_traffic", reset),
        ):
            self.assertFalse(self.count())
        self.assertEqual(len(asked), 3)  # 75 seconds, and the fourth is left

    def test_one_refused_client_does_not_stop_the_others(self):
        real = self.xui.reset_client_traffic

        def reset(inbound_id, email):
            return email != "1_a1" and real(inbound_id, email)

        with patch.object(self.xui, "reset_client_traffic", reset):
            self.assertFalse(self.count())
        self.assertEqual([self.used(name)[0] for name in self.names], [7, 0, 7, 7])
        self.assertEqual(self.xui.names().count("status"), 1)


class DeleteTest(AccountsCase):
    def setUp(self):
        super().setUp()
        self.add_account("bob")
        self.inbound = self.add_inbound()
        self.xui.add(1, "1_bob", "someone", up=7)

    def test_the_traffic_is_counted_before_the_accounts_go(self):
        self.assertTrue(self.off(self.inbound, delete_accounts))
        self.assertEqual(list(self.xui.inbounds[1]), ["someone"])
        self.assertEqual(self.used(), (7, 7))

    def test_a_client_that_stays_is_not_deleted(self):
        self.xui.hooks["delete"] = lambda: self.xui.skipped.add("1_bob")
        self.assertFalse(self.off(self.inbound, delete_accounts))

    def test_nothing_is_deleted_before_all_are_off(self):
        self.xui.skipped = {"1_bob"}
        self.assertFalse(self.off(self.inbound, delete_accounts))
        self.assertNotIn("delete", self.xui.names())

    def test_the_time_is_checked_right_before_the_delete(self):
        clock = [0.0]

        def turn_off(*args):
            clock[0] = 61
            return ["1_bob"]

        with (
            patch.object(accounts.time, "monotonic", lambda: clock[0]),
            patch.object(accounts, "_turn_off", turn_off),
            self.assertRaises(NotReached),
            self.locked(),
        ):
            delete_accounts(self.db, self.xui, self.inbound, 60)
        self.assertEqual(self.xui.calls, [])

    def test_no_answer_after_the_delete_is_not_finished(self):
        self.xui.after["delete"] = lambda: setattr(self.xui, "down", True)
        with self.assertRaises(NotReached):
            self.off(self.inbound, delete_accounts)


class StillOnTest(AccountsCase):
    def test_both_switches_and_the_same_row(self):
        inbound = self.add_inbound()
        zone = inbound.host.host_zone_id  # the jobs load the host too
        self.db.expunge_all()
        self.assertTrue(still_on(self.db, inbound))
        self.assertFalse(self.db.in_transaction())
        for model, id_, off, on in (
            (Inbound, 1000, {"enable": False}, {"enable": True}),
            (Inbound, 1000, {"enable": None}, {"enable": True}),
            (Inbound, 1000, {"key": 5}, {"key": 1}),
            (Host, 1, {"enable": False}, {"enable": True}),
            (Host, 1, {"host_zone_id": zone + 1}, {"host_zone_id": zone}),
            (Inbound, 1000, {"flow": InboundFlow(VISION)}, {"flow": None}),
        ):
            self.elsewhere(model, id_, **off)
            self.assertFalse(still_on(self.db, inbound), off)
            self.elsewhere(model, id_, **on)
            self.assertTrue(still_on(self.db, inbound))


class JobsTest(AccountsCase):
    """An admin turns the inbound off while a job is at work."""

    JOBS = (
        account_jobs.clean_up_inbounds,
        account_jobs.sync_new_accounts,
        account_jobs.sync_accounts_traffic,
    )

    def setUp(self):
        super().setUp()
        self.bob, self.eve = self.add_account("bob"), self.add_account("eve")
        self.add_inbound()
        # one to enable with traffic to count, and eve is to be added
        self.xui.add(1, "1_bob", enable=False, up=7, uuid=self.bob.uuid)

    def run_quiet(self, job):
        with self.assertLogs("uvicorn.default") as logs:
            accounts.logger.warning("one line at least")
            job()
        self.assertNotIn("pl4nted", "".join(logs.output))
        self.assertFalse(host_lock(1).locked())

    def assert_untouched(self):
        self.assertEqual(set(self.xui.names()), {"get_inbound"})
        self.assertEqual(list(self.xui.inbounds[1]), ["1_bob"])
        self.assertFalse(self.xui.client("1_bob")["enable"])
        self.assertEqual(self.used(), (0, 0))

    def test_the_jobs_work_while_it_is_on(self):
        for job in self.JOBS:
            self.run_quiet(job)
        self.assertEqual(
            [name for name in self.xui.names() if name != "get_inbound"],
            ["enable", "add", "reset"],
        )
        self.assertEqual(self.used(), (7, 7))

    def test_turned_off_while_the_job_reads(self):
        turned_off = (
            lambda: self.switch(False),
            lambda: self.elsewhere(Host, 1, enable=False),
        )
        for job in self.JOBS:
            for turn_off in turned_off:
                with self.subTest(job=job.__name__):
                    self.xui.calls.clear()
                    self.xui.hooks["get_inbound"] = turn_off
                    self.run_quiet(job)
                    self.assert_untouched()
                    self.switch(True)
                    self.elsewhere(Host, 1, enable=True)

    def test_moved_to_another_zone_while_the_job_reads(self):
        zone = self.db.get(Host, 1).host_zone_id
        for job in self.JOBS:
            with self.subTest(job=job.__name__):
                self.xui.calls.clear()
                self.xui.hooks["get_inbound"] = lambda: self.elsewhere(
                    Host, 1, host_zone_id=zone + 1
                )
                self.run_quiet(job)
                self.assert_untouched()
                self.elsewhere(Host, 1, host_zone_id=zone)

    def test_removed_while_the_job_reads(self):
        def remove():
            with Session(self.engine) as other:
                other.query(Inbound).delete()
                other.commit()

        for job in self.JOBS:
            with self.subTest(job=job.__name__):
                self.xui.calls.clear()
                self.xui.hooks["get_inbound"] = remove
                self.run_quiet(job)
                self.assert_untouched()
                self.db.expunge_all()
                self.add_inbound()

    def test_turned_off_between_two_inbounds_of_a_run(self):
        self.add_inbound(2)
        self.xui.add(2, "2_bob", enable=False, up=7, uuid=self.bob.uuid)
        for job in self.JOBS:
            with self.subTest(job=job.__name__):
                self.xui.hooks["get_inbound"] = lambda: self.switch(False, 2000)
                self.run_quiet(job)
                self.switch(True, 2000)
                self.assertEqual(list(self.xui.inbounds[2]), ["2_bob"])
                client = self.xui.client("2_bob")
                self.assertEqual((client["enable"], client["up"]), (False, 7))

    def test_a_host_that_hangs_is_left_and_the_next_one_is_asked(self):
        self.add_inbound(2)
        self.add_host(2)
        self.add_inbound(3, host_id=2)
        dead, real, closed = XUI(self), self.xui, []
        dead.get_inbound = lambda key: dead._call("get_inbound", key)
        dead.down, dead.close = True, lambda: closed.append(1)
        for job in self.JOBS:
            with (
                self.subTest(job=job.__name__),
                patch.object(
                    accounts, "XUI", lambda host, **_: dead if host.id == 1 else real
                ),
            ):
                closed.clear()
                dead.calls.clear()
                real.calls.clear()
                self.run_quiet(job)
                self.assertEqual(dead.names(), ["get_inbound", "status"])
                self.assertEqual(closed, [1])
                self.assertIn(("get_inbound", 3), real.calls)

    def test_one_missing_inbound_does_not_stop_the_next(self):
        self.add_inbound(2)
        self.xui.broken = {1}
        for status in ({}, None):  # None: x-ui refused, but it answered
            self.xui.get_status = lambda: status
            for job in self.JOBS:
                self.xui.calls.clear()
                self.run_quiet(job)
                self.assertIn(("get_inbound", 2), self.xui.calls)

    def test_a_host_that_is_off_is_not_waited_for(self):
        self.elsewhere(Host, 1, enable=False)
        for job in self.JOBS:
            with patch.object(accounts, "host_lock") as lock:
                self.run_quiet(job)
            lock.assert_not_called()

    def test_a_failure_gives_the_lock_back(self):
        for job in self.JOBS:
            self.xui.hooks["get_inbound"] = lambda: 1 / 0
            self.run_quiet(job)

    def test_a_failure_leaves_no_broken_transaction(self):
        def fail(*args, **kwargs):
            self.db.query(Account).first()
            raise RuntimeError("pl4nted")

        for job in self.JOBS[:2]:
            with (
                patch.object(account_jobs, "apply_reply", fail),
                patch.object(self.db, "rollback", wraps=self.db.rollback) as rollback,
            ):
                self.run_quiet(job)
            rollback.assert_called_once()

    def test_no_log_line_holds_the_email_of_a_client(self):
        self.xui.add(1, "1_gone", enable=False, uuid=str(self.eve.uuid))
        with self.assertLogs("uvicorn.default", "DEBUG") as logs:
            for job in self.JOBS:
                job()
        for name in ("bob", "eve", "1_gone"):
            self.assertNotIn(name, "".join(logs.output))

    def test_the_lock_of_one_host_is_free_while_another_is_asked(self):
        self.add_host(2)
        self.add_inbound(2, host_id=2)
        seen = []
        real = self.sign_in

        def sign_in(host, **limits):
            seen.append((host.id, host_lock(3 - host.id).locked()))
            return real(host, **limits)

        with patch.object(accounts, "XUI", sign_in):
            self.run_quiet(account_jobs.sync_accounts_traffic)
        self.assertEqual(sorted(seen), [(1, False), (2, False)])


class WaitingTest(AccountsCase):
    def setUp(self):
        super().setUp()
        self.bob = self.add_account("bob")
        self.add_inbound(enable=False, accounts_off="pending")
        self.xui.add(1, "1_bob", up=7, uuid=self.bob.uuid)
        self.clock = 0.0
        patcher = patch.object(accounts.time, "monotonic", lambda: self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_waiting(self, *args):
        with self.assertLogs("uvicorn.default") as logs:
            accounts.logger.warning("one line at least")
            turn_off_waiting(*args)
        self.assertNotIn("pl4nted", "".join(logs.output))
        self.assertFalse(host_lock(1).locked())
        self.assertFalse(self.db.in_transaction())

    def test_only_the_sign_in_has_the_short_limit(self):
        for setting, expected in ((90, 90), (3, 60)):
            with (
                patch.object(config, "X_UI_REQUEST_TIMEOUT", setting),
                patch.object(accounts, "XUI", side_effect=RuntimeError) as xui,
            ):
                self.run_waiting(1)
            limits = xui.call_args.kwargs
            self.assertEqual(limits["timeout"], expected)
            self.assertEqual(limits["sign_in_timeout"], 4)

    def test_the_sign_in_of_the_other_jobs_has_the_time_of_the_setting(self):
        with (
            patch.object(config, "X_UI_REQUEST_TIMEOUT", 25),
            patch.object(accounts, "XUI", side_effect=RuntimeError) as xui,
            self.assertLogs("uvicorn.default"),
        ):
            account_jobs._get_xui_for_host(self.db, 1, {})
        self.assertEqual(xui.call_args.kwargs["sign_in_timeout"], 25)

    def test_done_is_saved_and_recorded(self):
        account_jobs.turn_off_accounts()
        saved = self.saved()
        self.assertEqual((saved.accounts_off, saved.modified_at), ("done", OLD))
        self.assertEqual(self.used(), (7, 7))
        self.assertEqual(
            self.entries(), [{"inbound_id": 1000, "host_id": 1, "accounts": 1}]
        )

    def test_two_calls_count_once(self):
        # the second one starts while the first signs in
        real, calls = self.sign_in, []

        def sign_in(host, **limits):
            calls.append(1)
            if len(calls) == 1:
                turn_off_waiting(1)
            return real(host, **limits)

        with patch.object(accounts, "XUI", sign_in):
            self.run_waiting()
        self.run_waiting()
        self.assertEqual((len(calls), len(self.entries())), (2, 1))
        self.assertEqual(self.used(), (7, 7))

    def test_after_a_request_it_does_not_wait_long_for_the_lock(self):
        self.add_inbound(2, enable=False, accounts_off="pending")
        with patch.object(accounts, "LOCK_SECONDS", 0.01), host_lock(1):
            turn_off_waiting(1)
        self.assertEqual((self.saved().accounts_off, self.xui.calls), ("pending", []))
        self.run_waiting()
        self.assertEqual(self.saved(2000).accounts_off, "done")

    def test_only_one_run_after_a_request_per_host(self):
        real, calls = self.sign_in, []

        def sign_in(host, **limits):
            calls.append(1)
            turn_off_waiting(1)
            return real(host, **limits)

        with patch.object(accounts, "XUI", sign_in):
            self.run_waiting(1)
        self.assertEqual((len(calls), self.used()), (1, (7, 7)))
        with patch.object(accounts, "GetDB", side_effect=RuntimeError):
            self.assertRaises(RuntimeError, turn_off_waiting, 1)
        self.assertEqual(accounts._asked_now, set())

    def test_a_host_without_a_password_is_done_without_contact(self):
        self.elsewhere(Host, 1, password="", enable=False)
        self.run_waiting()
        self.assertEqual(self.saved().accounts_off, "done")
        self.assertEqual(self.sign_ins, 0)
        with self.assertRaises(XUIAuthenticationError):
            accounts.sign_in(self.saved_host())

    def test_only_what_is_pending_and_off(self):
        self.add_inbound(2, enable=True, accounts_off="pending")
        self.add_inbound(3, enable=False)
        for key in (2, 3):
            self.xui.add(key, f"{key}_bob")
        self.run_waiting()
        self.assertTrue(self.xui.client("2_bob")["enable"])
        self.assertTrue(self.xui.client("3_bob")["enable"])
        self.assertIsNone(self.saved(3000).accounts_off)

    def test_the_inbounds_of_a_host_that_is_off(self):
        self.add_inbound(2, enable=True, accounts_off="pending")
        self.xui.add(2, "2_bob")
        self.elsewhere(Host, 1, enable=False)
        self.run_waiting()
        self.assertFalse(self.xui.client("2_bob")["enable"])
        saved = self.saved(2000)
        self.assertEqual((saved.accounts_off, saved.enable), ("done", True))

    def test_turned_on_before_its_turn(self):
        real = self.sign_in

        def sign_in(host, **limits):
            self.switch(True)
            return real(host, **limits)

        with patch.object(accounts, "XUI", sign_in):
            self.run_waiting()
        self.assertEqual(self.xui.calls, [])

    def test_turned_on_while_the_work_runs_ends_on(self):
        self.xui.hooks["disable"] = lambda: self.switch(True)
        self.run_waiting()
        self.assertEqual((self.saved().accounts_off, self.entries()), (None, []))
        account_jobs.clean_up_inbounds()
        self.assertTrue(self.xui.client("1_bob")["enable"])

    def test_a_host_edited_meanwhile_stays_pending(self):
        self.xui.hooks["disable"] = lambda: self.elsewhere(
            Host, 1, domain="new.example.com", modified_at=EDITED
        )
        self.run_waiting()
        self.assertEqual(self.saved().accounts_off, "pending")
        self.run_waiting()
        self.assertEqual(self.saved().accounts_off, "done")

    def test_a_skipped_client_stays_pending_and_is_tried_soon(self):
        self.xui.skipped = {"1_bob"}
        self.run_waiting()
        self.assertEqual(self.saved().accounts_off, "pending")
        self.xui.skipped = set()
        self.run_waiting()
        self.assertEqual(self.saved().accounts_off, "done")

    def test_one_inbound_that_cannot_be_read_does_not_stop_the_next(self):
        self.add_inbound(2, enable=False, accounts_off="pending")
        self.xui.broken = {1}
        self.run_waiting()
        self.assertEqual(self.saved(1000).accounts_off, "pending")
        self.assertEqual(self.saved(2000).accounts_off, "done")

    def test_a_host_that_hangs_is_asked_once(self):
        self.add_inbound(2, enable=False, accounts_off="pending")
        self.xui.hooks["get_inbound"] = lambda: setattr(self.xui, "down", True)
        self.run_waiting()
        self.assertEqual(self.xui.names(), ["get_inbound", "status"])
        self.assertEqual(list(accounts._failed), [1])

    def test_a_type_that_elora_cannot_sign_in_to_ends_unknown(self):
        self.elsewhere(Host, 1, type=HostType.x_ui_kafka, enable=False)
        self.run_waiting()
        self.assertIsNone(self.saved().accounts_off)
        self.assertEqual((self.sign_ins, self.entries()), (0, []))
        self.assertEqual(self.saved().modified_at, OLD)

    def test_the_wait_grows_to_an_hour(self):
        self.xui.down = True
        for minutes in (1, 2, 4, 8, 16, 32, 60, 60):
            tries = self.sign_ins
            self.run_waiting()
            self.assertEqual(self.sign_ins, tries + 1)
            self.clock += minutes * 60 - 1
            self.run_waiting()
            self.assertEqual(self.sign_ins, tries + 1, minutes)
            self.clock += 1
        self.run_waiting()
        self.assertEqual(self.saved().accounts_off, "pending")

        self.xui.down = False
        self.run_waiting()
        self.assertEqual(self.saved().accounts_off, "pending")
        self.run_waiting(1)
        self.assertEqual(self.saved().accounts_off, "done")
        self.assertEqual(accounts._failed, {})

    def test_a_dead_host_does_not_stop_the_next(self):
        self.add_host(2)
        self.add_inbound(2, host_id=2, enable=False, accounts_off="pending")
        real = self.sign_in

        def sign_in(host, **limits):
            if host.id == 1:
                raise requests.ConnectionError("pl4nted")
            return real(host, **limits)

        with patch.object(accounts, "XUI", sign_in):
            self.run_waiting()
        self.assertEqual(self.saved(2000).accounts_off, "done")
        self.assertEqual(list(accounts._failed), [1])


class FlowTest(AccountsCase):
    def setUp(self):
        super().setUp()
        self.bob, self.eve = self.add_account("bob"), self.add_account("eve")
        self.inbound = self.add_inbound(flow=InboundFlow(VISION), flow_pending=True)
        self.xui.add(1, "1_bob", uuid=self.bob.uuid)
        self.xui.add(1, "1_eve", uuid=self.eve.uuid, flow=VISION)
        self.tcp = True

    def get_inbound(self, key):
        obj = XUI.get_inbound(self.xui, key)
        if obj and not self.tcp:
            obj["streamSettings"] = {"network": "ws", "security": "none"}
        return obj

    def clean_up(self):
        self.db.expire_all()
        with patch.object(self.xui, "get_inbound", self.get_inbound):
            with self.assertLogs("uvicorn.default") as logs:
                accounts.logger.warning("one line at least")
                account_jobs.clean_up_inbounds()
        self.assertNotIn("pl4nted", "".join(logs.output))

    def sent(self):
        return [call[1] for call in self.xui.calls if call[0] == "flow"]

    def flows(self):
        return {email: c["flow"] for email, c in self.xui.inbounds[1].items()}

    def pending(self):
        return self.saved().flow_pending

    def test_set_and_cleared_only_by_the_read_that_proves_it(self):
        self.xui.add(1, "someone", "x_1")
        self.xui.add(1, "1_gone")  # this run deletes it
        self.clean_up()
        self.assertEqual(self.sent(), [("1_bob",)])
        self.assertTrue(self.pending())
        self.clean_up()
        self.assertEqual(len(self.sent()), 1)
        self.assertFalse(self.pending())
        self.assertEqual(self.saved().modified_at, OLD)
        self.assertEqual((self.flows()["someone"], self.flows()["x_1"]), ("", ""))

    def test_an_empty_flow_clears_it_on_the_server(self):
        self.elsewhere(Inbound, 1000, flow=None, modified_at=OLD)
        self.clean_up()
        self.assertEqual(self.sent(), [("1_eve",)])
        self.assertEqual(self.flows(), {"1_bob": "", "1_eve": ""})
        self.clean_up()
        self.assertFalse(self.pending())

    def test_where_x_ui_allows_no_flow_none_is_wanted(self):
        self.tcp = False  # WebSocket instead of TCP with REALITY
        self.clean_up()
        self.assertEqual(self.sent(), [("1_eve",)])
        self.clean_up()
        self.assertFalse(self.pending())

    def test_a_skipped_client_or_a_refusal_keeps_the_flag(self):
        self.xui.skipped = {"1_bob"}
        self.clean_up()
        self.clean_up()
        self.assertTrue(self.pending())
        with patch.object(self.xui, "bulk_set_flow", return_value=False) as refused:
            self.clean_up()
        refused.assert_called_once()
        self.assertTrue(self.pending())

    def test_without_the_flag_nothing_is_compared(self):
        for flag in (None, False):
            self.elsewhere(Inbound, 1000, flow_pending=flag)
            self.clean_up()
        self.assertEqual(self.sent(), [])

    def test_an_unreadable_copy_keeps_the_flag(self):
        self.xui.add(1, "1_bob", uuid=self.bob.uuid, flow=VISION)
        self.clean_up()  # saves a copy
        self.elsewhere(Inbound, 1000, flow_pending=True, flow=None)
        with patch.object(refresh, "settings_of", side_effect=ValueError):
            self.clean_up()
        self.assertEqual(self.sent(), [])
        self.assertTrue(self.pending())

    def test_edited_again_while_the_job_reads(self):
        self.xui.add(1, "1_bob", uuid=self.bob.uuid, flow=VISION)
        # after still_on, before the flag is cleared
        with patch.object(
            accounts,
            "_elora_clients",
            side_effect=lambda *args: self.elsewhere(Inbound, 1000, flow=None) or [],
        ):
            self.clean_up()
        self.assertTrue(self.pending())

    def test_the_host_moved_while_the_job_reads(self):
        self.xui.add(1, "1_bob", uuid=self.bob.uuid, flow=VISION)
        with patch.object(
            accounts,
            "_elora_clients",
            side_effect=lambda *args: self.elsewhere(Host, 1, modified_at=EDITED) or [],
        ):
            self.clean_up()
        self.assertTrue(self.pending())


class FlowEditTest(AccountsCase):
    def edit(self, row, flow, db=None):
        update_inbound(
            db or self.db,
            row,
            InboundModify(id=1000, remark="in", host_id=1, key=1, flow=flow),
        )

    def test_only_another_value_sets_the_flag(self):
        inbound = self.add_inbound()
        for flow, flag in ((None, None), (VISION, True)):
            self.edit(inbound, flow)
            self.assertEqual(self.saved().flow_pending, flag)
        self.elsewhere(Inbound, 1000, flow_pending=False)
        self.db.expire_all()
        self.edit(inbound, VISION)
        self.assertFalse(self.saved().flow_pending)

    def test_the_edit_of_a_picked_inbound_sets_it_too(self):
        inbound = self.add_inbound()
        for flow, flag in ((None, None), (VISION, True)):
            edit_picked(self.db, inbound, PickedInbound(key=1, remark="in", flow=flow))
            self.db.commit()
            self.assertEqual(self.saved().flow_pending, flag)

    def test_a_flag_that_a_job_cleared_meanwhile_is_set_again(self):
        inbound = self.add_inbound(flow_pending=True)
        self.elsewhere(Inbound, 1000, flow_pending=False)
        self.edit(inbound, VISION)
        self.assertTrue(self.saved().flow_pending)


class LogTest(unittest.TestCase):
    """Neither x-ui's reply, nor an address, nor the email of a client."""

    CALLS = (
        ("bulk_disable_clients", ["1_bob"]),
        ("bulk_enable_clients", ["1_bob"]),
        ("bulk_reset_traffic", ["1_bob"]),
        ("bulk_delete_clients", ["1_bob"]),
        ("bulk_add_clients", [{}]),
        ("reset_client_traffic", 1, "1_bob"),
        ("update_client", 1, "1_bob"),
        ("delete_client", 1, None, "1_bob"),
        ("add_client", 1, "1_bob", "pl4nted"),
        ("get_client_stat", "1_bob"),
    )

    def check(self, target, **result):
        for name, *args in self.CALLS:
            api = MHSANAEI.__new__(MHSANAEI)
            api._base_api_url, api._api_token = "http://pl4nted", "pl4nted"
            api._verify_ssl, api._timeout, api._bounded = False, 1, False
            api._session = requests.Session()
            with (
                self.subTest(name=name),
                patch.object(
                    api if target == "_request" else api._session, target, **result
                ),
                self.assertLogs("uvicorn.default", "DEBUG") as logs,
            ):
                accounts.logger.warning("one line at least")
                self.assertFalse(getattr(api, name)(*args))
            for secret in ("pl4nted", "bob"):
                self.assertNotIn(secret, "".join(logs.output))

    def test_a_refusal_and_an_error(self):
        self.check("_request", return_value={"msg": "pl4nted 1_bob"})
        self.check("_request", side_effect=OSError("pl4nted 1_bob"))

    def test_the_path_of_a_request(self):
        response = requests.Response()
        response.status_code = 500
        self.check("request", return_value=response)

    def test_the_log_only_counts_what_x_ui_skipped(self):
        api = MHSANAEI.__new__(MHSANAEI)
        answer = {"success": True, "obj": {"skipped": ["pl4nted"]}}
        with (
            patch.object(api, "_request", return_value=answer),
            self.assertLogs("uvicorn.default") as logs,
        ):
            api.bulk_disable_clients(["1_bob"])
            api.bulk_delete_clients(["1_bob"])
        self.assertEqual("".join(logs.output).count("skipped 1 item(s)"), 2)
        self.assertNotIn("pl4nted", "".join(logs.output))


if __name__ == "__main__":
    unittest.main()

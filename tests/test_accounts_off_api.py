"""Switching hosts and inbounds off and removing them, over HTTP and next to the jobs."""

import threading
from datetime import datetime
from unittest.mock import MagicMock, patch

from fastapi import APIRouter
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import src.hosts.router as hosts_router
import src.middleware.router as middleware
from src.activity.models import ActivityLog
from src.hosts.models import Host, HostZone
from src.inbounds import accounts
from src.inbounds.models import Inbound, InboundConfig
from src.inbounds.router import router as inbound_router
from src.jobs import account_jobs
from tests.asgi import make_app, request
from tests.test_inbound_accounts import EDITED, AccountsCase
from tests.test_inbound_refresh import OLD
from tests.test_inbounds_api import SAVED

VLESS = {**SAVED, "protocol": "vless", "settings": {}}

HOST_FIELDS = "id host_zone_id name domain ip port username api_path enable master type"


class ApiCase(AccountsCase):
    def setUp(self):
        super().setUp()
        InboundConfig.__table__.create(self.engine)
        self.bob = self.add_account("bob")
        self.web = []  # the sessions of the requests
        self.xui.assert_no_transaction = self.assert_no_transaction
        self.routes = APIRouter()
        for router in (
            hosts_router.host_router,
            hosts_router.host_zone_router,
            inbound_router,
            middleware.middleware_router,
        ):
            self.routes.include_router(router)
        patcher = patch.object(hosts_router, "refresh_saved_host")
        patcher.start()
        self.addCleanup(patcher.stop)

    def assert_no_transaction(self, name):
        for session in (self.db, *self.web):
            self.assertFalse(session.in_transaction(), name)

    def add_server_inbound(self, key=1, **values):
        self.add_inbound(key, **{"settings": VLESS, **values})
        self.xui.add(key, f"{key}_bob", "someone", up=7, uuid=self.bob.uuid)

    def call(self, method, path, body=None, status=200, **params):
        session = self.session()
        self.web.append(session)
        app = make_app(self.routes, session)
        with self.assertLogs("uvicorn.default") as logs:
            accounts.logger.warning("one line at least")
            code, answer = request(app, method, f"/api{path}", params, body)
        session.close()
        self.assertEqual(code, status, answer)
        for secret in ("pl4nted", "s3cret"):
            self.assertNotIn(secret, f"{answer} {logs.output}")
        return answer

    def refused(self, code, method, path, **params):
        detail = self.call(method, path, status=409, **params)["detail"]
        self.assertEqual(detail["code"], code)
        return detail["message"]

    def edit_host(self, status=200, **changes):
        saved = self.saved_host()
        body = {name: getattr(saved, name) for name in HOST_FIELDS.split()}
        return self.call("PUT", "/hosts/1", {**body, **changes}, status)

    def edit_inbound(self, id_=1000, **changes):
        saved = self.saved(id_)
        body = {name: getattr(saved, name) for name in ("id", "remark", "key")}
        return self.call(
            "PUT", f"/inbounds/{id_}", {**body, "host_id": 1, "enable": True, **changes}
        )

    def job(self, job):
        with self.assertLogs("uvicorn.default"):
            accounts.logger.warning("one line at least")
            job()

    def is_on(self, email):
        return self.xui.client(email)["enable"]

    def ids(self):
        with Session(self.engine) as db:
            return [row.id for row in db.query(Inbound).order_by(Inbound.id)]

    def actions(self):
        with Session(self.engine) as db:
            return [row.action for row in db.query(ActivityLog).order_by("id")]


class SwitchTest(ApiCase):
    def test_a_host_brings_back_only_what_was_on(self):
        self.add_server_inbound(1)
        self.add_server_inbound(2, enable=False, accounts_off="done")
        self.xui.client("2_bob")["enable"] = False

        answer = self.edit_host(enable=False)
        self.assertEqual(
            (answer["inbounds_on"], answer["accounts_off"]), (1, "pending")
        )
        self.assertFalse(self.is_on("1_bob"))
        self.assertTrue(self.is_on("someone"))
        self.assertEqual(self.used(), (7, 7))
        first = self.saved(1000)
        self.assertEqual(
            (first.enable, first.accounts_off, first.modified_at), (True, "done", OLD)
        )

        answer = self.edit_host(enable=True)
        self.assertEqual((answer["inbounds_on"], answer["accounts_off"]), (1, None))
        self.assertIsNone(self.saved(1000).accounts_off)
        second = self.saved(2000)
        self.assertEqual((second.enable, second.accounts_off), (False, "done"))
        self.job(account_jobs.clean_up_inbounds)
        self.assertTrue(self.is_on("1_bob"))
        self.assertFalse(self.is_on("2_bob"))

    def test_any_edit_of_the_host_tries_again_at_once(self):
        self.add_server_inbound()
        self.xui.down = True
        self.edit_host(enable=False)
        self.assertEqual(self.saved().accounts_off, "pending")
        self.assertIn(1, accounts._failed)
        self.xui.down = False
        self.edit_host(name="Renamed")
        self.assertEqual(self.saved().accounts_off, "done")
        self.assertFalse(self.is_on("1_bob"))

    def test_a_host_turned_on_while_pending_ends_on(self):
        self.add_server_inbound(1)
        self.add_server_inbound(2, enable=False, accounts_off="pending")
        self.xui.down = True
        self.edit_host(enable=False)
        self.xui.down = False
        self.xui.calls.clear()
        self.edit_host(enable=True)
        self.assertEqual(
            (self.saved(1000).accounts_off, self.saved(2000).accounts_off),
            (None, "done"),
        )
        self.assertTrue(self.is_on("1_bob"))
        self.assertFalse(self.is_on("2_bob"))

    def test_an_inbound_off_and_on(self):
        self.add_server_inbound()
        self.assertEqual(self.edit_inbound(enable=False)["accounts_off"], "pending")
        self.assertEqual(self.saved().accounts_off, "done")
        self.assertFalse(self.is_on("1_bob"))
        self.assertIsNone(self.edit_inbound()["accounts_off"])

    def test_an_edit_while_it_is_off_changes_no_state(self):
        self.add_server_inbound(enable=False)
        self.edit_inbound(enable=False, remark="Renamed")
        self.assertIsNone(self.saved().accounts_off)
        self.elsewhere(Host, 1, enable=False)
        self.edit_host(name="Renamed")
        self.edit_inbound(enable=True)  # still off, with its host
        self.assertIsNone(self.saved().accounts_off)
        self.assertEqual(self.xui.calls, [])

    def test_another_server_is_not_done_yet(self):
        off = dict(enable=False, accounts_off="done")
        self.add_server_inbound(1, **off)
        self.add_server_inbound(2, enable=False)
        self.elsewhere(Host, 1, enable=False)
        self.xui.down = True  # so it stays pending
        for change in (
            dict(domain="new.example.com"),
            dict(port=2054),
            dict(api_path="/q/panel/api"),
            dict(master=False),
            dict(master=True),
        ):
            with self.subTest(change):
                self.elsewhere(Inbound, 1000, accounts_off="done", modified_at=OLD)
                self.elsewhere(Inbound, 2000, flow_pending=False)
                self.edit_host(password="n3w", **change)
                self.assertEqual(self.saved(1000).accounts_off, "pending")
                self.assertIsNone(self.saved(2000).accounts_off)
                self.assertEqual(self.saved(1000).modified_at, OLD)
                self.assertTrue(self.saved(2000).flow_pending)
        self.elsewhere(Inbound, 1000, accounts_off="done")
        self.elsewhere(Inbound, 2000, flow_pending=False)
        self.edit_host(name="Renamed")
        self.assertEqual(self.saved(1000).accounts_off, "done")
        self.assertFalse(self.saved(2000).flow_pending)

    def test_a_moved_host_that_stays_on_asks_again_for_what_is_off(self):
        self.add_server_inbound(1, enable=False, accounts_off="done")
        self.add_server_inbound(2)
        self.add_server_inbound(3, enable=False)
        self.xui.down = True  # so it stays pending
        self.edit_host(password="n3w", port=2054)
        self.assertEqual(
            [self.saved(id_).accounts_off for id_ in (1000, 2000, 3000)],
            ["pending", None, None],
        )

    def test_a_moved_host_that_is_off_is_done_again_at_once(self):
        self.add_server_inbound(enable=False, accounts_off="done")
        self.elsewhere(Host, 1, enable=False)
        self.edit_host(password="n3w", port=2054)
        self.assertFalse(self.is_on("1_bob"))
        self.assertEqual(self.saved().accounts_off, "done")

    def test_another_x_ui_inbound_is_not_done_yet(self):
        missing = datetime(2026, 1, 1)
        for state, after in (("done", "pending"), (None, None)):
            self.db.query(Inbound).delete()
            self.db.commit()
            self.add_server_inbound(
                enable=False, accounts_off=state, missing_since=missing
            )
            self.xui.add(7, "7_bob", uuid=self.bob.uuid)
            answer = self.edit_inbound(enable=False, key=7)
            self.assertEqual(answer["accounts_off"], after)
            self.assertEqual(self.is_on("7_bob"), state is None)
            self.assertTrue(self.saved().flow_pending)

    def test_a_host_without_a_password_cannot_be_turned_on(self):
        self.elsewhere(Host, 1, enable=False, password="")
        answer = self.edit_host(400, enable=True)
        self.assertIn("password", answer["detail"])
        self.edit_host(name="Renamed")
        self.assertFalse(self.saved_host().enable)
        self.edit_host(enable=True, password="n3w")
        self.assertTrue(self.saved_host().enable)

    def test_a_new_host_that_is_on_needs_a_password_and_a_zone(self):
        body = dict(
            host_zone_id=1,
            name="New",
            domain="new.example.com",
            port=2053,
            username="admin",
            api_path="",
            enable=True,
            master=True,
        )
        for blank in ("", "  "):
            answer = self.call("POST", "/hosts/", {**body, "password": blank}, 400)
            self.assertEqual(answer["detail"], hosts_router.service.PASSWORD_MISSING)
        self.assertIsNone(self.saved_host(2))
        self.call("POST", "/hosts/", {**body, "password": "n", "host_zone_id": 9}, 404)
        self.call("POST", "/hosts/", {**body, "password": "", "enable": False})
        self.assertFalse(self.saved_host(2).enable)


class AskTest(ApiCase):
    HOST = "/middleware/hosts/1/turn-off-accounts"
    INBOUND = "/middleware/inbounds/1000/turn-off-accounts"

    def test_only_what_is_off(self):
        self.add_server_inbound()
        for path in (self.HOST, self.INBOUND):
            self.call("POST", path, status=409)
        self.assertIsNone(self.saved().accounts_off)
        for path in (self.HOST, self.INBOUND):
            self.call("POST", path.replace("1", "9", 1), status=404)

    def test_a_host_that_was_off_at_the_upgrade(self):
        self.elsewhere(Host, 1, enable=False)
        self.add_server_inbound()
        self.assertEqual(self.call("GET", "/hosts/1")["accounts_off"], "unknown")
        answer = self.call("POST", self.HOST)
        self.assertEqual(answer["accounts_off"], "pending")
        saved = self.saved()
        self.assertEqual((saved.accounts_off, saved.modified_at), ("done", OLD))
        self.assertFalse(self.is_on("1_bob"))
        self.assertIsNone(self.call("GET", "/hosts/1")["accounts_off"])
        self.call("POST", self.HOST)
        self.assertEqual(
            self.actions(), ["host.accounts_off_asked", "inbound.accounts_off"]
        )

    def test_one_inbound(self):
        self.add_server_inbound(1, enable=False)
        self.add_server_inbound(2, enable=False)
        self.assertIsNone(self.call("GET", "/hosts/1")["accounts_off"])
        answer = self.call("POST", self.INBOUND)
        self.assertEqual(answer["accounts_off"], "pending")
        self.assertEqual(self.saved(1000).accounts_off, "done")
        self.assertIsNone(self.saved(2000).accounts_off)
        self.assertTrue(self.is_on("2_bob"))
        self.assertEqual(self.actions()[0], "inbound.accounts_off_asked")

    def test_stop_and_ask_again(self):
        self.add_server_inbound()
        self.xui.down = True
        self.edit_host(enable=False)
        answer = self.call("POST", "/middleware/hosts/1/stop-turning-off")
        self.assertEqual(answer["accounts_off"], "unknown")
        self.assertEqual(self.saved().modified_at, OLD)
        tries = self.sign_ins
        self.job(lambda: accounts.turn_off_waiting(1))
        self.assertEqual(self.sign_ins, tries)
        self.xui.down = False
        self.call("POST", self.HOST)
        self.assertEqual(self.saved().accounts_off, "done")
        self.assertEqual(
            self.actions(),
            [
                "host.edited",
                "host.accounts_off_stopped",
                "host.accounts_off_asked",
                "inbound.accounts_off",
            ],
        )


class RemoveTest(ApiCase):
    def setUp(self):
        super().setUp()
        self.add_server_inbound(1)
        self.add_server_inbound(2)

    def assert_kept(self):
        with Session(self.engine) as db:
            rows = db.query(Inbound).order_by(Inbound.id).all()
            self.assertEqual(
                [(i.id, i.enable, i.accounts_off) for i in rows],
                [(1000, True, None), (2000, True, None)],
            )
            self.assertTrue(db.get(Host, 1).enable)
        self.assertNotIn("inbound.deleted", self.actions())
        self.assertNotIn("host.deleted", self.actions())
        self.assertFalse(accounts.host_lock(1).locked())

    def test_an_inbound(self):
        self.call("DELETE", "/inbounds/1000")
        self.assertEqual(self.ids(), [2000])
        self.assertEqual(list(self.xui.inbounds[1]), ["someone"])
        self.assertEqual(list(self.xui.inbounds[2]), ["2_bob", "someone"])
        self.assertEqual(self.used(), (7, 7))

    def test_a_host_that_is_off_is_cleaned_first(self):
        self.elsewhere(Host, 1, enable=False)
        self.elsewhere(Inbound, 1000, enable=False, accounts_off="done")
        self.call("DELETE", "/hosts/1")
        self.assertIsNone(self.saved_host())
        self.assertEqual(self.ids(), [])
        for key in (1, 2):
            self.assertEqual(list(self.xui.inbounds[key]), ["someone"])
        self.assertEqual(self.used(), (14, 14))

    def test_an_unreachable_server_or_elora_only(self):
        self.xui.down = True
        for path in ("/inbounds/1000", "/hosts/1"):
            message = self.refused("accounts_not_removed", "DELETE", path)
            self.assertIn("Nothing was removed from Elora", message)
            self.assertIn("created again", message)
            self.assert_kept()
        tries = self.sign_ins
        self.call("DELETE", "/inbounds/1000", elora_only=True)
        self.assertEqual(self.ids(), [2000])
        self.call("DELETE", "/hosts/1", elora_only=True)
        self.assertIsNone(self.saved_host())
        self.assertEqual((self.sign_ins, self.xui.calls), (tries, []))

    def test_one_unreadable_inbound_keeps_every_row(self):
        self.xui.broken = {2}
        self.refused("accounts_not_removed", "DELETE", "/hosts/1")
        self.assert_kept()
        self.assertEqual(list(self.xui.inbounds[1]), ["someone"])
        with Session(self.engine) as db:
            (entry,) = db.query(ActivityLog).all()
        self.assertEqual(
            (entry.action, entry.result, entry.details),
            (
                "inbound.clients_deleted",
                "failed",
                {"host_id": 1, "inbound_ids": [1000]},
            ),
        )
        self.job(account_jobs.sync_new_accounts)
        self.assertTrue(self.is_on("1_bob"))

    def test_a_removal_that_works_is_logged_once(self):
        self.call("DELETE", "/inbounds/1000")
        self.call("DELETE", "/inbounds/2000", elora_only=True)
        self.call("DELETE", "/hosts/1", elora_only=True)
        with Session(self.engine) as db:
            rows = db.query(ActivityLog).order_by(ActivityLog.id).all()
        self.assertEqual(
            [(row.action, row.details.get("elora_only")) for row in rows],
            [
                ("inbound.deleted", None),
                ("inbound.deleted", True),
                ("host.deleted", True),
            ],
        )

    def test_a_client_that_stays_keeps_the_row(self):
        self.xui.skipped = {"1_bob"}
        self.refused("accounts_not_removed", "DELETE", "/inbounds/1000")
        self.assert_kept()

    def test_without_inbounds_the_server_is_not_asked(self):
        self.xui.down = True
        self.add_host(2)
        self.call("DELETE", "/hosts/2")
        self.assertEqual(self.sign_ins, 0)
        self.assertIsNone(self.saved_host(2))

    def test_a_change_during_the_removal_keeps_every_row(self):
        def add():
            with Session(self.engine) as other:
                other.add(Inbound(id=9000, host_id=1, key=9, remark="new"))
                other.commit()

        for change, undo in (
            (add, lambda: self.db.query(Inbound).filter_by(id=9000).delete()),
            (
                lambda: self.elsewhere(Inbound, 2000, key=5),
                lambda: self.elsewhere(Inbound, 2000, key=2),
            ),
            (
                lambda: self.elsewhere(
                    Host, 1, domain="new.example.com", modified_at=EDITED
                ),
                lambda: None,
            ),
        ):
            self.xui.add(1, "1_bob")
            self.xui.hooks["delete"] = change
            self.refused("busy", "DELETE", "/hosts/1")
            undo()
            self.db.commit()
            self.assert_kept()

    def test_a_host_that_stays_busy(self):
        delete_clients = "/middleware/inbounds/1000/delete-all-clients"
        with patch.object(accounts, "LOCK_SECONDS", 0.01), accounts.host_lock(1):
            for path in ("/inbounds/1000", "/hosts/1"):
                self.refused("busy", "DELETE", path)
                self.refused("busy", "DELETE", path, elora_only=True)
            self.refused("busy", "POST", delete_clients)
        self.assert_kept()
        self.assertEqual(self.xui.calls, [])

    def test_no_new_step_after_the_time_is_over(self):
        clock = [0.0]

        def pass_time():
            clock[0] += 61

        # an answered reset is still proven and charged
        for call, last in (
            ("get_inbound", "get_inbound"),
            ("bulk_reset", "get_inbound"),
        ):
            with (
                self.subTest(call),
                patch.object(accounts.time, "monotonic", lambda: clock[0]),
            ):
                self.xui.calls.clear()
                self.xui.hooks[call] = pass_time
                message = self.refused("accounts_not_removed", "DELETE", "/hosts/1")
            self.assertIn("in time. Turn it off first", message)
            self.assertEqual(self.xui.names()[-1], last)
            self.assertNotIn("delete", self.xui.names())
            self.assert_kept()
        self.assertEqual(self.used(), (7, 7))

    def test_a_job_that_began_before_adds_nothing(self):
        real = account_jobs.get_inbounds
        for job in (account_jobs.sync_new_accounts, account_jobs.clean_up_inbounds):

            def load_then_delete(**options):
                found = real(**options)
                self.db.commit()
                self.call("DELETE", f"/inbounds/{self.ids()[0]}")
                return found

            with patch.object(account_jobs, "get_inbounds", load_then_delete):
                self.job(job)
        self.assertEqual(self.ids(), [])
        for key in (1, 2):
            self.assertEqual(list(self.xui.inbounds[key]), ["someone"])
        self.assertNotIn("add", self.xui.names())

    def test_a_delete_waits_for_a_turning_off_that_runs(self):
        self.elsewhere(Inbound, 1000, enable=False, accounts_off="pending")
        waits, real = threading.Event(), accounts.host_lock
        delete = threading.Thread(target=self.call, args=("DELETE", "/inbounds/1000"))

        def host_lock(host_id):
            if threading.current_thread() is not main:
                waits.set()  # its transaction has ended by now
            return real(host_id)

        def start():
            delete.start()
            self.assertTrue(waits.wait(10))
            self.assertEqual(self.ids(), [1000, 2000])

        main = threading.current_thread()
        self.xui.hooks["disable"] = start

        def turn_off_and_wait():
            accounts.turn_off_waiting(1)
            # inside: both capture the log, and the first to begin must end last
            delete.join(10)

        with patch.object(accounts, "host_lock", host_lock):
            self.job(turn_off_and_wait)
        self.assertFalse(delete.is_alive())
        self.assertEqual(self.ids(), [2000])
        self.assertEqual(list(self.xui.inbounds[1]), ["someone"])
        self.assertEqual(self.used(), (7, 7))

    def test_a_turning_off_that_waited_for_a_delete_does_nothing(self):
        self.elsewhere(Inbound, 1000, enable=False, accounts_off="pending")
        real = self.sign_in

        def sign_in(host, **limits):
            with patch.object(accounts, "XUI", real):
                self.call("DELETE", "/inbounds/1000")
            self.xui.calls.clear()
            return self.xui

        with patch.object(accounts, "XUI", sign_in):
            self.job(lambda: accounts.turn_off_waiting(1))
        self.assertEqual((self.ids(), self.xui.calls), ([2000], []))

    def test_delete_all_clients_holds_the_lock_and_needs_the_inbound(self):
        path = "/middleware/inbounds/1000/delete-all-clients"
        locked = []

        def remove(key):
            self.assertEqual(xui.call_args.kwargs["timeout"], 20)
            self.assert_no_transaction("remove")
            locked.append(accounts.host_lock(1).locked())
            return True

        xui = MagicMock()
        xui.return_value.__enter__.return_value.api.remove_inbound_clients = remove
        with patch.object(accounts, "XUI", xui):
            self.assertEqual(self.call("POST", path)["result"], "SUCCESS")
            self.assertEqual(locked, [True])
            for paused in (
                dict(missing_since=datetime(2026, 1, 1)),
                dict(missing_since=None, other_protocol="vmess"),
            ):
                self.elsewhere(Inbound, 1000, **paused)
                self.assertIn("x-ui", self.call("POST", path, status=409)["detail"])
        self.assertEqual(len(locked), 1)


class ListTest(ApiCase):
    def test_the_hosts_need_no_query_each(self):
        statements = []
        event.listen(
            self.engine,
            "before_cursor_execute",
            lambda conn, cursor, statement, *rest: statements.append(statement),
        )
        self.add_server_inbound()
        counts = []
        for more in (range(2, 3), range(3, 12)):
            for id_ in more:
                self.db.add(
                    HostZone(id=id_, name=f"z{id_}", description="d", max_account=1)
                )
                self.db.commit()
                self.add_host(id_, host_zone_id=id_)
                self.add_server_inbound(id_, host_id=id_, accounts_off="pending")
            for path, name in (("/hosts/", "hosts"), ("/inbounds/", "inbounds")):
                statements.clear()
                rows = self.call("GET", path)[name]
                states = [row.get("host", row)["accounts_off"] for row in rows]
                self.assertEqual(states.count("pending"), len(rows) - 1)
                counts.append(len(statements))
        self.assertEqual(counts[:2], counts[2:])

    def test_a_zone_with_hosts_stays(self):
        self.assertEqual(
            self.call("DELETE", "/host-zones/1", status=409)["detail"],
            "This zone still has hosts",
        )
        self.assertIsNotNone(self.saved_host())
        self.db.add(HostZone(id=2, name="z", description="d", max_account=1))
        self.db.commit()
        with patch.object(
            hosts_router.service,
            "remove_host_zone",
            side_effect=IntegrityError("pl4nted", None, Exception()),
        ):
            answer = self.call("DELETE", "/host-zones/2", status=409)
        self.assertEqual(answer["detail"], "This zone still has hosts")
        self.call("DELETE", "/host-zones/2")

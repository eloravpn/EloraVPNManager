"""Saving a host and its picked inbounds in one step, over HTTP."""

import unittest
from unittest.mock import patch

from sqlalchemy import event
from sqlalchemy.orm import Session

from src.activity.models import ActivityLog
from src.hosts import save
from src.hosts.models import Host, HostZone
from src.inbounds import accounts, refresh
from src.inbounds.models import Inbound, InboundLink
from src.inbounds.refresh import refresh_host
from src.inbounds.remote import default_flow, is_available, read_inbound
from src.middleware.x_ui import SIGN_IN_MESSAGES
from tests.test_accounts_off_api import ApiCase
from tests.test_inbound_refresh import OLD, reply

VISION = "xtls-rprx-vision"
NEW = dict(
    host_zone_id=1,
    name="New",
    domain="new.example.com",
    port=2096,
    username="root",
    password="n3w",
    api_path="/q/panel/api",
    enable=True,
    master=True,
)
WS = {"network": "ws", "security": "none", "wsSettings": {"path": "/ws"}}


def picked(key, remark=None, **values):
    return {"key": key, "remark": remark or f"Picked {key}", **values}


class SaveCase(ApiCase):
    def setUp(self):
        super().setUp()
        self.rows = [reply(1), reply(2, streamSettings=WS), reply(3, protocol="trojan")]
        self.options = None
        self.read_from = []  # the connections that x-ui was asked with
        self.lists = []
        self.while_reading = lambda: None
        self.xui.list_inbounds = self.list_inbounds
        self.xui.list_options = self.list_options

    def sign_in(self, host, **limits):
        self.read_from.append((host.domain, host.port, host.password))
        return super().sign_in(host, **limits)

    def list_inbounds(self, timeout=None):
        self.assert_no_transaction("list")
        self.lists.append(("list", timeout))
        self.while_reading()
        return None if self.xui.down else self.rows

    def list_options(self, timeout=None):
        self.assert_no_transaction("options")
        self.lists.append(("options", timeout))
        return self.options

    def create(self, *inbounds, status=200, **changes):
        body = {**NEW, "inbounds": list(inbounds), **changes}
        return self.call("POST", "/hosts/", body, status)

    def inbounds_of(self, host_id):
        """By x-ui id, each with its links loaded."""
        with Session(self.engine) as db:
            rows = db.query(Inbound).filter_by(host_id=host_id).order_by(Inbound.key)
            return {row.key: (row, list(row.links))[0] for row in rows}

    def refused_save(self, code, answer):
        self.assertEqual(answer["detail"]["code"], code)
        return answer["detail"]["message"]

    def count(self, model):
        with Session(self.engine) as db:
            return db.query(model).count()

    def log(self):
        with Session(self.engine) as db:
            return [
                (row.action, row.details)
                for row in db.query(ActivityLog).order_by(ActivityLog.id)
            ]


class CreateTest(SaveCase):
    def test_several_at_once(self):
        answer = self.create(
            picked(1, "Fast", flow=VISION),
            picked(2, "Web", flow=VISION),
            picked(3, "Third"),
        )
        self.assertEqual((answer["inbounds_on"], answer["last_error"]), (3, None))
        self.assertIsNotNone(answer["last_contact_at"])
        self.assertEqual(self.read_from, [("new.example.com", 2096, "n3w")])
        rows = self.inbounds_of(answer["id"])
        self.assertEqual(
            [
                (r.remark, r.protocol, r.type.value, r.flow and r.flow.value)
                for r in rows.values()
            ],
            [
                ("Fast", "vless", "vless", VISION),
                ("Web", "vless", "vless", None),  # x-ui allows no flow there
                ("Third", "trojan", "trojan", None),
            ],
        )
        for row in rows.values():
            (link,) = row.links
            self.assertEqual((link.pinned, link.enable), (False, True))
            self.assertEqual((row.enable, row.accounts_off), (True, None))
            self.assertTrue(row.flow_pending)
        self.assertEqual(
            self.log(),
            [("host.created", {"host_id": answer["id"]})]
            + [("inbound.created", {"inbound_id": r.id}) for r in rows.values()],
        )

    def test_all_or_nothing(self):
        self.rows.append(reply(4, settings="{pl4nted"))
        self.rows.append(reply(5, protocol="tuic"))
        settings = {"method": "2022-blake3-aes-128-gcm", "password": "pl4nted"}
        self.rows.append(reply(6, protocol="shadowsocks", settings=settings))
        self.rows.append(reply(7, remark="x" * 70000, listen="1" * 70000))
        for key in (4, 5, 6, 7, 99):
            with self.subTest(key):
                answer = self.create(picked(1), picked(key, "Last one"), status=409)
                message = self.refused_save("inbound_not_available", answer)
                self.assertIn("Last one", message)
        self.assertEqual((self.count(Host), self.count(Inbound)), (1, 0))
        self.assertEqual(self.log(), [])

    def test_not_reached(self):
        self.xui.down = True
        answer = self.create(picked(1), status=409)
        message = self.refused_save("not_reached", answer)
        self.assertEqual(message, "x-ui did not answer.")
        # without inbounds x-ui is not needed
        self.create()
        self.assertEqual(self.sign_ins, 1)
        answer = self.create(
            picked(1), status=409, domain="b.example.com", enable=False, password=""
        )
        message = self.refused_save("not_reached", answer)
        self.assertEqual(message, SIGN_IN_MESSAGES["no_password"])
        self.assertEqual(self.sign_ins, 1)

    def test_the_settings_are_those_of_x_ui_and_a_refresh_finds_no_change(self):
        self.rows[0]["nodeId"] = 4
        self.options = [{"id": 1, "nodeAddress": "node.example.com"}]
        host_id = self.create(picked(1, settings={"port": 1}, type="vmess"))["id"]
        self.assertEqual([name for name, _ in self.lists], ["list", "options"])
        saved = self.inbounds_of(host_id)[1]
        self.assertEqual(saved.settings["address"], "node.example.com")
        self.assertEqual((saved.protocol, saved.settings["port"]), ("vless", 443))
        self.assertNotIn("pl4nted", str(saved.settings))
        self.writes.clear()
        with patch.object(refresh, "XUI", self.sign_in):
            db_host = self.db.get(Host, host_id)
            self.assertEqual(len(db_host.inbounds), 1)
            self.db.commit()
            self.assertIsNone(refresh_host(self.db, db_host))
        self.assertEqual([sql for sql in self.writes if "UPDATE inbound" in sql], [])

    def test_a_node_without_its_address_is_not_saved(self):
        self.rows[0]["nodeId"] = 4
        self.refused_save("not_reached", self.create(picked(1), status=409))
        # its links would lead to the host instead of the node
        for self.options in ([], [{"id": 1}], [{"id": 1, "nodeAddress": " "}]):
            answer = self.create(picked(1), status=409)
            self.refused_save("inbound_not_available", answer)
        self.assertEqual(self.count(Host), 1)

    def test_the_time_for_x_ui_has_an_end(self):
        self.rows[0]["nodeId"] = 4
        self.options = [{"id": 1, "nodeAddress": "node.example.com"}]
        clock = [0.0]

        def pass_time():
            clock[0] += 26

        self.while_reading = pass_time
        with patch.object(refresh.time, "monotonic", lambda: clock[0]):
            self.create(picked(1))
        self.assertEqual(self.lists, [("list", 10), ("options", 4)])

    def test_an_inbound_only_for_its_own_server_is_hidden(self):
        self.rows[0]["listen"] = "127.0.0.1"
        host_id = self.create(picked(1), enable=False)["id"]
        saved = self.inbounds_of(host_id)[1]
        self.assertFalse(saved.links[0].enable)

    def test_accounts_that_x_ui_still_has_are_turned_off(self):
        self.xui.add(1, "1_bob", uuid=self.bob.uuid)
        self.xui.hooks["disable"] = lambda: self.assertEqual(
            self.inbounds_of(2)[1].accounts_off, "pending"
        )
        # the fake server checks the lock of host 1
        with patch.object(
            accounts, "host_lock", lambda id_, real=accounts.host_lock: real(1)
        ):
            host_id = self.create(picked(1), enable=False)["id"]
        self.assertEqual(host_id, 2)
        saved = self.inbounds_of(host_id)[1]
        self.assertEqual((saved.enable, saved.accounts_off), (True, "done"))
        self.assertFalse(self.is_on("1_bob"))

    def test_wrong_requests(self):
        for inbounds in (
            [picked(1), picked(1)],
            [picked(1, " ")],
            [picked(1, "a" * 129)],
            [picked(1, "a\nb")],
            [picked(-1)],
            [picked(1, flow="other")],
            [picked(1, copy_of=99)],
        ):
            with self.subTest(inbounds):
                self.create(*inbounds, status=422)
        for text in (dict(name="a\nb"), dict(username="a\x00b")):
            self.create(status=422, **text)
        for taken in (dict(domain="h1.example.com"), dict(ip="192.0.2.1")):
            answer = self.create(picked(1), status=409, **taken)
            self.assertEqual(answer["detail"], "Host already exists")
        self.assertEqual((self.sign_ins, self.count(Host)), (0, 1))

    def test_a_host_added_meanwhile_is_a_conflict(self):
        self.while_reading = lambda: self.elsewhere(Host, 1, domain=NEW["domain"])
        answer = self.create(picked(1), status=409)
        self.assertEqual(answer["detail"], "Host already exists")
        with patch.object(save, "_taken", return_value=False):
            answer = self.create(picked(1), status=409)
        self.assertEqual(answer["detail"], "Host already exists")
        self.assertEqual((self.count(Host), self.count(Inbound)), (1, 0))

    def test_a_zone_deleted_meanwhile(self):
        def remove():
            with Session(self.engine) as other:
                other.query(HostZone).delete()
                other.commit()

        self.while_reading = remove
        answer = self.create(picked(1), status=404)
        self.assertEqual(answer["detail"], "Host Zone not found")
        self.assertEqual(self.count(Host), 1)

    def test_a_host_deleted_right_after_the_save(self):
        def remove(session):
            if session in self.web:
                with Session(self.engine) as other:
                    other.query(Host).filter_by(domain=NEW["domain"]).delete()
                    other.commit()

        event.listen(Session, "after_commit", remove)
        self.addCleanup(event.remove, Session, "after_commit", remove)
        self.assertEqual(self.create()["name"], "New")
        self.assertEqual(self.count(Host), 1)


class EditTest(SaveCase):
    def setUp(self):
        super().setUp()
        self.add_server_inbound(1)
        self.add_server_inbound(2)

    def add_elsewhere(self, key):
        with Session(self.engine) as other:
            other.add(Inbound(id=9000, host_id=1, key=key, remark="theirs"))
            other.commit()

    def test_without_new_and_removed_ones_x_ui_and_the_lock_are_not_needed(self):
        self.xui.down = True
        with patch.object(accounts, "LOCK_SECONDS", 0.01), accounts.host_lock(1):
            self.edit_host(name="Renamed")
            self.edit_host(inbounds=[picked(1, "Other name", flow=VISION)])
            self.edit_host(inbounds=[])
        self.assertEqual((self.sign_ins, self.ids()), (0, [1000, 2000]))
        first, second = self.saved(1000), self.saved(2000)
        self.assertEqual((first.remark, first.flow.value), ("Other name", VISION))
        self.assertEqual((second.remark, second.modified_at), ("in 2", OLD))
        self.assertNotEqual(first.modified_at, OLD)
        self.assertEqual(
            [row[0] for row in self.log()], ["host.edited", "inbound.edited"]
        )
        self.assertEqual(
            self.log()[1][1]["changed"], {"remark": ["in 1", "Other name"]}
        )

    def test_a_name_of_an_inbound_that_its_host_turns_off(self):
        self.xui.down = True
        self.edit_host(enable=False, inbounds=[picked(1, "Other name")])
        self.assertNotEqual(self.saved(1000).modified_at, OLD)
        self.assertEqual(self.saved(2000).modified_at, OLD)
        self.assertEqual(self.saved(1000).accounts_off, "pending")

    def test_an_unreachable_host_gets_no_new_one(self):
        self.xui.down = True
        answer = self.edit_host(409, name="Renamed", inbounds=[picked(3)])
        self.refused_save("not_reached", answer)
        self.assertEqual((self.saved_host().name, self.ids()), ("Host 1", [1000, 2000]))

    def test_read_at_the_new_address_and_remove_at_the_old(self):
        answer = self.edit_host(
            domain="moved.example.com",
            port=2096,
            password="n3w",
            inbounds=[picked(1), picked(3)],
            removed_inbounds=[2000],
        )
        self.assertEqual(
            self.read_from,
            [("moved.example.com", 2096, "n3w"), ("h1.example.com", 2053, "s3cret")],
        )
        self.assertEqual(answer["inbounds_on"], 2)
        self.assertEqual(list(self.inbounds_of(1)), [1, 3])
        self.assertEqual(list(self.xui.inbounds[2]), ["someone"])
        self.assertTrue(self.is_on("1_bob"))
        self.assertEqual(self.used(), (7, 7))
        self.assertEqual(
            [row[0] for row in self.log()],
            ["host.edited", "inbound.deleted", "inbound.edited", "inbound.created"],
        )
        for secret in ("example.com", "s3cret", "n3w", "/ws", "192.0.2"):
            self.assertNotIn(secret, str(self.log()))

    def test_a_blank_password_reads_with_the_saved_one_only_when_nothing_moved(self):
        self.edit_host(inbounds=[picked(3)])
        self.assertEqual(self.read_from, [("h1.example.com", 2053, "s3cret")])
        answer = self.edit_host(400, port=2096, inbounds=[picked(4)])
        self.assertIn("password again", answer["detail"])
        self.assertEqual(self.sign_ins, 1)

    def test_a_removal_that_fails_changes_nothing(self):
        self.xui.skipped = {"2_bob"}
        answer = self.edit_host(
            409, name="Renamed", inbounds=[picked(3)], removed_inbounds=[2000]
        )
        self.refused_save("accounts_not_removed", answer)
        self.assertEqual((self.saved_host().name, self.ids()), ("Host 1", [1000, 2000]))
        self.assertEqual(self.log(), [])
        self.assertFalse(accounts.host_lock(1).locked())

        self.xui.calls.clear()
        self.edit_host(removed_inbounds=[2000], elora_only=True)
        self.assertEqual((self.ids(), self.xui.calls), ([1000], []))
        with patch.object(accounts, "LOCK_SECONDS", 0.01), accounts.host_lock(1):
            answer = self.edit_host(409, removed_inbounds=[1000], elora_only=True)
        self.refused_save("busy", answer)

    def test_a_save_that_fails_after_the_removal_is_in_the_log(self):
        self.xui.hooks["delete"] = lambda: self.add_elsewhere(3)
        answer = self.edit_host(409, inbounds=[picked(3)], removed_inbounds=[2000])
        self.refused_save("busy", answer)
        self.assertEqual(
            self.log(),
            [("inbound.clients_deleted", {"host_id": 1, "inbound_ids": [2000]})],
        )

    def test_elora_only_is_in_the_log_only_when_used(self):
        self.edit_host(removed_inbounds=[1000])
        self.edit_host(removed_inbounds=[2000], elora_only=True)
        self.assertEqual(
            [("elora_only" in d, d.get("elora_only")) for _, d in self.log()],
            [(False, None), (True, True)],
        )

    def test_the_zone_waits_for_the_last_traffic(self):
        self.db.add(HostZone(id=2, name="z", description="d", max_account=1))
        self.db.commit()
        one = dict(host_zone_id=2, inbounds=[picked(3)], removed_inbounds=[2000])
        for before in (
            lambda: None,
            lambda: self.elsewhere(Host, 1, enable=False)
            or self.elsewhere(Inbound, 1000, accounts_off="pending"),
        ):
            before()
            answer = self.edit_host(409, enable=False, **one)
            self.assertIn("Change the zone later", answer["detail"])
        self.assertEqual((self.sign_ins, self.xui.calls, self.log()), (0, [], []))
        self.assertEqual(self.saved_host().host_zone_id, 1)
        self.elsewhere(Inbound, 1000, accounts_off="done")
        self.edit_host(host_zone_id=2)
        self.edit_host(host_zone_id=1, enable=True)
        self.assertEqual(self.saved_host().host_zone_id, 1)

    def test_wrong_removals(self):
        self.add_host(2)
        self.add_inbound(5, host_id=2)
        for changes in (
            dict(removed_inbounds=[5000]),
            dict(removed_inbounds=[99]),
            dict(removed_inbounds=[2000], inbounds=[picked(2)]),
        ):
            with self.subTest(changes):
                self.edit_host(422, **changes)
        answer = self.edit_host(
            409, domain="h2.example.com", password="n", removed_inbounds=[2000]
        )
        self.assertEqual(answer["detail"], "Host already exists")
        self.edit_host(404, host_zone_id=9, removed_inbounds=[2000])
        self.assertEqual((self.sign_ins, self.ids()), (0, [1000, 2000, 5000]))

    def test_a_new_inbound_that_another_request_added_meanwhile(self):
        self.while_reading = lambda: self.add_elsewhere(3)
        answer = self.edit_host(
            409, name="Renamed", inbounds=[picked(3)], removed_inbounds=[2000]
        )
        self.refused_save("busy", answer)
        self.assertEqual(self.saved_host().name, "Host 1")
        self.assertEqual(self.ids(), [1000, 2000, 9000])
        self.assertEqual(self.xui.calls, [])  # no account was touched

    def test_a_saved_inbound_that_another_request_removed_meanwhile(self):
        def remove():
            with Session(self.engine) as other:
                other.query(Inbound).filter_by(id=1000).delete()
                other.commit()

        for changes in (
            dict(inbounds=[picked(1), picked(3)]),
            dict(inbounds=[picked(3)], removed_inbounds=[1000]),
        ):
            self.while_reading = remove
            self.refused_save("busy", self.edit_host(409, **changes))
            self.assertEqual(self.ids(), [2000])
            self.add_server_inbound(1)
        self.assertEqual(self.xui.calls, [])

    def test_the_edit_uses_the_rows_as_they_are_after_x_ui_answered(self):
        self.while_reading = lambda: (
            self.add_elsewhere(8),
            self.elsewhere(Inbound, 1000, enable=False, accounts_off="done"),
        )
        answer = self.edit_host(enable=False, inbounds=[picked(1), picked(3)])
        self.assertEqual(list(self.inbounds_of(1)), [1, 2, 3, 8])
        self.assertEqual(answer["inbounds_on"], 3)
        first = self.saved(1000)
        self.assertEqual((first.enable, first.accounts_off), (False, "done"))

    def test_a_host_deleted_meanwhile(self):
        def remove():
            with Session(self.engine) as other:
                other.query(Inbound).delete()
                other.query(Host).delete()
                other.commit()

        self.while_reading = remove
        self.edit_host(404, inbounds=[picked(3)])


class CopyTest(SaveCase):
    ADDRESSES = ("h1.example.com", "H1.example.com.", "cdn.example.com", "192.0.2.1")

    def setUp(self):
        super().setUp()
        self.elsewhere(Host, 1, link_address="cdn.example.com")
        self.source = self.add_inbound(
            1, settings=read_inbound(self.rows[0]).params, remark="Source"
        )

    def link(self, **values):
        self.db.add(InboundLink(**{"inbound_id": 1000, "pinned": False, **values}))
        self.db.commit()

    def copy(self, status=200, key=1, copy_of=1000):
        answer = self.create(picked(key, "Copy", copy_of=copy_of), status=status)
        if status == 200:
            return self.inbounds_of(answer["id"])[key].links

    def delete_copy(self):
        self.db.query(InboundLink).filter(InboundLink.inbound_id != 1000).delete()
        self.db.query(Inbound).filter(Inbound.host_id != 1).delete()
        self.db.query(Host).filter(Host.id != 1).delete()
        self.db.commit()

    def test_links_never_lead_to_the_old_server(self):
        for pinned in (False, True):
            for address in self.ADDRESSES:
                with self.subTest(address=address, pinned=pinned):
                    self.db.query(InboundLink).delete()
                    self.link(address=address, domain=address, pinned=pinned)
                    (link,) = self.copy()
                    self.assertEqual((link.address, link.domain), (None, None))
                    self.assertEqual((link.enable, link.pinned), (not pinned, False))
                    preview = self.preview(link.id)
                    self.assertIn("@new.example.com:443?", preview)
                    self.delete_copy()

    def preview(self, link_id):
        with Session(self.engine) as db:
            return db.get(InboundLink, link_id).preview

    def test_overrides_stay_and_an_own_address_is_hidden(self):
        self.link(remark="a", sni="own.example.com", port=8443, domain="label")
        self.link(remark="b", address="front.example.net")
        self.link(remark="c", enable=False, develop=True)
        self.link(remark="Source", port=443, sni="s.example.com", security="reality")
        rows = {link.remark: link for link in self.copy()}
        self.assertEqual(set(rows), {"a", "b", "c", None})
        first = rows["a"]
        self.assertEqual(
            (first.sni, first.port, first.address, first.domain, first.enable),
            ("own.example.com", 8443, None, "label", True),
        )
        self.assertIn("@new.example.com:8443?", self.preview(first.id))
        self.assertEqual(
            (rows["b"].address, rows["b"].enable), ("front.example.net", False)
        )
        self.assertEqual((rows["c"].enable, rows["c"].develop), (False, True))
        last = rows[None]  # as in x-ui, so blank
        self.assertEqual((last.port, last.sni, last.security), (None, None, None))
        self.assertEqual(self.count(InboundLink), 8)

    def test_a_blank_link_that_leads_to_the_old_server_is_hidden(self):
        self.rows[0]["shareAddrStrategy"] = "custom"
        for address in self.ADDRESSES:
            for own in (True, False):  # copied, and the blank one instead
                with self.subTest(address=address, own=own):
                    self.rows[0]["shareAddr"] = address
                    if own:
                        self.link(remark="own", sni="own.example.com")
                    (link,) = self.copy()
                    self.assertEqual(link.remark, "own" if own else None)
                    self.assertIsNone(link.address)
                    self.assertFalse(link.enable)
                    self.assertIn(f"@{address}:443?", self.preview(link.id))
                    self.db.query(InboundLink).delete()
                    self.delete_copy()
        # not a copy, so the admin chose this address in x-ui
        host_id = self.create(picked(1))["id"]
        self.assertTrue(self.inbounds_of(host_id)[1].links[0].enable)

    def test_a_copy_with_the_link_address_of_the_old_host_is_hidden(self):
        self.link(remark="own")
        one = picked(1, copy_of=1000)
        host_id = self.create(one, link_address="cdn.example.com")["id"]
        self.assertFalse(self.inbounds_of(host_id)[1].links[0].enable)

    def test_links_that_name_the_old_server_are_hidden_but_not_changed(self):
        for address in self.ADDRESSES:
            self.link(remark="sni", sni=address)
            self.link(remark="host", network="ws", host=f"a.example.net, {address}")
            self.link(remark="port", address=address, port=8443)
            rows = {link.remark: link for link in self.copy()}
            self.assertEqual([link.enable for link in rows.values()], [False] * 3)
            self.assertEqual(rows["sni"].sni, address)
            self.assertIn(address, rows["host"].host)
            self.assertEqual((rows["port"].address, rows["port"].port), (None, 8443))
            self.db.query(InboundLink).delete()
            self.delete_copy()

    def test_only_the_same_id_type_and_port_is_copied(self):
        self.link(remark="own", sni="own.example.com")
        for key, changes in (
            (1, dict(port=444)),
            (1, dict(protocol="vmess")),
            (3, dict(port=443)),
        ):
            self.rows = [reply(key, **changes)]
            (link,) = self.copy(key=key)
            self.assertEqual((link.remark, link.sni, link.enable), (None, None, True))
            self.delete_copy()

    def test_nothing_to_copy_from(self):
        (link,) = self.copy()
        self.assertEqual((link.remark, link.enable), (None, True))
        self.delete_copy()
        self.link(remark="own", pinned=True)
        self.elsewhere(Inbound, 1000, settings=None)
        (link,) = self.copy()
        self.assertEqual((link.remark, link.enable), (None, True))

    def test_a_link_of_an_internal_inbound_is_hidden(self):
        self.link(remark="own")
        self.rows[0]["listen"] = "127.0.0.1"
        self.assertFalse(self.copy()[0].enable)

    def test_only_from_another_host_and_only_for_new_rows(self):
        self.link(remark="own")
        self.edit_host(422, inbounds=[picked(2, copy_of=1000)])
        self.assertEqual(self.sign_ins, 0)
        self.edit_host(inbounds=[picked(1, copy_of=1000)])
        self.assertEqual(self.count(InboundLink), 1)

    def test_what_is_off_on_the_old_host_is_off_on_the_copy(self):
        self.elsewhere(Inbound, 1000, enable=False)
        with patch.object(accounts, "turn_off_waiting") as turn_off:
            answer = self.create(picked(1, copy_of=1000), picked(2))
        turn_off.assert_called_once_with(answer["id"])
        rows = self.inbounds_of(answer["id"])
        self.assertEqual(
            [(row.enable, row.accounts_off) for row in rows.values()],
            [(False, "pending"), (True, None)],
        )

    def test_the_log(self):
        self.copy()
        action, details = self.log()[0]
        self.assertEqual((action, details["copy_of"]), ("host.copied", 1))
        self.assertEqual(self.log()[1][0], "inbound.created")


class RemoteTest(unittest.TestCase):
    def test_what_a_new_inbound_gets(self):
        tls = {"network": "tcp", "security": "tls"}
        for changes, available, flow in (
            ({}, True, VISION),
            ({"streamSettings": tls}, True, VISION),
            ({"disableFlow": True}, True, None),
            ({"streamSettings": WS}, True, None),
            ({"protocol": "trojan"}, True, None),
            ({"settings": {"encryption": "mlkem"}, "streamSettings": WS}, True, None),
            ({"protocol": "wireguard"}, False, None),
            (
                {"protocol": "shadowsocks", "settings": {"method": "aes-256-gcm"}},
                True,
                None,
            ),
            (
                {"protocol": "shadowsocks", "settings": {"method": "2022-blake3-x"}},
                False,
                None,
            ),
        ):
            with self.subTest(changes):
                params = read_inbound(reply(**changes)).params
                self.assertEqual(is_available(params), available)
                self.assertEqual(default_flow(params), flow)


if __name__ == "__main__":
    unittest.main()

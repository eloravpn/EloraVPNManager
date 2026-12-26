import gzip
import json
import socket
import ssl
import threading
import time
import unittest
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import ANY, MagicMock, call, patch

import requests
from fastapi import HTTPException

from src.admins.schemas import Admin
from src.hosts import check
from src.hosts.check import CustomerAddress, check_host, customer_addresses
from src.hosts.schemas import HostCheckRequest, HostConnection, HostType
from src.inbounds.schemas import InboundNetwork
from src.middleware import bounded, router
from src.middleware.x_ui import MHSANAEI, XUIAuthenticationError

ALL_KEYS = [
    "address",
    "port",
    "https",
    "sign_in",
    "version",
    "xray",
    "inbounds",
    "customer_addresses",
]
FROM_ELORA = ". Checked from the Elora server; customers may see something else."
PATH_MESSAGE = (
    "x-ui did not answer at this path. "
    "Check the panel path; it ends with /panel/api."
)
REDIRECT_MESSAGE = (
    "The panel redirects to another address. "
    "Enter the final address, port and HTTPS setting here."
)
STATUS = {"panelVersion": "3.5.0", "xray": {"state": "running"}}
PLAIN_HTTP_ANSWER = b"HTTP/1.0 400 Bad Request\r\n\r\nbad"
# What x-ui 3.5.0 answers to plain HTTP on its HTTPS port
X_UI_REDIRECT = (
    b"HTTP/0.0 307 Temporary Redirect\r\n"
    b"Location: https://127.0.0.1/\r\nContent-Length: 0\r\n\r\n"
)


def inbound(key, **changes):
    data = {
        "id": key,
        "remark": f"In {key}",
        "protocol": "vless",
        "port": 443,
        "enable": True,
        "settings": {},
        "streamSettings": {},
    }
    data.update(changes)
    return data


def closed_port():
    with socket.create_server(("127.0.0.1", 0)) as server:
        return server.getsockname()[1]


def not_trusted(reason="self signed certificate"):
    error = ssl.SSLCertVerificationError(1, "certificate verify failed")
    error.verify_message = reason
    return error


def certificate(days):
    end = time.gmtime(time.time() + days * 86400 + 3600)
    return {"notAfter": time.strftime("%b %d %H:%M:%S %Y GMT", end)}


class CheckCase(unittest.TestCase):
    def setUp(self):
        patcher = patch("src.middleware.x_ui.logger")
        patcher.start()
        self.addCleanup(patcher.stop)

    def listen(self, answer=None, endless=b"", pause=0.05):
        """A server on 127.0.0.1; without an answer it accepts and stays silent."""
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)
        stop = threading.Event()
        self.addCleanup(stop.set)

        def talk(client):
            with client:
                try:
                    client.recv(65536)
                    if answer:
                        client.sendall(answer)
                    while endless and not stop.wait(pause):
                        client.sendall(endless)
                    if not answer:
                        stop.wait()
                except OSError:
                    pass

        def accept():
            while True:
                try:
                    client, _ = server.accept()
                except OSError:
                    return
                threading.Thread(target=talk, args=(client,), daemon=True).start()

        threading.Thread(target=accept, daemon=True).start()
        return server.getsockname()[1]

    def conn(self, **changes):
        data = dict(
            name="Host",
            ip="127.0.0.1",
            username="admin",
            password="s3cret",
            api_path="/p/panel/api",
        )
        data.update(changes)
        if "port" not in data:
            data["port"] = self.listen(PLAIN_HTTP_ANSWER)
        return HostConnection(**data)

    def limits(self, **seconds):
        for name, value in seconds.items():
            patcher = patch.object(check, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_check(
        self,
        conn=None,
        status=STATUS,
        inbounds=(),
        sign_in_error=None,
        certificate=None,
        selected=None,
        addresses=(),
        on_list=None,
    ):
        self.api = MagicMock()
        self.api.get_status.return_value = status
        self.api.list_inbounds.return_value = (
            list(inbounds) if isinstance(inbounds, tuple) else inbounds
        )
        self.xui = MagicMock(api=self.api)
        with ExitStack() as stack:
            self.xui_class = stack.enter_context(
                patch.object(
                    check, "XUI", return_value=self.xui, side_effect=sign_in_error
                )
            )
            if certificate:
                stack.enter_context(
                    patch.object(check, "_certificate", side_effect=[certificate])
                )
            result = check_host(conn or self.conn(), selected, addresses, on_list)
        self.assertEqual([step.key for step in result.steps], ALL_KEYS)
        self.steps = {s.key: (s.status, s.message) for s in result.steps}
        return result

    def assert_no_worker_is_left(self):
        def workers():
            return [t for t in threading.enumerate() if t.name == "host-check"]

        end = time.monotonic() + 1
        while workers() and time.monotonic() < end:
            time.sleep(0.02)
        self.assertEqual(workers(), [])

    def assert_stops_at(self, key, message, result, skipped="Not checked"):
        index = ALL_KEYS.index(key)
        self.assertEqual(self.steps[key], ("fail", message))
        self.assertFalse(result.ok)
        for step in result.steps[index + 1 :]:
            self.assertEqual((step.status, step.message), ("skipped", skipped))


class HostCheckTest(CheckCase):
    def test_a_healthy_host_is_ok(self):
        conn = self.conn()
        result = self.run_check(conn, inbounds=(inbound(1), inbound(2, enable=False)))
        self.assertTrue(result.ok)
        self.assertRegex(self.steps["port"][1], rf"^Port {conn.port} is open, \d+ ms$")
        self.assertEqual(
            self.steps["https"],
            ("skipped", "HTTPS is off. The password is sent without encryption."),
        )
        for key in ("address", "port", "sign_in", "version", "xray"):
            self.assertEqual(self.steps[key][0], "ok", key)
        self.assertEqual(self.steps["inbounds"], ("ok", "2 inbounds found"))
        self.assertEqual(
            [(i.key, i.remark, i.enable) for i in result.inbounds],
            [(1, "In 1", True), (2, "In 2", False)],
        )
        self.xui.close.assert_called_once_with()

    def test_what_the_form_needs_to_know_about_each_inbound(self):
        tls = {"network": "tcp", "security": "tls"}
        result = self.run_check(
            inbounds=(
                inbound(1, streamSettings=tls),
                inbound(2, listen="127.0.0.1", remark="a\nb" + "x" * 200),
                inbound(3, protocol="wireguard"),
            )
        )
        first, second, third = result.inbounds
        self.assertEqual(
            first.dict(),
            dict(
                key=1,
                remark="In 1",
                protocol="vless",
                port=443,
                enable=True,
                network="tcp",
                security="tls",
                flow="xtls-rprx-vision",
                can_flow=True,
                internal_only=False,
                available=True,
            ),
        )
        self.assertEqual(second.remark, "ab" + "x" * 126)
        self.assertTrue(second.internal_only)
        self.assertEqual((third.available, third.can_flow), (False, False))

    def test_texts_and_ids_that_cannot_be_saved(self):
        stream = {"network": "n\n" + "x" * 200, "security": "s\n" + "x" * 200}
        first, second = self.run_check(
            inbounds=(
                inbound(1, protocol="p\n" + "x" * 200, streamSettings=stream),
                inbound(2147483648),
            )
        ).inbounds
        for value, letter in (
            (first.protocol, "p"),
            (first.network, "n"),
            (first.security, "s"),
        ):
            self.assertEqual(value, letter + "x" * 127)
        self.assertFalse(second.available)

    def test_at_most_500_inbounds(self):
        result = self.run_check(inbounds=[inbound(key) for key in range(1, 503)])
        self.assertEqual(len(result.inbounds), 500)
        self.assertEqual(self.steps["inbounds"], ("ok", "502 inbounds found"))

    # address and port

    def test_an_unknown_address(self):
        for error in (socket.gaierror(), UnicodeError()):
            with patch.object(check.socket, "getaddrinfo", side_effect=error):
                result = self.run_check(self.conn(domain="no.example.com", port=1))
            self.assert_stops_at(
                "address",
                "no.example.com was not found. Check the panel address.",
                result,
            )
            self.xui_class.assert_not_called()

    def test_a_blank_address_is_not_this_server(self):
        result = self.run_check(self.conn(ip="", port=1))
        self.assertEqual(self.steps["address"][0], "fail")
        self.assertFalse(result.ok)

    def test_a_slow_name_lookup_is_not_waited_for(self):
        self.limits(STEP_SECONDS=0.2)
        stop = threading.Event()
        self.addCleanup(stop.set)
        started = time.monotonic()
        with patch.object(
            check.socket, "getaddrinfo", side_effect=lambda *a, **k: stop.wait(5)
        ):
            result = self.run_check(self.conn(domain="slow.example.com", port=1))
        self.assertLess(time.monotonic() - started, 2)
        self.assert_stops_at(
            "address",
            "slow.example.com was not found. Check the panel address.",
            result,
        )

    def test_a_refused_port(self):
        port = closed_port()
        result = self.run_check(self.conn(port=port))
        self.assert_stops_at(
            "port",
            f"127.0.0.1 refused port {port}. "
            "Check the port, and that x-ui is running.",
            result,
        )

    def test_a_port_without_an_answer(self):
        for error in (socket.timeout(), OSError("No route to host")):
            with patch.object(check, "_connect", side_effect=error):
                result = self.run_check(self.conn(port=2053))
            self.assert_stops_at(
                "port", "No answer on port 2053. A firewall may block it.", result
            )

    # https

    def test_a_valid_certificate(self):
        self.run_check(self.conn(master=True), certificate=certificate(60))
        self.assertEqual(
            self.steps["https"], ("ok", "Certificate is valid for 60 more days")
        )

    def test_a_certificate_that_expires_soon_warns(self):
        for days, status in ((13, "warn"), (14, "ok")):
            result = self.run_check(
                self.conn(master=True), certificate=certificate(days)
            )
            self.assertEqual(self.steps["https"][0], status)
            self.assertTrue(result.ok)
            if status == "warn":
                self.assertEqual(
                    self.steps["https"][1], "Certificate expires in 13 days"
                )

    def test_a_self_signed_certificate_only_warns(self):
        message = "Certificate is not trusted: self signed certificate"
        with patch.object(check, "_VERIFY_SSL", False):
            result = self.run_check(self.conn(master=True), certificate=not_trusted())
        self.assertEqual(self.steps["https"], ("warn", message))
        self.assertEqual(self.steps["sign_in"][0], "ok")
        self.assertTrue(result.ok)

        with patch.object(check, "_VERIFY_SSL", True):
            result = self.run_check(self.conn(master=True), certificate=not_trusted())
        self.assert_stops_at("https", message, result)

    def test_a_port_that_does_not_speak_https(self):
        conn = self.conn(master=True)
        result = self.run_check(conn)
        self.assert_stops_at(
            "https",
            f"Port {conn.port} does not speak HTTPS. "
            "Turn HTTPS off, or check the port.",
            result,
        )
        self.xui_class.assert_not_called()

    # sign-in

    def test_a_host_without_a_password_is_not_contacted(self):
        for changes in ({"password": ""}, {"password": " ", "username": "bearer"}):
            result = self.run_check(self.conn(**changes))
            self.assert_stops_at(
                "sign_in",
                "No password is saved for this host. "
                "Enter its password or API token in the host form.",
                result,
            )
            self.xui_class.assert_not_called()

    def test_each_refused_sign_in_has_its_own_message(self):
        conn = self.conn()
        for kind, message in {
            "plain_http": f"Port {conn.port} expects HTTPS. Turn HTTPS on.",
            "path": PATH_MESSAGE,
            "credentials": "x-ui refused the username or password. After several "
            "wrong tries it also blocks correct ones for a while.",
            "two_factor": "This x-ui asks for a two-factor code. "
            "Use an API token instead.",
            "token": "x-ui refused the API token.",
        }.items():
            with self.subTest(kind):
                error = XUIAuthenticationError("raw reply", kind)
                result = self.run_check(conn, sign_in_error=error)
                self.assert_stops_at("sign_in", message, result)

    def test_a_lost_connection_during_sign_in(self):
        error = requests.ConnectionError("raw reply")
        result = self.run_check(sign_in_error=error)
        self.assert_stops_at(
            "sign_in", "x-ui stopped answering during sign-in.", result
        )

    def test_no_status_after_the_login_is_a_wrong_path(self):
        result = self.run_check(status=None)
        self.assert_stops_at("sign_in", PATH_MESSAGE, result)
        self.xui.close.assert_called_once_with()

    def test_https_off_on_an_https_port_says_so(self):
        # the real client against x-ui's own answer, which requests cannot read
        conn = self.conn(port=self.listen(X_UI_REDIRECT))
        for handshake in (certificate(60), not_trusted()):
            with patch.object(check, "_certificate", side_effect=[handshake]):
                result = check_host(conn)
            self.steps = {s.key: (s.status, s.message) for s in result.steps}
            self.assert_stops_at(
                "sign_in", f"Port {conn.port} expects HTTPS. Turn HTTPS on.", result
            )

    # version and Xray

    def test_an_old_version_stops_the_check(self):
        for version in ("3.4.2", "v2.9.10"):
            result = self.run_check(status={**STATUS, "panelVersion": version})
            self.assert_stops_at(
                "version",
                f"x-ui {version.lstrip('v')} is too old. "
                "Elora needs 3.5.0 or newer.",
                result,
            )

    def test_a_new_version_is_ok(self):
        for version in ("3.5.0", "3.10.1", "v4.0.0"):
            self.run_check(status={**STATUS, "panelVersion": version})
            self.assertEqual(self.steps["version"][0], "ok", version)

    def test_a_version_that_cannot_be_read_warns(self):
        for version in (None, "dev+1a2b3c4d", 3, ["3.5.0"]):
            result = self.run_check(status={**STATUS, "panelVersion": version})
            self.assertEqual(
                self.steps["version"],
                (
                    "warn",
                    "x-ui did not report its version. Elora needs 3.5.0 or newer.",
                ),
            )
            self.assertTrue(result.ok)

    def test_a_stopped_xray_warns(self):
        for xray in ({"state": "stop"}, None, "running"):
            result = self.run_check(status={**STATUS, "xray": xray})
            self.assertEqual(
                self.steps["xray"], ("warn", "Xray is not running on this server.")
            )
            self.assertEqual(self.steps["inbounds"][0], "ok")
            self.assertTrue(result.ok)

    # inbounds

    def test_a_selected_inbound_that_is_missing_or_off_is_named(self):
        result = self.run_check(
            inbounds=(inbound(1), inbound(2, enable=False)),
            selected={1: "Fine", 2: "Off one", 7: "Gone", 8: "Lost"},
        )
        self.assertEqual(
            self.steps["inbounds"],
            ("warn", "Not in x-ui: Gone, Lost. Off in x-ui: Off one."),
        )
        self.assertTrue(result.ok)

    def test_an_unreadable_inbound_is_counted_and_the_others_are_listed(self):
        result = self.run_check(
            inbounds=(inbound(1), inbound(2, settings="{"), None, {"id": []}),
            selected={2: "Unreadable"},
        )
        self.assertEqual(self.steps["inbounds"], ("warn", "3 could not be read."))
        self.assertEqual([i.key for i in result.inbounds], [1])

    def test_the_list_is_passed_on_once_and_only_when_it_was_read(self):
        for inbounds, calls in (
            ((inbound(1), "broken"), [call([inbound(1), "broken"])]),
            ((), [call([])]),
            (None, []),
        ):
            on_list = MagicMock()
            self.run_check(inbounds=inbounds, on_list=on_list)
            self.assertEqual(on_list.call_args_list, calls)
        on_list = MagicMock()
        self.run_check(self.conn(password=""), on_list=on_list)
        on_list.assert_not_called()

    def test_no_inbound_list_fails_but_does_not_stop(self):
        result = self.run_check(
            inbounds=None,
            addresses=[CustomerAddress("A", "127.0.0.1", self.listen(), False)],
        )
        self.assertEqual(
            self.steps["inbounds"], ("fail", "x-ui did not return its inbounds.")
        )
        self.assertEqual(self.steps["customer_addresses"][0], "ok")
        self.assertFalse(result.ok)

    # customer addresses

    def test_customer_addresses_that_answer(self):
        self.run_check(
            addresses=[
                CustomerAddress("A", "127.0.0.1", self.listen(), False),
                CustomerAddress("K", "192.0.2.1", 443, True),
            ]
        )
        self.assertEqual(
            self.steps["customer_addresses"],
            (
                "ok",
                "1 addresses answer"
                + FROM_ELORA
                + " 1 UDP addresses cannot be checked.",
            ),
        )

    def test_only_udp_customer_addresses(self):
        self.run_check(addresses=[CustomerAddress("K", "192.0.2.1", 443, True)])
        self.assertEqual(
            self.steps["customer_addresses"],
            ("skipped", "1 UDP addresses cannot be checked."),
        )

    def test_customer_addresses_without_an_answer_are_named(self):
        self.limits(STEP_SECONDS=0.3)
        started = time.monotonic()
        with patch.object(
            check, "_connect", side_effect=self.connect_only_to("127.0.0.1")
        ):
            result = self.run_check(
                addresses=[
                    CustomerAddress("A", "127.0.0.1", 1, False),
                    CustomerAddress("Blank", "", 443, False),
                    *(
                        CustomerAddress(f"S{n}", "192.0.2.1", n, False)
                        for n in range(1, 4)
                    ),
                ]
            )
        self.assertLess(time.monotonic() - started, 0.9)  # side by side
        self.assertEqual(
            self.steps["customer_addresses"],
            (
                "warn",
                "No answer: Blank (:443), S1 (192.0.2.1:1), S2 (192.0.2.1:2), "
                "S3 (192.0.2.1:3)" + FROM_ELORA,
            ),
        )
        self.assertTrue(result.ok)

    def test_an_impossible_customer_port_does_not_hide_the_others(self):
        self.limits(STEP_SECONDS=0.5)
        self.run_check(
            addresses=[
                CustomerAddress("Bad", "127.0.0.1", 70000, False),
                CustomerAddress("A", "127.0.0.1", self.listen(), False),
            ]
        )
        self.assertEqual(
            self.steps["customer_addresses"],
            ("warn", "No answer: Bad (127.0.0.1:70000)" + FROM_ELORA),
        )

    def test_an_ipv6_customer_address_is_tried_without_its_brackets(self):
        with patch.object(check, "_connect") as connect:
            self.run_check(
                addresses=[CustomerAddress("Six", "[2001:db8::1]", 443, False)]
            )
        self.assertEqual(connect.call_args.args[:2], ("2001:db8::1", 443))
        self.assertEqual(self.steps["customer_addresses"][0], "ok")

    def connect_only_to(self, reachable):
        stop = threading.Event()
        self.addCleanup(stop.set)

        def connect(address, port, seconds, family=0):
            if address != reachable:
                stop.wait(5)

        return connect

    # limits and surprises

    def test_a_silent_server_ends_in_time(self):
        self.limits(
            TOTAL_SECONDS=1.5, STEP_SECONDS=0.2, LIST_SECONDS=0.2, START_SECONDS=0.1
        )
        port = self.listen()
        for https, key, message in (
            (
                True,
                "https",
                f"Port {port} does not speak HTTPS. "
                "Turn HTTPS off, or check the port.",
            ),
            (False, "sign_in", "x-ui stopped answering during sign-in."),
        ):
            started = time.monotonic()
            result = check_host(self.conn(port=port, master=https))
            self.assertLess(time.monotonic() - started, 2)
            self.steps = {s.key: (s.status, s.message) for s in result.steps}
            self.assert_stops_at(key, message, result)

    def test_a_server_that_drips_ends_in_time(self):
        self.limits(TOTAL_SECONDS=1.5, STEP_SECONDS=0.2, START_SECONDS=0.1)
        answer = b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\n\r\n"
        conn = self.conn(port=self.listen(answer, endless=b"x"))
        started = time.monotonic()
        result = check_host(conn)
        self.assertLess(time.monotonic() - started, 2)
        self.steps = {s.key: (s.status, s.message) for s in result.steps}
        self.assert_stops_at(
            "sign_in", "x-ui stopped answering during sign-in.", result
        )

    def test_a_server_that_never_stops_sending_leaves_no_thread(self):
        self.limits(TOTAL_SECONDS=1.5, STEP_SECONDS=0.2, START_SECONDS=0.1)
        ok = b"HTTP/1.1 200 OK\r\n"
        for name, https, answer, endless, pause in (
            ("flood", False, ok + b"\r\n", b"x" * 65536, 0),
            ("body", False, ok + b"Content-Length: 100000\r\n\r\n", b"x", 0.02),
            ("header", False, ok + b"X-Long: ", b"x", 0.02),
            ("interim", False, b"", b"HTTP/1.1 100 Continue\r\n\r\n", 0.02),
            ("handshake", True, b"\x16\x03\x03\x40\x00\x02\x00\x3f\xfc", b"x", 0.02),
        ):
            with self.subTest(name):
                conn = self.conn(port=self.listen(answer, endless, pause), master=https)
                result = check_host(conn)
                step = result.steps[2 if https else 3]
                self.assertEqual(step.status, "fail")
                if not https:
                    self.assertEqual(
                        step.message, "x-ui stopped answering during sign-in."
                    )
                self.assert_no_worker_is_left()

    def test_a_reply_over_the_size_limit_is_a_lost_connection(self):
        body = b'{"success": true, "obj": "' + b"x" * 5000 + b'"}'
        answer = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(body)
        with patch.object(bounded, "MAX_REPLY_BYTES", 1000):
            result = check_host(self.conn(port=self.listen(answer + body)))
        self.assertEqual(
            result.steps[3].message, "x-ui stopped answering during sign-in."
        )

    def test_an_inbound_list_that_drips_is_cut_off(self):
        self.limits(LIST_SECONDS=0.2)
        stop = threading.Event()
        self.addCleanup(stop.set)
        api = MagicMock()
        api.get_status.return_value = STATUS
        api.list_inbounds.side_effect = lambda timeout: stop.wait(5)
        with patch.object(check, "XUI", return_value=MagicMock(api=api)):
            result = check_host(self.conn())
        self.assertEqual(result.steps[6].message, "x-ui did not return its inbounds.")

    def test_steps_that_do_not_fit_in_the_time_are_skipped(self):
        self.limits(TOTAL_SECONDS=2.3)
        conn = self.conn()

        def slow(*args, **kwargs):
            time.sleep(0.4)
            return MagicMock(api=MagicMock(get_status=lambda: STATUS))

        with patch.object(check, "XUI", side_effect=slow):
            result = check_host(conn)
        self.assertEqual([s.key for s in result.steps], ALL_KEYS)
        self.assertEqual(result.steps[3].status, "ok")
        for step in result.steps[4:]:
            self.assertEqual(
                (step.status, step.message),
                ("skipped", "Not checked: the server is too slow"),
            )

    def test_requests_get_a_share_of_the_time_left(self):
        self.run_check()
        self.assertEqual(self.xui_class.call_args.kwargs["timeout"], 4)
        self.assertEqual(self.api.list_inbounds.call_args.kwargs["timeout"], 10)
        self.limits(TOTAL_SECONDS=8)
        self.run_check()
        self.assertLessEqual(self.xui_class.call_args.kwargs["timeout"], 8 / 5)
        self.assertLessEqual(self.api.list_inbounds.call_args.kwargs["timeout"], 8)

    def test_an_unexpected_error_fails_its_step_only(self):
        with (
            patch.object(check, "read_inbound", side_effect=RuntimeError("raw s3cret")),
            self.assertLogs(check.logger, "ERROR") as logs,
        ):
            result = self.run_check(
                inbounds=(inbound(1),),
                addresses=[CustomerAddress("A", "127.0.0.1", self.listen(), False)],
            )
        self.assertEqual(
            self.steps["inbounds"], ("fail", "The check failed. See the server log.")
        )
        self.assertEqual(self.steps["customer_addresses"][0], "ok")
        self.assertFalse(result.ok)
        self.assertIn("RuntimeError", logs.output[0])
        self.assertNotIn("raw", "".join(logs.output))

    def test_nothing_secret_is_in_the_result(self):
        secret = inbound(1, settings={"decryption": "pl4nted", "clients": ["pl4nted"]})
        result = self.run_check(
            inbounds=(secret, inbound(2, settings="pl4nted")),
            status={**STATUS, "panelVersion": "pl4nted", "xray": {"state": "pl4nted"}},
        )
        failed = self.run_check(
            sign_in_error=XUIAuthenticationError("s3cret pl4nted", "credentials")
        )
        for body in (result.json(), failed.json()):
            self.assertNotIn("s3cret", body)
            self.assertNotIn("pl4nted", body)

    def test_the_other_x_ui_type_is_only_checked_up_to_https(self):
        result = self.run_check(self.conn(type=HostType.x_ui_kafka))
        self.assertTrue(result.ok)
        for step in result.steps[3:]:
            self.assertEqual((step.status, step.message), ("skipped", "Not checked"))
        self.xui_class.assert_not_called()


class FakePanel(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # keeps the connection, as x-ui does
    endless = None  # the path whose reply never ends
    chunk, pause = b"x" * 65536, 0
    login = True
    token = None  # the only one accepted
    status_code = None  # answers every request
    redirect = None  # (status code, start of the target) for paths below /old
    seen = None  # collects the headers of each request

    def handle_early(self):
        """The answers that do not depend on the path below /p."""
        if self.seen is not None:
            self.seen.append(self.headers)
        if self.redirect and self.path.startswith("/old/"):
            code, target = self.redirect
            self.send_response(code)
            self.send_header("Location", target + self.path[len("/old") :])
        elif self.status_code:
            self.send_response(self.status_code)
        elif self.token and self.headers["Authorization"] != f"Bearer {self.token}":
            self.send_response(401)
        else:
            return False
        self.send_header("Content-Length", "0")
        self.end_headers()
        return True

    def do_GET(self):
        if self.handle_early():
            return
        self.answer(
            {
                "/p/csrf-token": "csrf",
                "/p/panel/api/server/status": STATUS,
                "/p/panel/api/inbounds/list": [inbound(1)],
            }.get(self.path)
        )

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"] or 0))
        if self.handle_early():
            return
        self.answer(
            {"/p/login": "", "/p/getTwoFactorEnable": False}.get(self.path),
            success=self.login or self.path != "/p/login",
        )

    def answer(self, obj, success=True):
        if self.path == self.endless:
            self.send_response(200)
            self.end_headers()
            try:
                while True:
                    self.wfile.write(self.chunk)
                    time.sleep(self.pause)
            except OSError:
                self.close_connection = True
                return
        body = json.dumps({"success": success, "msg": "", "obj": obj}).encode()
        self.send_response(404 if obj is None else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class RealClientTest(CheckCase):
    def panel(self, **settings):
        handler = type("Panel", (FakePanel,), settings)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server.server_port

    def old_path(self, port, **changes):
        return self.conn(port=port, api_path="/old/p/panel/api", **changes)

    def assert_sign_in(self, result, status, message=REDIRECT_MESSAGE):
        self.assertEqual(
            (result.steps[3].status, result.steps[3].message), (status, message)
        )

    def test_a_redirect_that_the_jobs_cannot_use_fails(self):
        for code in (301, 302, 303):
            port = self.panel(redirect=(code, ""))
            for login in ({}, {"username": "bearer"}):
                with self.subTest(code=code, login=login):
                    result = check_host(self.old_path(port, **login))
                    self.assert_sign_in(result, "fail")
                    self.assertEqual(result.steps[4].status, "skipped")

    def test_a_redirect_that_keeps_the_request_warns(self):
        for code in (307, 308):
            port = self.panel(redirect=(code, ""))
            for login in ({}, {"username": "bearer"}):
                with self.subTest(code=code, login=login):
                    result = check_host(self.old_path(port, **login))
                    self.assert_sign_in(result, "warn")
                    self.assertTrue(result.ok)
                    self.assertEqual(result.steps[6].status, "ok")

    def test_a_status_answer_that_redirects_is_reported(self):
        # the login itself is answered directly
        status_path = "/p/panel/api/server/status"
        for code, moved_to, expected in (
            (302, status_path, "fail"),
            (307, status_path, "warn"),
            (302, "/nothing-here", "fail"),
            (307, "/nothing-here", "fail"),
        ):

            def do_GET(panel):
                if panel.path == status_path:
                    panel.send_response(code)
                    panel.send_header("Location", "/moved")
                    panel.send_header("Content-Length", "0")
                    panel.end_headers()
                    return
                if panel.path == "/moved":
                    panel.path = moved_to
                FakePanel.do_GET(panel)

            with self.subTest(code=code, moved_to=moved_to):
                port = self.panel(do_GET=do_GET)
                self.assert_sign_in(check_host(self.conn(port=port)), expected)

    def test_a_redirect_wins_over_the_wrong_advice(self):
        good = self.panel(token="s3cret")
        for name, target in (
            ("another port, so the token is not sent on", f"http://127.0.0.1:{good}"),
            ("a wrong path", "/x"),
        ):
            with self.subTest(name):
                port = self.panel(redirect=(307, target))
                conn = self.old_path(port, username="bearer")
                self.assert_sign_in(check_host(conn), "fail")

    def test_a_refused_password_behind_a_redirect_is_still_named(self):
        port = self.panel(redirect=(307, ""), login=False)
        self.assert_sign_in(
            check_host(self.old_path(port)),
            "fail",
            check.SIGN_IN_MESSAGES["credentials"],
        )

    def test_the_target_of_a_redirect_is_not_logged(self):
        port = self.panel(redirect=(301, "/target.example.com"))
        with patch("src.middleware.x_ui.logger") as log:
            result = check_host(self.old_path(port))
        self.assert_sign_in(result, "fail")
        self.assertNotIn("target.example.com", result.json())
        self.assertIn(REDIRECT_MESSAGE, str(log.error.call_args))
        self.assertNotIn("target.example.com", str(log.mock_calls))

    def test_the_client_of_the_jobs_still_follows_redirects(self):
        port = self.panel(redirect=(307, ""))
        client = MHSANAEI(host=self.old_path(port))
        self.addCleanup(client.close)
        self.assertEqual(client.get_status(), STATUS)
        self.assertEqual(client._session.max_redirects, 30)
        wrong = self.panel(redirect=(307, "/x"))
        with self.assertRaises(XUIAuthenticationError) as raised:
            MHSANAEI(host=self.old_path(wrong))
        self.assertEqual(raised.exception.kind, "path")

    def test_a_redirect_loop_ends_after_three(self):
        for login in ({}, {"username": "bearer"}):
            seen = []
            port = self.panel(redirect=(307, "/old"), seen=seen)
            self.assert_sign_in(check_host(self.old_path(port, **login)), "fail")
            # the first request and three more; a login asks for a CSRF token first
            self.assertEqual(len(seen), 4 if login else 8)

    def test_a_server_error_is_not_a_wrong_path(self):
        port = self.panel(status_code=502)
        for login in ({}, {"username": "bearer"}):
            result = check_host(self.conn(port=port, **login))
            self.assert_sign_in(
                result, "fail", "x-ui stopped answering during sign-in."
            )

    def test_a_compressed_reply_is_refused_unread(self):
        body = gzip.compress(json.dumps({"success": True, "obj": STATUS}).encode())
        head = (
            b"HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\nContent-Length: %d\r\n\r\n"
        )
        port = self.listen(head % len(body) + body)
        with (
            patch.object(
                bounded.BoundedAdapter, "_read", side_effect=AssertionError
            ) as read,
            requests.Session() as session,
        ):
            session.mount("http://", bounded.BoundedAdapter())
            with self.assertRaises(requests.ConnectionError):
                session.get(f"http://127.0.0.1:{port}/", timeout=3)
        read.assert_not_called()
        result = check_host(self.conn(port=port, username="bearer"))
        self.assert_sign_in(result, "fail", "x-ui stopped answering during sign-in.")

    def test_the_client_asks_for_uncompressed_replies(self):
        seen = []
        check_host(self.conn(port=self.panel(seen=seen)))
        self.assertEqual({h["Accept-Encoding"] for h in seen}, {"identity"})

    def test_no_reply_can_go_on_forever(self):
        self.limits(
            TOTAL_SECONDS=4, STEP_SECONDS=0.3, LIST_SECONDS=0.3, START_SECONDS=0.1
        )
        lost = ("fail", "x-ui stopped answering during sign-in.")
        for path, login, key, expected in (
            # both are optional: the login goes on without an answer
            ("/p/csrf-token", True, "sign_in", ("ok", "Signed in")),
            (
                "/p/getTwoFactorEnable",
                False,
                "sign_in",
                ("fail", check.SIGN_IN_MESSAGES["credentials"]),
            ),
            ("/p/login", True, "sign_in", lost),
            ("/p/panel/api/server/status", True, "sign_in", lost),
            (
                "/p/panel/api/inbounds/list",
                True,
                "inbounds",
                ("fail", "x-ui did not return its inbounds."),
            ),
        ):
            with self.subTest(path):
                port = self.panel(endless=path, login=login)
                result = check_host(self.conn(port=port))
                step = result.steps[ALL_KEYS.index(key)]
                self.assertEqual((step.status, step.message), expected)
                self.assert_no_worker_is_left()

    def test_the_end_of_the_check_cuts_off_the_inbound_list(self):
        # the worker's own limit is far away, so only closing the client can end it
        self.limits(LIST_SECONDS=0.3)
        real = MHSANAEI.list_inbounds
        port = self.panel(endless="/p/panel/api/inbounds/list", chunk=b"x", pause=0.02)
        with patch.object(
            MHSANAEI, "list_inbounds", lambda api, timeout: real(api, timeout=60)
        ):
            result = check_host(self.conn(port=port))
            self.assertEqual(
                result.steps[6].message, "x-ui did not return its inbounds."
            )
            self.assert_no_worker_is_left()

    def test_a_request_after_the_close_is_cut_off_at_once(self):
        port = self.panel(endless="/p/csrf-token", chunk=b"x", pause=0.02)
        adapter = bounded.BoundedAdapter()
        with requests.Session() as session:
            session.mount("http://", adapter)
            adapter.close()
            started = time.monotonic()
            with self.assertRaises(requests.RequestException):
                session.get(f"http://127.0.0.1:{port}/p/csrf-token", timeout=3)
        self.assertLess(time.monotonic() - started, 1)

    def names(self, **found):
        """Resolves names to the given addresses; returns the ones connected to.

        A connection to an IPv6 address ends up on 127.0.0.1."""
        real_lookup, real_connect = socket.getaddrinfo, socket.create_connection
        tried = []

        def lookup(host, port, family=0, *args, **kwargs):
            name = str(host).split(".")[0]
            if name not in found:
                return real_lookup(host, port, family, *args, **kwargs)
            rows = [
                (socket.AF_INET6 if ":" in ip else socket.AF_INET, 1, 6, "", (ip, port))
                for ip in found[name]
            ]
            rows = [row for row in rows if family in (0, row[0])]
            if not rows:
                raise socket.gaierror()
            return rows

        def connect(target, *args, **kwargs):
            tried.append(target[0])
            return real_connect(("127.0.0.1", target[1]), *args, **kwargs)

        for name, fake in (("getaddrinfo", lookup), ("create_connection", connect)):
            patcher = patch.object(socket, name, side_effect=fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        return tried

    def test_a_panel_that_the_jobs_cannot_reach_is_not_ok(self):
        tried = self.names(six=["2001:db8::1"])
        port = self.panel()
        result = check_host(self.conn(domain="six.example.com", port=port))
        self.assertFalse(result.ok)
        self.assertEqual(
            result.steps[0].message,
            "six.example.com was not found. Check the panel address.",
        )
        self.assertEqual(tried, [])

    def test_every_panel_connection_uses_the_addresses_of_the_jobs(self):
        tried = self.names(both=["2001:db8::1", "127.0.0.1"])
        port = self.panel()
        for https, last_step in ((False, 6), (True, 2)):
            tried.clear()
            result = check_host(
                self.conn(domain="both.example.com", port=port, master=https)
            )
            self.assertEqual(result.steps[last_step].status, "fail" if https else "ok")
            self.assertEqual(tried, ["127.0.0.1"] * 2)  # port, then client or TLS

    def test_an_ipv6_customer_address_still_counts(self):
        tried = self.names(six=["2001:db8::1"])
        port = self.panel()
        result = check_host(
            self.conn(port=port),
            addresses=[CustomerAddress("Six", "six.example.com", port, False)],
        )
        self.assertEqual(result.steps[7].status, "ok")
        self.assertIn("2001:db8::1", tried)

    def test_a_silent_address_does_not_hide_the_one_that_works(self):
        self.limits(STEP_SECONDS=0.6)
        connect = socket.create_connection
        shares = []

        def silent_first(target, timeout):
            if target[0] == "192.0.2.1":
                shares.append(timeout)
                time.sleep(timeout)
                raise socket.timeout()
            return connect(target, timeout)

        port = self.panel()
        found = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))
            for ip in ("192.0.2.1", "127.0.0.1")
        ]
        real = socket.getaddrinfo
        with (
            patch.object(
                socket,
                "getaddrinfo",
                side_effect=lambda host, *a, **k: (
                    found if host == "panel.example.com" else real(host, *a, **k)
                ),
            ),
            patch.object(bounded.socket, "create_connection", side_effect=silent_first),
        ):
            result = check_host(self.conn(domain="panel.example.com", port=port))
        self.assertTrue(result.ok, result)
        self.assertEqual(result.steps[3].status, "ok")
        self.assertEqual(len(shares), 2)  # the port step and the client
        for share in shares:
            self.assertAlmostEqual(share, 0.3, delta=0.1)

    def test_the_real_client_passes_every_step(self):
        port = self.panel()

        result = check_host(self.conn(port=port), {1: "One"})
        self.assertTrue(result.ok, result)
        self.assertEqual([i.key for i in result.inbounds], [1])

        wrong_path = check_host(self.conn(port=port, api_path="/x/panel/api"))
        self.assertEqual(wrong_path.steps[3].message, PATH_MESSAGE)


def link(address="a.example.com", port=443, **changes):
    data = dict(
        remark=f"{address}:{port}",
        address=address,
        port=port,
        network=InboundNetwork.ws.value,
        enable=True,
        develop=False,
        pinned=True,
        **dict.fromkeys("security sni host path finger_print".split()),
        **dict.fromkeys("alpns pbk sid spx".split()),
    )
    data.update(changes)
    return SimpleNamespace(**data)


def db_host(*links, enable=True, inbound_enable=True):
    row = SimpleNamespace(key=3, remark="Three", enable=inbound_enable, links=links)
    host = SimpleNamespace(
        id=1,
        name="Host",
        domain="panel.example.com",
        ip="192.0.2.10",
        port=2053,
        username="admin",
        password="s3cret",
        api_path="/p/panel/api",
        master=True,
        type=HostType.x_ui_sanaei,
        enable=enable,
        inbounds=[row],
    )
    row.host = host
    for item in links:
        item.inbound = row
    return host


class CustomerAddressesTest(unittest.TestCase):
    def test_only_shown_links_and_each_address_once(self):
        host = db_host(
            link(),
            link(remark="Same again"),
            link(port=8443, network=InboundNetwork.kcp.value),
            link("off.example.com", enable=False),
            link("test.example.com", develop=True),
            link("null.example.com", develop=None),
        )
        self.assertEqual(
            customer_addresses(host),
            [
                ("a.example.com:443", "a.example.com", 443, False),
                ("a.example.com:8443", "a.example.com", 8443, True),
                ("null.example.com:443", "null.example.com", 443, False),
            ],
        )

    def test_nothing_is_shown_for_a_host_or_inbound_that_is_off(self):
        self.assertEqual(customer_addresses(db_host(link(), enable=False)), [])
        self.assertEqual(customer_addresses(db_host(link(), inbound_enable=False)), [])

    def test_the_first_twenty(self):
        host = db_host(*(link(port=n) for n in range(1, 30)))
        self.assertEqual([a.port for a in customer_addresses(host)], [*range(1, 21)])


class EndpointTest(unittest.TestCase):
    def setUp(self):
        self.host = db_host(link())
        self.db = MagicMock()
        for target, name, value in (
            (router.service, "get_host", self.host),
            (router, "check_host", "result"),
        ):
            patcher = patch.object(target, name, return_value=value)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)

    def body(self, **changes):
        data = {
            name: getattr(self.host, name)
            for name in "id name domain ip port username api_path master type".split()
        }
        data.update(changes)
        return HostCheckRequest(**data)

    def post(self, **changes):
        return router.test_unsaved_host_connection(
            self.body(**changes), db=self.db, admin=None
        )

    def test_no_transaction_stays_open_while_x_ui_is_asked(self):
        self.check_host.side_effect = lambda *args, **values: (
            self.db.commit.assert_called_once_with()
        )
        router.test_host_connection(1, db=self.db, admin=None)
        self.db.reset_mock()
        self.post(id=1)
        self.db.reset_mock()
        self.post(id=None, password="n3w")  # the sign-in check opened one
        self.assertEqual(self.check_host.call_count, 3)

    def test_a_saved_host(self):
        result = router.test_host_connection(1, db=MagicMock(), admin=None)
        self.assertEqual(result, "result")
        self.check_host.assert_called_once_with(
            HostConnection.from_orm(self.host),
            {3: "Three"},
            customer_addresses(self.host),
            on_list=ANY,
        )

    def test_an_inbound_that_is_off_in_elora_is_not_looked_for(self):
        self.get_host.return_value = db_host(link(), inbound_enable=False)
        router.test_host_connection(1, db=MagicMock(), admin=None)
        self.assertEqual(self.check_host.call_args.args[1], {})

    def test_an_unknown_host_is_404(self):
        self.get_host.return_value = None
        for call in (
            lambda: router.test_host_connection(9, db=None, admin=None),
            lambda: self.post(id=9),
            lambda: self.post(id=9, password="n3w"),
        ):
            with self.assertRaises(HTTPException) as raised:
                call()
            self.assertEqual(raised.exception.status_code, 404)
        self.check_host.assert_not_called()

    def test_a_blank_password_uses_the_saved_one(self):
        for blank in ({}, {"password": None}, {"password": " "}):
            self.post(name="Renamed", **blank)
            conn = self.check_host.call_args.args[0]
            self.assertIs(type(conn), HostConnection)
            self.assertEqual((conn.name, conn.password), ("Renamed", "s3cret"))

    def test_a_moved_host_needs_the_password_and_nothing_is_contacted(self):
        for change in (
            {"port": 2054},
            {"domain": "x.example.com"},
            {"master": False},
            {"username": " Bearer"},
        ):
            with self.assertRaises(HTTPException) as raised:
                self.post(password="", **change)
            self.assertEqual(raised.exception.status_code, 400)
            self.assertEqual(
                raised.exception.detail,
                "Enter the password again: the panel address, port, path, HTTPS or the "
                "way to sign in changed",
            )
        self.check_host.assert_not_called()

    def test_a_typed_password_is_used(self):
        self.post(port=2054, password="n3w")
        self.assertEqual(self.check_host.call_args.args[0].password, "n3w")
        self.post(id=None, password="n3w")
        self.assertEqual(self.check_host.call_args.args[0].password, "n3w")

    def test_a_new_host_never_gets_a_saved_password(self):
        self.post(id=None)
        self.assertEqual(self.check_host.call_args.args[0].password, "")

    def test_the_request_does_not_print_the_password(self):
        self.assertNotIn("n3w", repr(self.body(password="n3w")))

    def test_both_need_an_owner(self):
        routes = {
            route.path: route
            for route in router.middleware_router.routes
            if route.path.endswith("/test-connection")
        }
        self.assertEqual(len(routes), 2)
        for route in routes.values():
            self.assertIn(
                Admin.get_owner, [d.call for d in route.dependant.dependencies]
            )


if __name__ == "__main__":
    unittest.main()

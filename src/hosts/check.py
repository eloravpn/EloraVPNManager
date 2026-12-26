"""Checks a host step by step and names what is wrong."""

import re
import socket
import ssl
import threading
import time
from concurrent.futures import Future
from concurrent.futures import TimeoutError as CutOff
from functools import partial
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

import requests
from pydantic import BaseModel
from urllib3.util.connection import allowed_gai_family

from src.hosts.models import Host
from src.hosts.schemas import MAX_INBOUNDS, HostConnection, HostType
from src.inbounds.links import is_shown, name_of, values_of
from src.inbounds.remote import (
    UnreadableInbound,
    default_flow,
    is_available,
    read_inbound,
)
from src.inbounds.schemas import InboundNetwork
from src.inbounds.writer import UNSAFE_TEXT, has_flow
from src.logger import logger
from src.middleware.bounded import Cutter, connect
from src.middleware.x_ui import (
    _VERIFY_SSL,
    KEEPING_REDIRECTS,
    SIGN_IN_MESSAGES,
    XUI,
    XUIAuthenticationError,
)

TOTAL_SECONDS = 30
STEP_SECONDS = 4  # one connection or request
LIST_SECONDS = 10
START_SECONDS = 2  # a step does not start with less time left
SIGN_IN_REQUESTS = 5

OLDEST_VERSION = (3, 5, 0)
EXPIRES_SOON_DAYS = 14
MAX_CUSTOMER_ADDRESSES = 20

STEPS = (
    "address",
    "port",
    "https",
    "sign_in",
    "version",
    "xray",
    "inbounds",
    "customer_addresses",
)
STOPPING_STEPS = STEPS[:5]
SANAEI_STEPS = STEPS[3:]

NOT_CHECKED = "Not checked"
Result = Tuple[str, str]  # status and message


class CheckStep(BaseModel):
    key: str
    status: str  # ok, warn, fail, skipped
    message: str


class CheckedInbound(BaseModel):
    key: int
    remark: str
    protocol: str
    port: int
    enable: bool
    network: Optional[str]
    security: str
    flow: Optional[str]  # what a new inbound gets
    can_flow: bool
    internal_only: bool
    available: bool


class HostCheck(BaseModel):
    ok: bool  # no step failed
    steps: List[CheckStep]
    inbounds: List[CheckedInbound] = []


class CustomerAddress(NamedTuple):
    name: str
    address: str
    port: int
    udp: bool


def check_host(
    conn: HostConnection,
    selected: Optional[Dict[int, str]] = None,
    addresses: Sequence[CustomerAddress] = (),
    on_list: Optional[Callable[[List[Any]], None]] = None,
) -> HostCheck:
    """`selected` maps the x-ui id of an inbound to its name in Elora.

    `on_list` gets x-ui's inbounds at the end, only when they were read."""
    check = _Check(conn, selected or {}, addresses)
    steps = []
    skip = ""
    for key in STEPS:
        if not skip and key in SANAEI_STEPS and conn.type is not HostType.x_ui_sanaei:
            skip = NOT_CHECKED
        if not skip and check.left() < START_SECONDS:
            skip = f"{NOT_CHECKED}: the server is too slow"
        if skip:
            steps.append(CheckStep(key=key, status="skipped", message=skip))
            continue
        try:
            status, message = getattr(check, key)()
        except Exception as error:
            logger.error(f"Host check step {key} failed: {type(error).__name__}")
            status, message = "fail", "The check failed. See the server log."
        steps.append(CheckStep(key=key, status=status, message=message))
        if status == "fail" and key in STOPPING_STEPS:
            skip = NOT_CHECKED
    if check.xui:
        check.xui.close()
    if on_list and check.items is not None:
        on_list(check.items)
    return HostCheck(
        ok=all(step.status != "fail" for step in steps),
        steps=steps,
        inbounds=check.found[:MAX_INBOUNDS],
    )


def customer_addresses(db_host: Host) -> List[CustomerAddress]:
    """Where customers connect: the same links as in the subscription."""
    found = {}
    for inbound in db_host.inbounds:
        for link in inbound.links:
            if not is_shown(link):
                continue
            try:
                values = values_of(link)
            except ValueError:  # its saved values cannot be read; /sub leaves it out
                continue
            if values.address and values.port:
                udp = values.network == InboundNetwork.kcp.value
                found.setdefault(
                    (values.address, values.port, udp),
                    CustomerAddress(
                        name_of(link) or "", values.address, values.port, udp
                    ),
                )
    return list(found.values())[:MAX_CUSTOMER_ADDRESSES]


def _start(work: Callable[[], Any]) -> Future:
    """Runs work in a thread that neither the check nor process exit waits for.

    A name lookup has no time limit of its own.
    """
    future = Future()

    def run():
        try:
            future.set_result(work())
        except Exception as error:
            future.set_exception(error)

    threading.Thread(target=run, name="host-check", daemon=True).start()
    return future


def _connect(
    address: str, port: int, seconds: float, family: int = socket.AF_UNSPEC
) -> None:
    connect(address, port, seconds, family).close()


def _certificate(address: str, port: int, seconds: float) -> Dict[str, Any]:
    # the certificates that the x-ui client trusts
    context = ssl.create_default_context(cafile=requests.certs.where())
    cutter = Cutter()
    try:
        with (
            cutter.limit(seconds),
            connect(address, port, seconds, allowed_gai_family()) as raw,
        ):
            cutter.watch(raw)
            with context.wrap_socket(raw, server_hostname=address) as secure:
                return secure.getpeercert()
    finally:
        cutter.close()


def _sign_in(conn: HostConnection, seconds: float) -> Tuple[XUI, Dict[str, Any]]:
    xui = XUI(host=conn, timeout=seconds)
    try:
        status = xui.api.get_status()
        if status is None:
            kind = "redirect" if list(xui.api.redirects) else "path"
            raise XUIAuthenticationError(SIGN_IN_MESSAGES[kind], kind)
        return xui, status
    except Exception:
        xui.close()
        raise


class _Check:
    """One method per step, named after its key."""

    def __init__(
        self,
        conn: HostConnection,
        selected: Dict[int, str],
        addresses: Sequence[CustomerAddress],
    ):
        self.end = time.monotonic() + TOTAL_SECONDS
        self.conn = conn
        self.host = conn.address.strip("[]")  # an IPv6 address has them in a URL
        self.selected = selected
        self.addresses = addresses
        self.xui: Optional[XUI] = None
        self.server_status: Dict[str, Any] = {}
        self.items: Optional[List[Any]] = None
        self.found: List[CheckedInbound] = []

    def left(self) -> float:
        return self.end - time.monotonic()

    def limit(self, seconds: float) -> float:
        return max(0.0, min(seconds, self.left()))

    def address(self) -> Result:
        # the jobs' client may be limited to IPv4, see src/config.py
        lookup = partial(
            socket.getaddrinfo, self.host, self.conn.port, allowed_gai_family()
        )
        try:
            if not self.host:  # an empty name is this server itself
                raise OSError()
            _start(lookup).result(self.limit(STEP_SECONDS))
        except (OSError, UnicodeError, CutOff):
            return "fail", f"{self.host} was not found. Check the panel address."
        return "ok", f"{self.host} was found"

    def port(self) -> Result:
        port, seconds = self.conn.port, self.limit(STEP_SECONDS)
        started = time.monotonic()
        try:
            _start(
                partial(_connect, self.host, port, seconds, allowed_gai_family())
            ).result(seconds)
        except ConnectionRefusedError:
            return (
                "fail",
                f"{self.host} refused port {port}. "
                "Check the port, and that x-ui is running.",
            )
        except (OSError, CutOff):
            return "fail", f"No answer on port {port}. A firewall may block it."
        ms = round((time.monotonic() - started) * 1000)
        return "ok", f"Port {port} is open, {ms} ms"

    def https(self) -> Result:
        if not self.conn.master:
            return (
                "skipped",
                "HTTPS is off. The password is sent without encryption.",
            )
        try:
            certificate = self.handshake()
        except ssl.SSLCertVerificationError as error:
            return (
                "fail" if _VERIFY_SSL else "warn",
                f"Certificate is not trusted: {error.verify_message}",
            )
        except (OSError, CutOff):
            return (
                "fail",
                f"Port {self.conn.port} does not speak HTTPS. "
                "Turn HTTPS off, or check the port.",
            )
        expires = ssl.cert_time_to_seconds(certificate["notAfter"])
        days = int((expires - time.time()) // 86400)
        if days < EXPIRES_SOON_DAYS:
            return "warn", f"Certificate expires in {days} days"
        return "ok", f"Certificate is valid for {days} more days"

    def handshake(self) -> Dict[str, Any]:
        seconds = self.limit(STEP_SECONDS)
        work = partial(_certificate, self.host, self.conn.port, seconds)
        return _start(work).result(seconds)

    def sign_in(self) -> Result:
        if not self.conn.password.strip():
            return (
                "fail",
                "No password is saved for this host. "
                "Enter its password or API token in the host form.",
            )
        seconds = min(STEP_SECONDS, self.left() / SIGN_IN_REQUESTS)
        try:
            self.xui, self.server_status = _start(
                partial(_sign_in, self.conn, seconds)
            ).result(seconds * SIGN_IN_REQUESTS)
            redirects = set(self.xui.api.redirects)
            if redirects:
                # the jobs' POST requests do not get through the other codes
                works = redirects <= KEEPING_REDIRECTS
                return "warn" if works else "fail", SIGN_IN_MESSAGES["redirect"]
            return "ok", "Signed in"
        except XUIAuthenticationError as error:
            kind = error.kind
        except requests.TooManyRedirects:
            kind = "redirect"
        except (OSError, CutOff):
            kind = "unavailable"
        # x-ui answers plain HTTP on its HTTPS port with a redirect that cannot be
        # read, so ask the port itself
        if (
            kind not in ("credentials", "two_factor", "redirect")
            and not self.conn.master
            and self.speaks_https()
        ):
            kind = "plain_http"
        return "fail", SIGN_IN_MESSAGES[kind].format(port=self.conn.port)

    def speaks_https(self) -> bool:
        try:
            self.handshake()
        except ssl.SSLCertVerificationError:
            return True
        except (OSError, CutOff):
            return False
        return True

    def version(self) -> Result:
        # a development build reports its commit instead
        match = re.match(
            r"v?([0-9]{1,4})\.([0-9]{1,4})\.([0-9]{1,4})",
            str(self.server_status.get("panelVersion")),
        )
        if not match:
            return (
                "warn",
                "x-ui did not report its version. Elora needs 3.5.0 or newer.",
            )
        numbers = tuple(map(int, match.groups()))
        version = ".".join(map(str, numbers))
        if numbers < OLDEST_VERSION:
            return (
                "fail",
                f"x-ui {version} is too old. Elora needs 3.5.0 or newer.",
            )
        return "ok", f"x-ui {version}"

    def xray(self) -> Result:
        xray = self.server_status.get("xray")
        if isinstance(xray, dict) and xray.get("state") == "running":
            return "ok", "Xray is running"
        return "warn", "Xray is not running on this server."

    def inbounds(self) -> Result:
        seconds = self.limit(LIST_SECONDS)
        try:
            items = _start(partial(self.xui.api.list_inbounds, timeout=seconds)).result(
                seconds
            )
        except CutOff:
            items = None
        if items is None:
            return "fail", "x-ui did not return its inbounds."
        self.items = items

        unreadable = 0
        for item in items:
            try:
                key, remark, params = read_inbound(item)
            except UnreadableInbound:
                unreadable += 1
                continue
            network, security = params["network"], params["security"]
            texts = {
                "remark": remark,
                "protocol": params["protocol"],
                "network": network,
                "security": security,
            }
            self.found.append(
                CheckedInbound(
                    key=key,
                    port=params["port"],
                    enable=params["enable"],
                    internal_only=params["internal_only"],
                    flow=default_flow(params),
                    can_flow=has_flow(params, network, security),
                    # the ids that PickedInbound takes
                    available=0 <= key <= 2147483647 and is_available(params),
                    # x-ui's texts, and a name that can be saved
                    **{
                        name: text and UNSAFE_TEXT.sub("", text)[:128]
                        for name, text in texts.items()
                    },
                )
            )

        # an inbound that cannot be read is still there
        ids = [item.get("id") for item in items if isinstance(item, dict)]
        off = [inbound.key for inbound in self.found if not inbound.enable]
        problems = []
        for text, keys in (
            ("Not in x-ui", [key for key in self.selected if key not in ids]),
            ("Off in x-ui", [key for key in self.selected if key in off]),
        ):
            if keys:
                names = ", ".join(self.selected[key] or str(key) for key in keys)
                problems.append(f"{text}: {names}.")
        if unreadable:
            problems.append(f"{unreadable} could not be read.")
        if problems:
            return "warn", " ".join(problems)
        return "ok", f"{len(items)} inbounds found"

    def customer_addresses(self) -> Result:
        if not self.addresses:
            return "skipped", NOT_CHECKED
        tcp = [address for address in self.addresses if not address.udp]
        udp = len(self.addresses) - len(tcp)
        not_tried = f"{udp} UDP addresses cannot be checked."
        if not tcp:
            return "skipped", not_tried
        seconds = self.limit(STEP_SECONDS)
        end = time.monotonic() + seconds
        tries = [
            (
                address,
                _start(
                    partial(
                        _connect, address.address.strip("[]"), address.port, seconds
                    )
                ),
            )
            for address in tcp
            if address.address
        ]
        silent = [address for address in tcp if not address.address]
        for address, attempt in tries:
            try:
                attempt.result(max(0.0, end - time.monotonic()))
            except Exception:
                silent.append(address)

        if silent:
            names = ", ".join(f"{a.name} ({a.address}:{a.port})" for a in silent)
            status, message = "warn", f"No answer: {names}"
        else:
            status, message = "ok", f"{len(tcp)} addresses answer"
        message += ". Checked from the Elora server; customers may see something else."
        if udp:
            message += f" {not_tried}"
        return status, message

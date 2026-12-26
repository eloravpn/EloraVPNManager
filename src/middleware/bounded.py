"""Connections that end by themselves, also when the server never stops sending.

A socket timeout only limits the wait for each read.
"""

import socket
import threading
import time
from contextlib import contextmanager
from typing import Iterator, List

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.connection import allowed_gai_family

MAX_REPLY_BYTES = 32 * 1024 * 1024  # an inbound list holds every customer


def connect(address: str, port: int, seconds: float, family: int) -> socket.socket:
    """Shares the time over the addresses of a name, so a silent one does not hide
    one that answers."""
    end = time.monotonic() + seconds
    found = socket.getaddrinfo(address, port, family, socket.SOCK_STREAM)
    targets = list(dict.fromkeys(target[:2] for *_, target in found))
    error = OSError("The name has no address")
    for index, target in enumerate(targets):
        share = (end - time.monotonic()) / (len(targets) - index)
        try:
            sock = socket.create_connection(target, timeout=max(0.01, share))
        except OSError as failure:
            error = failure
            continue
        sock.settimeout(seconds)
        return sock
    raise error


class Cutter:
    """Shuts the connections it watches when their time is up, or on close.

    A worker that was given up on may still be reading, or start another request."""

    def __init__(self):
        self.fired = False
        self._closed = False
        self._handles: List[socket.socket] = []
        self._lock = threading.Lock()

    @contextmanager
    def limit(self, seconds: float) -> Iterator[None]:
        with self._lock:
            self.fired = self._closed
        timer = threading.Timer(seconds, self._cut)
        timer.daemon = True
        timer.start()
        try:
            yield
        finally:
            timer.cancel()
            timer.join()

    def watch(self, sock: socket.socket) -> None:
        # a second handle, because TLS takes over the first one
        handle = sock.dup()
        with self._lock:
            if self.fired:
                self._shut(handle)
            if self._closed:
                handle.close()
            else:
                self._handles.append(handle)

    def close(self) -> None:
        with self._lock:
            self.fired = self._closed = True
            while self._handles:
                handle = self._handles.pop()
                self._shut(handle)
                handle.close()

    def _cut(self) -> None:
        with self._lock:
            self.fired = True
            for handle in self._handles:
                self._shut(handle)

    @staticmethod
    def _shut(handle: socket.socket) -> None:
        try:
            handle.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass  # the server closed it first


class _WatchedConnection:
    """Mixed into urllib3's connection classes."""

    cutter: Cutter

    def _new_conn(self) -> socket.socket:
        sock = connect(self._dns_host, self.port, self.timeout, allowed_gai_family())
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.cutter.watch(sock)
        return sock


class BoundedAdapter(HTTPAdapter):
    """Reads each reply whole, within the timeout of the request and the size cap."""

    def __init__(self):
        self._cutter = Cutter()
        super().__init__()

    def get_connection_with_tls_context(self, *args, **kwargs):
        pool = super().get_connection_with_tls_context(*args, **kwargs)
        if not issubclass(pool.ConnectionCls, _WatchedConnection):
            pool.ConnectionCls = type(
                "WatchedConnection",
                (_WatchedConnection, pool.ConnectionCls),
                {"cutter": self._cutter},
            )
        return pool

    def send(self, request, stream=False, timeout=None, **kwargs):
        # a small compressed reply can expand past the size cap before it is counted
        request.headers["Accept-Encoding"] = "identity"
        with self._cutter.limit(timeout):
            response = super().send(request, stream=True, timeout=timeout, **kwargs)
            try:
                encoding = response.headers.get("Content-Encoding") or "identity"
                if encoding.strip().lower() != "identity":
                    raise requests.ConnectionError("The reply is compressed")
                response._content = self._read(response)
            except Exception:
                response.close()
                raise
        # without a length, a reply that was cut off looks complete
        if self._cutter.fired:
            raise requests.ConnectionError("The reply took too long")
        return response

    def close(self):
        super().close()
        self._cutter.close()

    @staticmethod
    def _read(response: requests.Response) -> bytes:
        body = bytearray()
        for chunk in response.iter_content(16 * 1024):
            body += chunk
            if len(body) > MAX_REPLY_BYTES:
                raise requests.ConnectionError("The reply is too long")
        return bytes(body)

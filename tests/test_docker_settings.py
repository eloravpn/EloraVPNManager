import asyncio
import unittest
from unittest.mock import patch

from src import config
from src.system.router import get_version


class ServerSettingsTest(unittest.TestCase):
    def test_docker_ignores_what_the_panel_saved(self):
        with patch.multiple(
            config,
            UVICORN_HOST="10.0.0.1",
            UVICORN_PORT=9999,
            UVICORN_UDS="/run/elora.sock",
            UVICORN_SSL_CERTFILE="/cert.pem",
            UVICORN_SSL_KEYFILE="/key.pem",
        ):
            s = config.server_settings(in_docker=True, debug=False)
        self.assertEqual(
            (s.host, s.port, s.uds, s.certfile, s.keyfile),
            ("0.0.0.0", 8000, None, None, None),
        )

    def test_debug_in_docker_is_still_reachable(self):
        s = config.server_settings(in_docker=True, debug=True)
        self.assertEqual(s.host, "0.0.0.0")
        self.assertFalse(s.reload)

    def test_debug_outside_docker_stays_local(self):
        s = config.server_settings(in_docker=False, debug=True)
        self.assertEqual(s.host, "127.0.0.1")
        self.assertTrue(s.reload)

    def test_outside_docker_uses_the_saved_settings(self):
        with patch.multiple(
            config,
            UVICORN_HOST="10.0.0.1",
            UVICORN_PORT=9999,
            UVICORN_UDS=" ",
            UVICORN_SSL_CERTFILE="/cert.pem",
            UVICORN_SSL_KEYFILE="/key.pem",
        ):
            s = config.server_settings(in_docker=False, debug=False)
        self.assertEqual(s, ("10.0.0.1", 9999, None, "/cert.pem", "/key.pem", False))


class VersionTest(unittest.TestCase):
    def test_says_whether_docker_manages_the_server(self):
        for in_docker in (True, False):
            with patch.object(config, "IN_DOCKER", in_docker):
                body = asyncio.run(get_version())
            self.assertIs(body["managed_by_docker"], in_docker)


if __name__ == "__main__":
    unittest.main()

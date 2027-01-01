# -*- coding: utf-8 -*-
"""WebSocket Origin/Host 校验与配对失败限流测试。"""
from __future__ import annotations

import json
import logging
import unittest

from aiohttp import web

from src import auth, server


class FakeRequest:
    def __init__(self, remote: str = "192.168.50.20", scheme: str = "https",
                 host: str = "192.168.1.10:8080", origin: str | None = "https://192.168.1.10:8080"):
        self.remote = remote
        self.scheme = scheme
        self.host = host
        self.headers = {}
        if origin is not None:
            self.headers["Origin"] = origin


class FakeWs:
    def __init__(self):
        self.closed = False
        self.sent: list[dict] = []
        self.close_calls: list[tuple[int, bytes]] = []

    async def send_str(self, data: str) -> None:
        self.sent.append(json.loads(data))

    async def close(self, code: int = 1000, message: bytes = b"") -> None:
        self.closed = True
        self.close_calls.append((code, message))


def make_server(allowed_origins: list[str] | None = None) -> server.VobeServer:
    s = server.VobeServer.__new__(server.VobeServer)
    s.cfg = {
        "pair_code": "111111",
        "security": {
            "allowed_origins": list(allowed_origins or []),
            "cert_host": "vobe.local",
            "rotate_pair_code_after_pairing": False,
        },
        "audio": {},
        "mouse": {},
        "ime": {},
        "web": {},
    }
    s.logger = logging.getLogger("vobe-test-ws-security")
    s._clients = {}
    s._ws_conns = {}
    s._default_input_enabled = False
    s._audio_owner = None
    s._audio_recording_id = 0
    s._audio_started_at = None
    s._lan_ip = lambda: "192.168.1.10"  # type: ignore[method-assign]
    return s


class WsOriginTests(unittest.IsolatedAsyncioTestCase):
    def test_same_origin_allowed_and_cross_origin_rejected(self):
        s = make_server()
        self.assertTrue(s._ws_origin_allowed(FakeRequest()))
        self.assertFalse(s._ws_origin_allowed(FakeRequest(
            origin="https://evil.example")))
        self.assertFalse(s._ws_origin_allowed(FakeRequest(
            origin="http://192.168.1.10:8080")))
        self.assertFalse(s._ws_origin_allowed(FakeRequest(
            origin="https://192.168.1.10:9999")))
        self.assertFalse(s._ws_origin_allowed(FakeRequest(origin="null")))

    def test_missing_origin_allowed_for_non_browser_clients(self):
        s = make_server()
        self.assertTrue(s._ws_origin_allowed(FakeRequest(origin=None)))

    def test_untrusted_host_rejected_for_dns_rebinding(self):
        s = make_server()
        req = FakeRequest(host="evil.example:8080", origin="https://evil.example:8080")
        self.assertFalse(s._ws_origin_allowed(req))
        self.assertFalse(s._ws_origin_allowed(FakeRequest(host="192.168.1.10:8080/evil")))
        self.assertFalse(s._ws_origin_allowed(FakeRequest(host="192.168.1.99:8080")))

    def test_allowed_origins_exact_match(self):
        s = make_server(["https://app.example.com"])
        self.assertTrue(s._ws_origin_allowed(FakeRequest(
            host="192.168.1.10:8080", origin="https://app.example.com")))
        self.assertTrue(s._ws_origin_allowed(FakeRequest(
            host="192.168.1.10:8080", origin="https://app.example.com/")))
        self.assertFalse(s._ws_origin_allowed(FakeRequest(
            host="192.168.1.10:8080", origin="https://app.example.com.evil.com")))

    def test_custom_allowed_host_can_be_used_as_vobe_host(self):
        s = make_server(["https://vobe.example:8443"])
        self.assertTrue(s._ws_origin_allowed(FakeRequest(
            host="vobe.example:8443", origin="https://vobe.example:8443")))
        self.assertFalse(s._ws_origin_allowed(FakeRequest(
            host="vobe.example:8443", origin="https://evil.example")))

    async def test_ws_handler_rejects_bad_origin_before_upgrade(self):
        s = make_server()
        with self.assertRaises(web.HTTPForbidden):
            await s.ws_handler(FakeRequest(origin="https://evil.example"))


class AuthRateLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_per_connection_failures_close_socket_at_limit(self):
        s = make_server()
        ws = FakeWs()
        key = 101
        s._clients[key] = {"peer": "192.168.50.20", "authed": False}
        session = auth.AuthSession("111111")
        for i in range(server.WS_AUTH_MAX_FAILURES_PER_CONN):
            await s._handle_text(ws, session, json.dumps({"type": "auth", "code": "000000"}), key)
            if i < server.WS_AUTH_MAX_FAILURES_PER_CONN - 1:
                self.assertFalse(ws.closed)
            self.assertFalse(ws.sent[-1]["ok"])
        self.assertTrue(ws.closed)
        self.assertEqual(ws.close_calls[-1][0], 4003)

    async def test_ip_block_after_threshold_returns_429(self):
        s = make_server()
        for i in range(server.WS_AUTH_MAX_FAILURES_PER_IP):
            key = 200 + i
            s._clients[key] = {"peer": "10.0.0.9", "authed": False}
            s._record_auth_failure(key, "10.0.0.9")
        self.assertGreater(s._auth_block_remaining("10.0.0.9"), 0)
        req = FakeRequest(
            remote="10.0.0.9", scheme="http", host="127.0.0.1:8080",
            origin="http://127.0.0.1:8080",
        )
        with self.assertRaises(web.HTTPTooManyRequests):
            await s.ws_handler(req)

    async def test_successful_auth_resets_failure_state(self):
        s = make_server()
        ws = FakeWs()
        key = 301
        s._clients[key] = {"peer": "192.168.50.21", "authed": False}
        session = auth.AuthSession("111111")
        await s._handle_text(ws, session, json.dumps({"type": "auth", "code": "000000"}), key)
        self.assertIn(key, s._auth_conn_failures)
        await s._handle_text(ws, session, json.dumps({"type": "auth", "code": "111111"}), key)
        self.assertTrue(session.authenticated)
        self.assertTrue(ws.sent[-1]["ok"])
        self.assertNotIn(key, s._auth_conn_failures)
        self.assertNotIn("192.168.50.21", s._auth_fail_by_peer)


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""/api/status、/api/local/status、/api/debug 三层状态与访问控制测试。"""
from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp import web

from src import server


class FakeRequest:
    def __init__(self, remote: str):
        self.remote = remote


class FakeAudio:
    def stats(self) -> dict:
        return {"frames": 3, "active": False}


class FakeRt:
    def status(self) -> dict:
        return {"enabled": True, "running": False, "device": "CABLE Input", "error": ""}


class FakeBackend:
    platform_name = "windows"
    display_name = "Windows"


def make_status_server() -> tuple[server.VobeServer, dict[str, int]]:
    s = server.VobeServer.__new__(server.VobeServer)
    s.cfg = {
        "pair_code": "123456",
        "host": "0.0.0.0",
        "port": 8080,
        "title": "ignored",
        "audio": {
            "format": "webm_opus",
            "sample_rate": 16000,
            "channels": 1,
            "save_enabled": False,
            "save_path": "secret_recordings",
            "rt_output_enabled": True,
            "output_device_keyword": "CABLE Input",
            "input_device_keyword": "CABLE Output",
            "auto_switch_input": True,
            "secret_audio_key": "should-not-leak",
        },
        "mouse": {
            "sensitivity": 1.2,
            "wheel_ratio": 1.5,
            "inertia": True,
            "secret_mouse_key": "should-not-leak",
        },
        "ime": {
            "voice_trigger": "custom",
            "voice_mode": "hold",
            "voice_hotkey": "ctrl+win",
            "secret_ime_key": "should-not-leak",
        },
        "web": {"title": "VOBE", "shortcuts": [{"key": "ctrl", "label": "Ctrl"}]},
    }
    s.backend = FakeBackend()
    s.logger = SimpleNamespace()
    s.audio = FakeAudio()
    s.rt_output = FakeRt()
    s._ws_count = 2
    s._connect_started_at = None
    s._audio_owner = None
    s._ws_conns = {}
    s._audio_recording_id = 0
    s._audio_started_at = None
    s._audio_peak = 0.12
    s._audio_peak_at = 0.0
    s._default_input_enabled = True
    s._default_input_switched = False
    s._default_input_message = "等待切换"
    s._permission_ok = True
    s._permission_message = "权限就绪"
    s._discovery = SimpleNamespace(enabled=False, running=False)
    s._last_instruction = "Ctrl+C"
    s._last_instruction_time = "12:00:00"
    s._cert_pair = ("/tmp/certs/cert.pem", "/tmp/certs/key.pem")
    s._tls_bound = True
    s._cert_error = ""
    s._startup_error = ""
    s._startup_log = ["started"]
    s._entry_marks = ["entry"]
    s._cert_debug = ["cert debug"]
    s._clients = {
        1: {"peer": "192.168.1.50", "since": "12:00:00", "authed": True},
        2: {"peer": "192.168.1.99", "since": "12:00:01", "authed": False},
    }

    calls = {"routing": 0, "driver": 0, "lan": 0}

    def fake_routing():
        calls["routing"] += 1
        return {
            "output_keyword": "CABLE Input",
            "output_device": "CABLE Input",
            "output_running": False,
            "output_enabled": True,
            "output_error": "",
            "input_keyword": "CABLE Output",
            "current_input": "麦克风",
            "input_switched": False,
            "auto_switch_input": True,
        }

    def fake_driver():
        calls["driver"] += 1
        return {"state": "ready", "name": "VB-Cable", "message": "就绪"}

    def fake_lan_ip():
        calls["lan"] += 1
        return "192.168.1.10"

    s._audio_routing_state = fake_routing  # type: ignore[method-assign]
    s.driver_status = fake_driver  # type: ignore[method-assign]
    s._lan_ip = fake_lan_ip  # type: ignore[method-assign]
    return s, calls


class StatusSplitTests(unittest.IsolatedAsyncioTestCase):
    async def test_public_status_is_minimal_and_whitelisted(self):
        s, calls = make_status_server()
        resp = await s.status_handler(FakeRequest("192.168.1.50"))
        data = json.loads(resp.body.decode("utf-8"))

        self.assertEqual(data["version"], server.APP_VERSION)
        self.assertEqual(data["platform"], "windows")
        self.assertEqual(data["platform_display"], "Windows")
        self.assertEqual(data["title"], "VOBE")
        self.assertEqual(data["connected"], 1)
        self.assertIn("audio_uplink", data)
        self.assertEqual(data["default_input"], {"enabled": True, "switched": False})
        self.assertEqual(set(data["mouse"]), {"sensitivity", "wheel_ratio", "inertia"})
        self.assertEqual(set(data["ime"]), {"voice_trigger", "voice_mode", "voice_hotkey"})
        self.assertEqual(
            set(data["audio"]),
            {"format", "sample_rate", "channels", "save_enabled", "rt_output_enabled",
             "stats", "rt_output", "level"},
        )
        self.assertNotIn("secret_audio_key", data["audio"])
        self.assertNotIn("save_path", data["audio"])
        self.assertNotIn("secret_mouse_key", data["mouse"])
        self.assertNotIn("secret_ime_key", data["ime"])

        for key in (
            "pair_code", "audio_routing", "audio_driver", "platform_permission",
            "config_path", "base_dir", "startup_log", "startup_error", "entry_marks",
            "cert_debug", "cert_dir", "cert_pair", "has_cert", "tls_bound",
            "host", "port", "lan_ip", "https_enabled", "clients", "last_instruction",
            "last_instruction_time", "discovery", "server_id",
        ):
            self.assertNotIn(key, data)

        # 手机端公开状态不应触发本机诊断和平台 CLI / 驱动枚举
        self.assertEqual(calls, {"routing": 0, "driver": 0, "lan": 0})

    async def test_local_status_contains_dashboard_fields_without_debug_fields(self):
        s, calls = make_status_server()
        resp = await s.local_status_handler(FakeRequest("127.0.0.1"))
        data = json.loads(resp.body.decode("utf-8"))

        self.assertEqual(data["pair_code"], "123456")
        self.assertTrue(data["has_cert"])
        self.assertNotIn("cert_pair", data)
        self.assertEqual(data["audio_routing"]["current_input"], "麦克风")
        self.assertEqual(data["audio_driver"]["name"], "VB-Cable")
        self.assertEqual(data["discovery"], {"enabled": False, "running": False})
        self.assertEqual(data["last_instruction"], "Ctrl+C")
        self.assertEqual(data["lan_ip"], "192.168.1.10")
        self.assertEqual(data["platform_permission"]["message"], "权限就绪")
        self.assertEqual(data["default_input"]["message"], "等待切换")
        self.assertEqual(data["default_input"]["keyword"], "CABLE Output")
        self.assertEqual(data["audio"]["output_device_keyword"], "CABLE Input")
        self.assertEqual(data["audio"]["input_device_keyword"], "CABLE Output")
        self.assertNotIn("save_path", data["audio"])
        self.assertNotIn("secret_audio_key", data["audio"])

        for key in ("clients", "config_path", "base_dir", "cert_dir", "cert_pair",
                    "cert_debug", "startup_log", "entry_marks", "server_id"):
            self.assertNotIn(key, data)
        self.assertEqual(calls, {"routing": 1, "driver": 1, "lan": 1})

    async def test_local_and_debug_reject_remote_requests(self):
        s, calls = make_status_server()
        remote = FakeRequest("192.168.1.50")
        for handler in (s.local_status_handler, s.debug_handler):
            with self.assertRaises(web.HTTPForbidden) as ctx:
                await handler(remote)
            self.assertEqual(ctx.exception.status, 403)
        self.assertEqual(calls, {"routing": 0, "driver": 0, "lan": 0})

    async def test_debug_contains_deep_diagnostics_only_for_localhost(self):
        s, _ = make_status_server()
        with patch("src.server.config.CONFIG_PATH", "/tmp/config.json"), \
             patch("src.server.config.BASE_DIR", "/tmp/base"), \
             patch("src.server.config.CERT_DIR", "/tmp/certs"):
            resp = await s.debug_handler(FakeRequest("127.0.0.1"))
        data = json.loads(resp.body.decode("utf-8"))
        self.assertEqual(data["config_path"], "/tmp/config.json")
        self.assertEqual(data["base_dir"], "/tmp/base")
        self.assertEqual(data["cert_dir"], "/tmp/certs")
        self.assertEqual(data["cert_debug"], ["cert debug"])
        self.assertEqual(data["clients"][0]["peer"], "192.168.1.50")
        self.assertEqual(data["startup_log"], ["started"])
        self.assertEqual(data["entry_marks"], ["entry"])
        self.assertTrue(data["has_cert"])


class DashboardDiagnosticsTests(unittest.TestCase):
    def test_build_diagnostics_uses_has_cert_and_cert_error(self):
        from src.dashboard import VobeDashboard

        d = VobeDashboard.__new__(VobeDashboard)
        d.cfg = {"port": 8080}
        d.status = {
            "platform": "windows",
            "host": "0.0.0.0",
            "port": 8080,
            "connected": 0,
            "pair_code": "123456",
            "https_enabled": True,
            "has_cert": True,
            "tls_bound": True,
            "cert_error": "",
            "startup_error": "",
            "discovery": {"enabled": False, "running": False},
            "audio": {"save_enabled": False, "stats": {"frames": 0}, "level": {"peak": 0},
                      "rt_output": {"enabled": True, "device": "CABLE Input"}},
            "audio_uplink": {"active": False},
            "default_input": {"enabled": False, "switched": False},
            "platform_permission": {"ok": True},
            "audio_driver": {"state": "ready", "name": "VB-Cable"},
            "last_instruction": "—",
        }
        items = d._build_diagnostics()
        by_id = {item["id"]: item for item in items}
        self.assertIn("cert", by_id)
        self.assertEqual(by_id["cert"]["state"], "ok")
        self.assertEqual(by_id["tls"]["state"], "ok")
        self.assertGreaterEqual(len(items), 15)

        d.status["cert_error"] = "证书生成失败"
        d.status["has_cert"] = False
        by_id = {item["id"]: item for item in d._build_diagnostics()}
        self.assertEqual(by_id["cert"]["state"], "error")

        d.status["audio"]["rt_output"] = {
            "enabled": True, "state": "error", "running": False,
            "error_code": "rt_overflow", "error": "实时输出缓冲溢出",
            "queued_ms": 320,
        }
        by_id = {item["id"]: item for item in d._build_diagnostics()}
        self.assertEqual(by_id["rt_output"]["state"], "error")
        self.assertIn("rt_overflow", by_id["rt_output"]["detail"])
        self.assertIn("缓冲溢出", by_id["rt_output"]["detail"])


if __name__ == "__main__":
    unittest.main()

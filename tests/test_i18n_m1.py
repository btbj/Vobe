# -*- coding: utf-8 -*-
"""多语言 M1 集成测试：消息代码化、结构化状态、快捷键 id 与日志事件。"""
from __future__ import annotations

import json
import logging
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from aiohttp import web

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import auth, config, i18n, server  # noqa: E402
from src.core import driver_check  # noqa: E402
from src.core.platform.base import PlatformBackend  # noqa: E402
from src.core.rt_output import RealtimeAudioOutput  # noqa: E402


class FakeWs:
    def __init__(self):
        self.closed = False
        self.sent: list[dict] = []

    async def send_str(self, data: str) -> None:
        self.sent.append(json.loads(data))


class FakeAudio:
    def stats(self) -> dict:
        return {"frames": 0, "active": False}

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass


class FakeRt:
    def __init__(self):
        self.session_id = 1
        self.stopped = False
        self._details = {"code": "", "message_code": "", "params": {}}
        self._status = {"enabled": True, "running": False, "device": "", "error": ""}

    def status(self) -> dict:
        return dict(self._status)

    def stop(self) -> None:
        self.stopped = True

    def error_details(self) -> dict:
        return dict(self._details)


class FakeBackend:
    platform_name = "windows"
    display_name = "Windows"
    current_input = ""

    def permission_status(self):
        return True, i18n.LocalizedText("msg.perm.windows.ready")

    def switch_default_input(self, keyword):
        return True, i18n.LocalizedText("msg.di.switched", {"device": keyword})

    def restore_default_input(self):
        return True, i18n.LocalizedText("msg.di.untouched")

    def current_default_input(self):
        return self.current_input

    def press_combo(self, combo):
        self.last_press = combo

    def hold_combo(self, combo):
        self.last_hold = combo

    def release_combo(self, combo):
        self.last_release = combo

    def click(self, button, double=False):
        self.last_click = (button, double)

    def wheel(self, delta):
        self.last_wheel = delta

    def move_relative(self, dx, dy):
        self.last_move = (dx, dy)


def make_server(locale: str = "zh-CN") -> server.VobeServer:
    s = server.VobeServer.__new__(server.VobeServer)
    s.cfg = {
        "pair_code": "123456",
        "host": "0.0.0.0",
        "port": 8080,
        "locale": locale,
        "title": "ignored",
        "security": {
            "allowed_origins": [],
            "cert_host": "vobe.local",
            "rotate_pair_code_after_pairing": False,
            "https_enabled": False,
        },
        "audio": {
            "format": "webm_opus",
            "sample_rate": 16000,
            "channels": 1,
            "save_enabled": False,
            "save_path": "recordings",
            "rt_output_enabled": True,
            "output_device_keyword": "CABLE Input",
            "input_device_keyword": "CABLE Output",
            "auto_switch_input": True,
        },
        "mouse": {"sensitivity": 1.0, "wheel_ratio": 1.5, "inertia": True},
        "ime": {"voice_trigger": "off", "voice_mode": "hold", "voice_hotkey": "ctrl+win"},
        "web": {"title": "VOBE", "shortcuts": [{"label": "复制", "code": "Ctrl+C"}]},
    }
    s.backend = FakeBackend()
    s.logger = logging.getLogger("vobe-test-m1")
    s.audio = FakeAudio()
    s.rt_output = FakeRt()
    s._ws_count = 1
    s._connect_started_at = None
    s._audio_owner = None
    s._audio_owner_peer = ""
    s._ime_owner = None
    s._ime_held = False
    s._ime_active_hotkey = ""
    s._ws_conns = {}
    s._clients = {}
    s._audio_recording_id = 0
    s._audio_started_at = None
    s._audio_peak = 0.0
    s._audio_peak_at = 0.0
    s._auth_conn_failures = {}
    s._auth_fail_by_peer = {}
    s._auth_block_until = {}
    s._default_input_enabled = False
    s._default_input_switched = False
    s._default_input_message = i18n.LocalizedText("msg.di.off")
    s._default_input_message_code = "msg.di.off"
    s._default_input_params = {}
    s._default_input_code = "off"
    s._default_input_cli_missing = False
    s._routing_cache = None
    s._routing_at = 0.0
    s._permission_ok = True
    s._permission_message = "权限就绪"
    s._permission_code = ""
    s._permission_params = {}
    s._last_instruction = "—"
    s._last_instruction_code = ""
    s._last_instruction_params = {}
    s._last_instruction_time = ""
    s._discovery = SimpleNamespace(enabled=False, running=False)
    s._cert_pair = ("/tmp/cert.pem", "/tmp/key.pem")
    s._tls_bound = True
    s._cert_error = ""
    s._startup_error = ""
    s._driver_status = None
    s._driver_at = 0.0
    s._lan_ip = lambda: "192.168.1.10"  # type: ignore[method-assign]
    s._invalidate_audio_routing = lambda: setattr(s, "_routing_cache", None)  # type: ignore[method-assign]
    s._send_queued = lambda *a, **k: None  # type: ignore[method-assign]
    s._set_permission_message(True, i18n.LocalizedText("msg.perm.windows.ready"))
    return s


def authed_session(pair_code: str = "123456") -> auth.AuthSession:
    session = auth.AuthSession(pair_code)
    session.authenticate(pair_code, pair_code)
    return session


class CatalogAndLogEventTests(unittest.TestCase):
    def setUp(self):
        self._old_locale = i18n.get_locale()
        i18n.reload_catalogs()
        i18n.set_locale("zh-CN")
        self.zh = json.loads((ROOT / "src/i18n/locales/zh-CN.json").read_text(encoding="utf-8"))
        self.en = json.loads((ROOT / "src/i18n/locales/en-US.json").read_text(encoding="utf-8"))

    def tearDown(self):
        i18n.set_locale(self._old_locale)

    def test_all_m1_message_and_event_keys_exist_in_both_languages(self):
        required = [
            "err.voice_busy", "err.hotkey_busy", "err.not_owner", "err.stale_session",
            "err.not_ime_owner", "err.bad_message", "err.bad_json", "err.internal",
            "err.local_only", "err.bad_origin", "err.rate_limited", "err.not_authenticated",
            "msg.di.off", "msg.di.no_keyword", "msg.di.no_virtual_keyword", "msg.di.not_found",
            "msg.di.already", "msg.di.switched", "msg.di.switch_failed", "msg.di.restored",
            "msg.di.restore_failed", "msg.di.no_saved", "msg.di.untouched", "msg.di.cli_missing",
            "msg.di.no_devices", "msg.di.no_sources", "msg.di.list_failed", "msg.di.verify_failed",
            "msg.di.not_implemented", "msg.perm.windows.ready", "msg.perm.generic.ready",
            "msg.perm.generic.error", "msg.perm.macos.granted", "msg.perm.macos.denied",
            "msg.perm.macos.error", "msg.perm.linux.ready", "msg.perm.linux.wayland",
            "msg.perm.linux.error", "msg.perm.linux.lib_error",
            "driver.state.ready", "driver.state.partial", "driver.state.missing",
            "driver.state.missing_error", "driver.state.unsupported", "driver.state.error",
            "driver.uninstall.unsupported", "driver.uninstall.started",
            "driver.uninstall.start_failed", "driver.uninstall.apps_opened",
            "driver.uninstall.macos_command", "driver.uninstall.linux_list_failed",
            "driver.uninstall.linux_missing_module", "driver.uninstall.linux_unload_failed",
            "driver.uninstall.linux_unloaded", "driver.uninstall.unsupported_platform",
            "instr.key", "instr.mouse.left", "instr.mouse.right", "instr.wheel", "instr.hotkey",
            "msg.rt.finished", "msg.rt.timeout", "msg.rt.error", "msg.rt.no_session", "msg.rt.no_stream",
            "rt.reason.seconds", "rt.reason.bytes", "rt.reason.unknown",
            "rt.error.rt_overflow", "rt.error.rt_write_error", "rt.error.rt_device_missing",
            "rt.error.rt_missing_dependency", "rt.error.rt_decode_error",
            "rt.error.rt_device_open_failed", "rt.error.generic",
            "h5.key.copy", "h5.key.paste", "h5.key.enter", "h5.key.backspace",
            "h5.key.switch_window", "h5.key.escape",
        ]
        log_keys = [k for k in self.zh if k.startswith("log.")]
        self.assertGreater(len(log_keys), 40)
        for key in required + log_keys:
            self.assertIn(key, self.zh, f"中文缺键: {key}")
            self.assertIn(key, self.en, f"英文缺键: {key}")
            self.assertTrue(self.en[key].strip(), f"英文文案为空: {key}")

    def test_log_event_carries_event_code_and_renders_current_language(self):
        logger = logging.getLogger("vobe-test-m1-log")
        i18n.set_locale("en-US")
        with self.assertLogs("vobe-test-m1-log", level="INFO") as cm:
            text = i18n.log_event(
                logger, "warning", "log.auth.failed",
                {"peer": "1.2.3.4", "failures": 2, "blocked": ""},
            )
        self.assertIn("1.2.3.4", text)
        self.assertNotIn("配对", text)
        record = cm.records[-1]
        self.assertEqual(record.event_code, "log.auth.failed")
        self.assertEqual(record.event_params["failures"], 2)
        i18n.set_locale("zh-CN")
        zh_text = i18n.render("log.auth.failed", {"peer": "1.2.3.4", "failures": 2, "blocked": ""})
        self.assertIn("配对失败", zh_text)

    def test_localized_text_and_message_fields(self):
        msg = i18n.LocalizedText("msg.di.switched", {"device": "CABLE Output"})
        self.assertIn("默认麦克风", str(msg))
        self.assertEqual(msg.localized("en-US"), i18n.render("msg.di.switched", {"device": "CABLE Output"}, "en-US"))
        fields = i18n.message_fields("err.rate_limited", {"seconds": 5}, "en-US")
        self.assertEqual(fields["message_code"], "err.rate_limited")
        self.assertEqual(fields["params"], {"seconds": 5})
        self.assertTrue(fields["message"])
        self.assertNotEqual(fields["message"], i18n.render("err.rate_limited", {"seconds": 5}, "zh-CN"))

    def test_log_event_lightweight_logger_fallback(self):
        logger = SimpleNamespace(messages=[])

        def warning(text):
            logger.messages.append(text)

        logger.warning = warning  # type: ignore[attr-defined]
        i18n.set_locale("zh-CN")
        i18n.log_event(logger, "warning", "log.rt.start_failed")
        self.assertEqual(len(logger.messages), 1)
        self.assertTrue(logger.messages[0])


class ShortcutIdTests(unittest.TestCase):
    def setUp(self):
        self._old_locale = i18n.get_locale()
        i18n.reload_catalogs()
        i18n.set_locale("zh-CN")

    def tearDown(self):
        i18n.set_locale(self._old_locale)

    def test_default_shortcuts_have_stable_ids(self):
        shortcuts = config.DEFAULT_CONFIG["web"]["shortcuts"]
        self.assertEqual(
            [item["id"] for item in shortcuts],
            ["copy", "paste", "enter", "backspace", "switch_window", "escape"],
        )
        for item in shortcuts:
            self.assertTrue(item.get("label"))
            self.assertTrue(item.get("code"))

    def test_normalize_shortcuts_infers_id_from_legacy_code(self):
        legacy = [
            {"label": "复制", "code": "CTRL+C"},
            {"label": "粘贴", "code": "ctrl+v"},
            {"label": "回车", "code": "Enter"},
            {"label": "自定义", "code": "ctrl+alt+z"},
            "not-a-dict",
        ]
        result = config.normalize_shortcuts(legacy)
        self.assertEqual(len(result), 4)
        self.assertEqual([r.get("id") for r in result], ["copy", "paste", "enter", None])
        self.assertEqual(result[0]["label"], "复制")

    def test_normalize_shortcuts_non_list_falls_back_to_defaults(self):
        result = config.normalize_shortcuts("oops")
        self.assertEqual(
            [item["id"] for item in result],
            ["copy", "paste", "enter", "backspace", "switch_window", "escape"],
        )

    def test_load_config_normalizes_legacy_shortcuts_in_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "pair_code": "482913",
                "web": {"shortcuts": [{"label": "粘贴", "code": "ctrl+v"}]},
            }), encoding="utf-8")
            with mock.patch.object(config, "CONFIG_PATH", path):
                cfg = config.load_config()
            self.assertEqual(cfg["web"]["shortcuts"][0].get("id"), "paste")


class PlatformStructuredTests(unittest.TestCase):
    def setUp(self):
        self._old_locale = i18n.get_locale()
        i18n.reload_catalogs()
        i18n.set_locale("zh-CN")

    def tearDown(self):
        i18n.set_locale(self._old_locale)

    def test_base_permission_message_is_structured(self):
        ok, msg = PlatformBackend.permission_status(object())
        self.assertTrue(ok)
        self.assertEqual(getattr(msg, "code"), "msg.perm.generic.ready")

    @unittest.skipUnless(
        sys.platform == "win32",
        "Windows 平台权限后端依赖 ctypes.WinDLL，仅在 Windows 执行",
    )
    def test_windows_permission_message_is_structured(self):
        from src.core.platform.windows import WindowsBackend

        ok, msg = WindowsBackend.__new__(WindowsBackend).permission_status()
        self.assertTrue(ok)
        self.assertEqual(getattr(msg, "code"), "msg.perm.windows.ready")

    def test_macos_permission_returns_localized_codes(self):
        from src.core.platform.macos import MacOSBackend

        backend = MacOSBackend.__new__(MacOSBackend)
        backend._bound = True
        backend._lib = SimpleNamespace(AXIsProcessTrusted=lambda: False)
        ok, msg = backend.permission_status()
        self.assertFalse(ok)
        self.assertEqual(getattr(msg, "code"), "msg.perm.macos.denied")
        backend._lib = SimpleNamespace(AXIsProcessTrusted=lambda: True)
        ok, msg = backend.permission_status()
        self.assertTrue(ok)
        self.assertEqual(getattr(msg, "code"), "msg.perm.macos.granted")
        with mock.patch.object(backend, "_load", side_effect=i18n.LocalizedError("msg.perm.macos.error", {"detail": "OSError: boom"})):
            ok, msg = backend.permission_status()
        self.assertFalse(ok)
        self.assertEqual(getattr(msg, "code"), "msg.perm.macos.error")
        self.assertIn("boom", str(msg))

    def test_linux_permission_returns_structured_codes(self):
        from src.core.platform.linux import LinuxBackend
        backend = LinuxBackend.__new__(LinuxBackend)
        with mock.patch.object(backend, "_load", side_effect=i18n.LocalizedError("msg.perm.linux.wayland")):
            ok, msg = backend.permission_status()
        self.assertFalse(ok)
        self.assertEqual(getattr(msg, "code"), "msg.perm.linux.wayland")
        detail = i18n.LocalizedText("msg.perm.linux.lib_error", {"detail": "libX11 missing"})
        with mock.patch.object(backend, "_load", side_effect=i18n.LocalizedError("msg.perm.linux.error", {"detail": detail})):
            ok, msg = backend.permission_status()
        self.assertFalse(ok)
        self.assertEqual(getattr(msg, "code"), "msg.perm.linux.error")
        with mock.patch.object(backend, "_load", return_value=None):
            ok, msg = backend.permission_status()
        self.assertTrue(ok)
        self.assertEqual(getattr(msg, "code"), "msg.perm.linux.ready")

    def test_driver_inspect_result_has_message_code_and_missing(self):
        desc = {
            "platform": "windows",
            "id": "windows",
            "name": "VB-Cable",
            "state": "partial",
            "endpoints": ["CABLE Input", "CABLE Output"],
            "matched": ["CABLE Input"],
            "missing": ["CABLE Output"],
            "message_code": "driver.state.partial",
            "params": {"name": "VB-Cable", "missing": "CABLE Output"},
            "message": i18n.LocalizedText("driver.state.partial", {"name": "VB-Cable", "missing": "CABLE Output"}),
            "guide_url": "https://example.invalid",
            "guide_cmd": None,
            "uninstall": {"supported": False},
        }
        with mock.patch.object(driver_check, "inspect_driver", return_value=desc):
            raw = driver_check.inspect_driver({})
        self.assertEqual(raw["message_code"], "driver.state.partial")
        self.assertEqual(raw["missing"], ["CABLE Output"])
        self.assertTrue(i18n.has_key(raw["message_code"]))

    def test_uninstall_driver_returns_localized_text(self):
        ok, msg = driver_check.uninstall_driver({"platform": "windows", "uninstall": {"supported": False}})
        self.assertFalse(ok)
        self.assertEqual(getattr(msg, "code"), "driver.uninstall.unsupported")


class ServerStructuredMessageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._old_locale = i18n.get_locale()
        i18n.reload_catalogs()
        i18n.set_locale("zh-CN")

    def tearDown(self):
        i18n.set_locale(self._old_locale)

    async def test_invalid_json_and_unknown_message(self):
        s = make_server("en-US")
        ws = FakeWs()
        await s._handle_text(ws, authed_session(), "{not-json")
        first = ws.sent[-1]
        self.assertEqual(first["message_code"], "err.bad_json")
        self.assertNotIn("code", first)
        self.assertEqual(first["params"], {})
        self.assertEqual(first["message"], i18n.render("err.bad_json", {}, "en-US"))

        await s._handle_text(ws, authed_session(), json.dumps({"type": "nope"}))
        second = ws.sent[-1]
        self.assertEqual(second["message_code"], "err.bad_message")
        self.assertEqual(second["params"], {"type": "nope"})
        self.assertIn("nope", second["message"])
        self.assertNotIn("code", second)

    async def test_auth_busy_codes_keep_legacy_code(self):
        s = make_server("en-US")
        ws = FakeWs()
        ws_key = id(ws)
        s._audio_owner = 999
        await s._handle_text(ws, authed_session(), json.dumps({"type": "audio_start"}), ws_key)
        voice_err = ws.sent[-1]
        self.assertEqual(voice_err["code"], "audio_busy")
        self.assertEqual(voice_err["reason"], "voice")
        self.assertEqual(voice_err["message_code"], "err.voice_busy")
        self.assertEqual(voice_err["message"], i18n.render("err.voice_busy", {}, "en-US"))

        s._audio_owner = None
        s._ime_owner = 999
        await s._handle_text(ws, authed_session(), json.dumps({"type": "audio_start"}), ws_key)
        hotkey_err = ws.sent[-1]
        self.assertEqual(hotkey_err["code"], "audio_busy")
        self.assertEqual(hotkey_err["reason"], "hotkey")
        self.assertEqual(hotkey_err["message_code"], "err.hotkey_busy")

        await s._handle_text(ws, authed_session(), json.dumps({"type": "ime_voice_start"}))
        vb = ws.sent[-1]
        self.assertEqual(vb["code"], "voice_busy")
        self.assertEqual(vb["message_code"], "err.voice_busy")

    async def test_audio_end_ownership_and_stale_codes(self):
        s = make_server("en-US")
        ws = FakeWs()
        ws_key = id(ws)

        s._audio_owner = 999
        await s._handle_text(ws, authed_session(), json.dumps({"type": "audio_end"}), ws_key)
        not_owner = ws.sent[-1]
        self.assertEqual(not_owner["code"], "audio_not_owner")
        self.assertEqual(not_owner["message_code"], "err.not_owner")

        s._audio_owner = 999
        await s._handle_text(ws, authed_session(), json.dumps({"type": "ime_voice_end"}), ws_key)
        ime = ws.sent[-1]
        self.assertEqual(ime["code"], "voice_not_owner")
        self.assertEqual(ime["message_code"], "err.not_ime_owner")

        s._audio_owner = ws_key
        s._audio_recording_id = 3
        await s._handle_text(
            ws, authed_session(),
            json.dumps({"type": "audio_end", "recording_id": 2}), ws_key,
        )
        stale = ws.sent[-1]
        self.assertEqual(stale["code"], "audio_stale")
        self.assertEqual(stale["message_code"], "err.stale_session")

    async def test_instruction_messages_are_structured_and_localized(self):
        s = make_server("en-US")
        ws = FakeWs()
        session = authed_session()
        await s._handle_text(ws, session, json.dumps({"type": "key", "code": "ctrl+c", "label": "Ctrl+C"}))
        payload = s._instruction_payload()
        self.assertEqual(payload["last_instruction_code"], "instr.key")
        self.assertEqual(payload["last_instruction_params"], {"label": "Ctrl+C"})
        self.assertEqual(payload["last_instruction"], i18n.render("instr.key", {"label": "Ctrl+C"}, "en-US"))

        await s._handle_text(ws, session, json.dumps({"type": "click", "button": "left"}))
        self.assertEqual(s._last_instruction_code, "instr.mouse.left")
        await s._handle_text(ws, session, json.dumps({"type": "click", "button": "right"}))
        self.assertEqual(s._last_instruction_code, "instr.mouse.right")
        await s._handle_text(ws, session, json.dumps({"type": "wheel", "delta": 120}))
        self.assertEqual(s._last_instruction_code, "instr.wheel")
        self.assertEqual(s._instruction_payload()["last_instruction"],
                         i18n.render("instr.wheel", {}, "en-US"))

        await s._handle_text(ws, session, json.dumps({"type": "ime_voice_start", "label": "Hold to talk"}))
        self.assertEqual(s._last_instruction_code, "instr.hotkey")
        self.assertEqual(s._last_instruction_params["label"], "Hold to talk")
        self.assertEqual(s._instruction_payload()["last_instruction"], "Hold to talk")

    async def test_default_input_state_structured_and_localized(self):
        s = make_server("en-US")
        s._default_input_enabled = True
        s._default_input_switched = True
        s._set_default_input_result(True, i18n.LocalizedText("msg.di.switched", {"device": "CABLE Output"}))
        state = s._default_input_state()
        self.assertEqual(state["message_code"], "msg.di.switched")
        self.assertEqual(state["code"], "switched")
        self.assertEqual(state["params"], {"device": "CABLE Output"})
        self.assertFalse(state["cli_missing"])
        self.assertEqual(state["message"], i18n.render("msg.di.switched", {"device": "CABLE Output"}, "en-US"))

        s._set_default_input_result(False, i18n.LocalizedText(
            "msg.di.cli_missing", {"cli": "SwitchAudioSource", "install": "brew install switchaudio-osx"}
        ))
        state = s._default_input_state()
        self.assertEqual(state["message_code"], "msg.di.cli_missing")
        self.assertEqual(state["code"], "cli_missing")
        self.assertTrue(state["cli_missing"])
        self.assertIn("SwitchAudioSource", state["message"])

    async def test_local_status_permission_driver_and_routing_are_structured(self):
        s = make_server("en-US")
        s._permission_ok = False
        s._set_permission_message(False, i18n.LocalizedText("msg.perm.macos.error", {"detail": "boom"}))
        self.assertEqual(s._permission_code, "msg.perm.macos.error")
        self.assertIn("boom", s._permission_params["detail"])
        s._permission_ok, s._permission_code, s._permission_params = True, "msg.perm.macos.granted", {}
        s._permission_message = ""

        driver_desc = {
            "platform": "macos", "id": "macos", "name": "BlackHole 2ch", "state": "partial",
            "endpoints": ["BlackHole 2ch"], "matched": ["BlackHole 2ch"], "missing": ["BlackHole 16ch"],
            "message_code": "driver.state.partial",
            "params": {"name": "BlackHole 2ch", "missing": "BlackHole 16ch"},
            "message": i18n.LocalizedText("driver.state.partial", {"name": "BlackHole 2ch", "missing": "BlackHole 16ch"}),
            "guide_url": None, "guide_cmd": None, "uninstall": {"supported": True},
        }
        s.rt_output._status = {
            "enabled": True, "running": False, "device": "BlackHole 2ch", "error": "decode failed",
            "error_code": "rt_decode_error", "error_message_code": "rt.error.rt_decode_error",
        }
        with mock.patch.object(server, "inspect_driver", return_value=driver_desc):
            s._driver_status = None
            s._driver_at = 0.0
            driver = s.driver_status()
        self.assertEqual(driver["message_code"], "driver.state.partial")
        self.assertEqual(driver["message"], i18n.render("driver.state.partial", driver_desc["params"], "en-US"))
        self.assertEqual(driver["missing"], ["BlackHole 16ch"])

        routing = s._audio_routing_state()
        self.assertEqual(routing["output_code"], "error")
        self.assertEqual(routing["output_error_code"], "rt_decode_error")
        self.assertEqual(routing["input_code"], "configured")
        self.assertTrue(routing["input_missing"])

        s.backend.current_input = "MacBook 麦克风"
        s._routing_cache = None
        routing = s._audio_routing_state()
        self.assertEqual(routing["input_code"], "current")
        self.assertFalse(routing["input_missing"])

        s.rt_output._status = {"enabled": False, "running": False, "device": "", "error": ""}
        s._routing_cache = None
        self.assertEqual(s._audio_routing_state()["output_code"], "disabled")

    async def test_rt_fatal_ws_payload_has_message_code_and_params(self):
        s = make_server("en-US")
        s._audio_owner = 1
        s._audio_recording_id = 7
        ws = FakeWs()
        s._ws_conns = {1: ws}
        s.rt_output.session_id = 5
        s.rt_output._details = {
            "code": "rt_overflow",
            "message_code": "rt.error.rt_overflow",
            "params": {"reason": i18n.LocalizedText("rt.reason.seconds")},
        }
        await s._handle_rt_output_fatal(5, "rt_overflow", "raw overflow text")
        err = ws.sent[0]
        self.assertEqual(err["type"], "rt_output_error")
        self.assertEqual(err["code"], "rt_overflow")
        self.assertEqual(err["message_code"], "rt.error.rt_overflow")
        self.assertEqual(err["params"], {"reason": i18n.render("rt.reason.seconds", {}, "en-US")})
        self.assertEqual(err["message"], i18n.render(
            "rt.error.rt_overflow", {"reason": i18n.LocalizedText("rt.reason.seconds")}, "en-US"
        ))
        ended = ws.sent[1]
        self.assertEqual(ended["type"], "audio_ended")
        self.assertEqual(ended["output_result"], "error")
        self.assertTrue(s.rt_output.stopped)

    async def test_config_payload_has_shortcut_ids_and_locale(self):
        s = make_server("en-US")
        payload = s._config_payload()
        self.assertEqual(payload["locale"], "en-US")
        self.assertEqual(payload["locale_setting"], "en-US")
        self.assertEqual(payload["shortcuts"][0]["id"], "copy")
        self.assertEqual(payload["shortcuts"][0]["label"], "复制")

    async def test_http_rejections_and_auth_error_carry_structured_codes(self):
        s = make_server("en-US")
        bad_origin = SimpleNamespace(
            remote="192.168.1.50", scheme="https",
            host="192.168.1.10:8080", headers={"Origin": "https://evil.example"},
        )
        with self.assertRaises(web.HTTPForbidden) as ctx:
            await s.ws_handler(bad_origin)
        exc = ctx.exception
        self.assertEqual(exc.headers["X-Vobe-Message-Code"], "err.bad_origin")
        self.assertEqual(json.loads(exc.headers["X-Vobe-Message-Params"]), {})
        self.assertEqual(exc.text, i18n.render("err.bad_origin", {}, "en-US"))

        s._auth_block_until["10.0.0.9"] = time.time() + 30
        blocked = SimpleNamespace(
            remote="10.0.0.9", scheme="http", host="127.0.0.1:8080",
            headers={"Origin": "http://127.0.0.1:8080"},
        )
        with self.assertRaises(web.HTTPTooManyRequests) as ctx:
            await s.ws_handler(blocked)
        exc = ctx.exception
        self.assertEqual(exc.headers["X-Vobe-Message-Code"], "err.rate_limited")
        params = json.loads(exc.headers["X-Vobe-Message-Params"])
        self.assertGreaterEqual(params["seconds"], 1)
        self.assertEqual(exc.text, i18n.render("err.rate_limited", params, "en-US"))

        local_only = s._local_only_http_error()
        self.assertEqual(local_only.headers["X-Vobe-Message-Code"], "err.local_only")
        self.assertEqual(local_only.text, i18n.render("err.local_only", {}, "en-US"))

        session = auth.AuthSession("123456")
        with self.assertRaises(PermissionError) as ctx:
            session.require_auth()
        raw = ctx.exception.args[0]
        self.assertEqual(getattr(raw, "code", ""), "err.not_authenticated")
        self.assertEqual(raw.localized("en-US"), i18n.render("err.not_authenticated", {}, "en-US"))


class DashboardStructuredTests(unittest.TestCase):
    def setUp(self):
        self._old_locale = i18n.get_locale()
        i18n.set_locale("zh-CN")

    def tearDown(self):
        i18n.set_locale(self._old_locale)

    def test_platform_extra_diagnostics_uses_structured_fields(self):
        from src.dashboard import VobeDashboard
        dash = VobeDashboard.__new__(VobeDashboard)

        # 文案完全不含旧判定关键字，也必须按结构化 code 触发。
        extra = dash._platform_extra_diagnostics(
            "macos",
            {"ok": False, "message": "something unrelated", "message_code": "msg.perm.macos.error"},
            {"enabled": True, "message": "something unrelated", "message_code": "msg.di.cli_missing", "code": "cli_missing", "cli_missing": True},
            {},
        )
        by_id = {item["id"]: item for item in extra}
        self.assertEqual(by_id["macos_framework"]["state"], "error")
        self.assertEqual(by_id["macos_cli"]["state"], "warn")
        self.assertEqual(by_id["macos_cli"]["value"], "SwitchAudioSource 缺失")

        extra = dash._platform_extra_diagnostics(
            "linux",
            {"ok": False, "message": "no keywords", "message_code": "msg.perm.linux.wayland"},
            {"enabled": True, "message": "no keywords", "message_code": "msg.di.cli_missing", "code": "cli_missing", "cli_missing": True},
            {},
        )
        by_id = {item["id"]: item for item in extra}
        self.assertEqual(by_id["linux_inject"]["state"], "error")
        self.assertEqual(by_id["linux_inject"]["value"], "原生 Wayland 会话")
        self.assertEqual(by_id["linux_pactl"]["state"], "warn")

        extra = dash._platform_extra_diagnostics(
            "linux",
            {"ok": True, "message": "all good", "message_code": "msg.perm.linux.ready"},
            {"enabled": False, "message": "off", "message_code": "msg.di.off", "code": "off", "cli_missing": False},
            {},
        )
        by_id = {item["id"]: item for item in extra}
        self.assertEqual(by_id["linux_inject"]["state"], "ok")
        self.assertEqual(by_id["linux_pactl"]["state"], "off")


class RealtimeOutputStructuredTests(unittest.TestCase):
    def setUp(self):
        self._old_locale = i18n.get_locale()
        i18n.reload_catalogs()
        i18n.set_locale("en-US")

    def tearDown(self):
        i18n.set_locale(self._old_locale)

    def test_start_error_exposes_message_code_params_and_english(self):
        out = RealtimeAudioOutput(
            {"rt_output_enabled": True, "output_device_keyword": "CABLE Input"},
            logging.getLogger("vobe-test-m1-rt"),
        )
        out._set_start_error(
            "rt_device_missing", "rt.error.rt_device_missing",
            {"detail": "not found", "keyword": "CABLE Input"},
        )
        status = out.status()
        self.assertEqual(status["error_code"], "rt_device_missing")
        self.assertEqual(status["error_message_code"], "rt.error.rt_device_missing")
        self.assertEqual(status["message_code"], "rt.error.rt_device_missing")
        self.assertEqual(status["params"]["keyword"], "CABLE Input")
        self.assertEqual(
            status["error"],
            i18n.render("rt.error.rt_device_missing", {"detail": "not found", "keyword": "CABLE Input"}, "en-US"),
        )
        details = out.error_details()
        self.assertEqual(details["code"], "rt_device_missing")
        self.assertEqual(details["message_code"], "rt.error.rt_device_missing")
        self.assertIsInstance(details["params"]["detail"], str)

    def test_fatal_without_message_code_falls_back_to_generic_and_overflow_reason(self):
        out = RealtimeAudioOutput(
            {"rt_output_enabled": True, "output_device_keyword": "CABLE Input"},
            logging.getLogger("vobe-test-m1-rt"),
        )
        out._mark_fatal("unknown_failure", "raw detail", out._session_id, None, None)
        status = out.status()
        self.assertEqual(status["error_code"], "unknown_failure")
        self.assertEqual(status["error_message_code"], "rt.error.generic")
        self.assertEqual(status["error"], i18n.render("rt.error.generic", {"detail": "raw detail"}, "en-US"))

        out._fatal_notified_session = -1
        out._error_code = ""
        out._error_message_code = ""
        out._error_params = {}
        out._mark_fatal(
            "rt_overflow", "", out._session_id, "rt.error.rt_overflow",
            {"reason": i18n.LocalizedText("rt.reason.seconds")},
        )
        status = out.status()
        self.assertEqual(status["error_message_code"], "rt.error.rt_overflow")
        self.assertEqual(status["params"]["reason"], i18n.render("rt.reason.seconds", {}, "en-US"))
        self.assertEqual(status["error"], i18n.render(
            "rt.error.rt_overflow", {"reason": i18n.LocalizedText("rt.reason.seconds")}, "en-US"
        ))


if __name__ == "__main__":
    unittest.main()

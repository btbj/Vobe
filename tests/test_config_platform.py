# -*- coding: utf-8 -*-
"""平台专用配置、配置落盘最小化与看板音频去向显示测试。"""
from __future__ import annotations

import copy
import json
import logging
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import config, server  # noqa: E402


class ConfigPlatformTests(unittest.TestCase):
    def test_empty_or_blank_keywords_fall_back_to_platform_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "pair_code": "482913",
                "audio": {"output_device_keyword": "", "input_device_keyword": "   "},
            }), encoding="utf-8")
            with mock.patch.object(config, "CONFIG_PATH", path), \
                 mock.patch.object(config, "_DEFAULT_INPUT_KEYWORD", "BlackHole 2ch"), \
                 mock.patch.object(config, "_DEFAULT_OUTPUT_KEYWORD", "BlackHole 2ch"):
                cfg = config.load_config()
            self.assertEqual(cfg["audio"]["output_device_keyword"], "BlackHole 2ch")
            self.assertEqual(cfg["audio"]["input_device_keyword"], "BlackHole 2ch")

    def test_explicit_keyword_override_is_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "audio": {"output_device_keyword": "USB Speaker",
                          "input_device_keyword": "USB Mic"},
            }), encoding="utf-8")
            with mock.patch.object(config, "CONFIG_PATH", path), \
                 mock.patch.object(config, "_DEFAULT_INPUT_KEYWORD", "BlackHole 2ch"), \
                 mock.patch.object(config, "_DEFAULT_OUTPUT_KEYWORD", "BlackHole 2ch"):
                cfg = config.load_config()
            self.assertEqual(cfg["audio"]["output_device_keyword"], "USB Speaker")
            self.assertEqual(cfg["audio"]["input_device_keyword"], "USB Mic")

    def test_first_launch_persists_only_minimal_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            with mock.patch.object(config, "CONFIG_PATH", path):
                cfg = config.load_config()
                raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertTrue(path.exists())
            self.assertEqual(set(raw.keys()), {"pair_code"})
            self.assertEqual(raw["pair_code"], cfg["pair_code"])
            self.assertEqual(cfg["audio"]["output_device_keyword"], config._DEFAULT_OUTPUT_KEYWORD)
            self.assertEqual(cfg["audio"]["input_device_keyword"], config._DEFAULT_INPUT_KEYWORD)

    def test_save_config_writes_only_differences_and_reloads_platform_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            cfg = copy.deepcopy(config.DEFAULT_CONFIG)
            cfg["pair_code"] = "482913"
            cfg["mouse"]["sensitivity"] = 2.2
            cfg["audio"]["output_device_keyword"] = "USB Speaker"
            cfg["dashboard"] = {"log_collapsed": False}
            with mock.patch.object(config, "CONFIG_PATH", path):
                config.save_config(cfg)
                raw = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(raw["pair_code"], "482913")
                self.assertEqual(raw["mouse"], {"sensitivity": 2.2})
                self.assertEqual(raw["audio"], {"output_device_keyword": "USB Speaker"})
                self.assertEqual(raw["dashboard"], {"log_collapsed": False})
                self.assertNotIn("host", raw)
                self.assertNotIn("security", raw)
                reloaded = config.load_config()
            self.assertEqual(reloaded["pair_code"], "482913")
            self.assertEqual(reloaded["host"], config.DEFAULT_CONFIG["host"])
            self.assertEqual(reloaded["audio"]["output_device_keyword"], "USB Speaker")
            self.assertEqual(reloaded["audio"]["input_device_keyword"], config._DEFAULT_INPUT_KEYWORD)
            self.assertEqual(reloaded["dashboard"]["log_collapsed"], False)


class BaseDirTests(unittest.TestCase):
    def test_resolve_base_dir_per_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            exe = Path(tmp) / "bundle" / "Contents" / "MacOS" / "VOBE"
            module_file = Path(tmp) / "repo" / "src" / "config.py"
            self.assertEqual(
                config.resolve_base_dir(True, "darwin", str(exe), str(home), str(module_file)),
                home / "Library" / "Application Support" / "VOBE",
            )
            self.assertEqual(
                config.resolve_base_dir(True, "win32", str(exe), str(home), str(module_file)),
                exe.resolve().parent,
            )
            self.assertEqual(
                config.resolve_base_dir(True, "linux", str(exe), str(home), str(module_file)),
                exe.resolve().parent,
            )
            self.assertEqual(
                config.resolve_base_dir(False, "darwin", str(exe), str(home), str(module_file)),
                module_file.resolve().parents[1],
            )


class AudioRoutingStateTests(unittest.TestCase):
    def test_routing_state_returns_output_and_current_input_with_cache(self):
        s = server.VobeServer.__new__(server.VobeServer)
        s.cfg = {"audio": {
            "output_device_keyword": "BlackHole 2ch",
            "input_device_keyword": "BlackHole 2ch",
            "rt_output_enabled": True,
        }}
        s.logger = logging.getLogger("vobe-routing-test")
        s._default_input_switched = False
        s._default_input_enabled = True

        class FakeRt:
            def status(self):
                return {
                    "enabled": True,
                    "running": True,
                    "device": "BlackHole 2ch (Core Audio)",
                    "error": "",
                }

        class FakeBackend:
            def __init__(self):
                self.calls = 0

            def current_default_input(self):
                self.calls += 1
                return "BlackHole 2ch"

        backend = FakeBackend()
        s.rt_output = FakeRt()
        s.backend = backend
        state = s._audio_routing_state()
        self.assertEqual(state["output_keyword"], "BlackHole 2ch")
        self.assertEqual(state["output_device"], "BlackHole 2ch (Core Audio)")
        self.assertTrue(state["output_running"])
        self.assertEqual(state["current_input"], "BlackHole 2ch")
        self.assertEqual(state["input_keyword"], "BlackHole 2ch")
        self.assertEqual(backend.calls, 1)
        # 3 秒缓存期内不重复调用平台查询
        s._audio_routing_state()
        self.assertEqual(backend.calls, 1)
        s._invalidate_audio_routing()
        s._audio_routing_state()
        self.assertEqual(backend.calls, 2)

    def test_dashboard_routing_text_prefers_real_device_and_current_input(self):
        from src import i18n
        from src.dashboard import VobeDashboard

        old_locale = i18n.get_locale()
        i18n.set_locale("zh-CN")
        try:
            route = VobeDashboard._format_audio_routing(
                {
                    "output_keyword": "BlackHole 2ch",
                    "output_device": "BlackHole 2ch (Core Audio)",
                    "output_enabled": True,
                    "current_input": "BlackHole 2ch",
                    "input_keyword": "BlackHole 2ch",
                },
                {},
            )
            self.assertEqual(route["out_code"], "ready")
            self.assertEqual(route["out_name"], "BlackHole 2ch (Core Audio)")
            self.assertEqual(route["in_code"], "current")
            self.assertEqual(route["in_name"], "BlackHole 2ch")

            route = VobeDashboard._format_audio_routing(
                {
                    "output_keyword": "CABLE Input",
                    "output_enabled": False,
                    "current_input": "",
                    "input_keyword": "CABLE Output",
                },
                {},
            )
            self.assertEqual(route["out_code"], "disabled")
            self.assertEqual(route["out_name"], "CABLE Input")
            self.assertIn("输出关闭", route["out_display"])
            self.assertEqual(route["in_code"], "configured")
            self.assertEqual(route["in_display"], "CABLE Output（配置）")

            route = VobeDashboard._format_audio_routing(
                {
                    "output_keyword": "CABLE Input",
                    "output_error": "未找到输出设备",
                    "current_input": "内置麦克风",
                    "input_keyword": "CABLE Output",
                },
                {},
            )
            self.assertEqual(route["out_code"], "error")
            self.assertIn("不可用", route["out_display"])
            self.assertEqual(route["in_name"], "内置麦克风")
        finally:
            i18n.set_locale(old_locale)


if __name__ == "__main__":
    unittest.main()

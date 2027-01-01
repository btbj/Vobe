# -*- coding: utf-8 -*-
"""本地驱动检测模块单元测试（mock 设备枚举，不依赖真实声卡）。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.core import driver_check  # noqa: E402


class DriverInspectTests(unittest.TestCase):
    def test_windows_ready(self):
        cfg = {"audio": {"output_device_keyword": "CABLE Input",
                         "input_device_keyword": "CABLE Output"}}
        # 直接调用平台内部检测，避免受当前运行平台影响
        with mock.patch.object(driver_check, "_sounddevice_lists",
                               return_value=(["CABLE Input"], ["CABLE Output"], "")):
            desc = driver_check._inspect_sounddevice("windows", cfg)
        self.assertEqual(desc["state"], "ready")
        self.assertEqual(desc["platform"], "windows")
        self.assertIn("CABLE Input", desc["matched"][0] or desc["matched"])
        self.assertTrue(desc["uninstall"]["supported"])
        self.assertTrue(desc["uninstall"]["hint"])

    def test_windows_missing(self):
        cfg = {"audio": {"output_device_keyword": "CABLE Input",
                         "input_device_keyword": "CABLE Output"}}
        with mock.patch.object(driver_check, "_sounddevice_lists",
                               return_value=([], [], "no devices")):
            desc = driver_check._inspect_sounddevice("windows", cfg)
        self.assertEqual(desc["state"], "missing")
        self.assertEqual(desc["matched"], [])
        self.assertIn("guide_url", desc)

    def test_windows_partial(self):
        cfg = {"audio": {"output_device_keyword": "CABLE Input",
                         "input_device_keyword": "CABLE Output"}}
        with mock.patch.object(driver_check, "_sounddevice_lists",
                               return_value=(["CABLE Input"], [], "")):
            desc = driver_check._inspect_sounddevice("windows", cfg)
        self.assertEqual(desc["state"], "partial")

    def test_macos_ready(self):
        cfg = {"audio": {"output_device_keyword": "BlackHole 2ch",
                         "input_device_keyword": "BlackHole 2ch"}}
        with mock.patch.object(driver_check, "_sounddevice_lists",
                               return_value=(["BlackHole 2ch"], ["BlackHole 2ch"], "")):
            desc = driver_check._inspect_sounddevice("macos", cfg)
        self.assertEqual(desc["state"], "ready")
        self.assertEqual(desc["uninstall"]["kind"], "command")
        self.assertIn("brew uninstall", desc["uninstall"]["command"])

    def test_linux_ready(self):
        cfg = {"audio": {"output_device_keyword": "vobe_sink",
                         "input_device_keyword": "vobe_sink"}}
        with mock.patch.object(driver_check, "_short_pactl_names",
                               side_effect=lambda kind: ["vobe_sink"] if kind == "sinks"
                               else ["vobe_sink.monitor"]), \
             mock.patch.object(driver_check, "_pactl", return_value=(0, "", "")):
            desc = driver_check._inspect_linux(cfg)
        self.assertEqual(desc["state"], "ready")
        self.assertEqual(len(desc["matched"]), 2)
        self.assertTrue(desc["guide_cmd"])

    def test_linux_missing_without_pactl(self):
        cfg = {"audio": {"output_device_keyword": "vobe_sink"}}
        with mock.patch.object(driver_check, "_pactl",
                               return_value=(127, "", "未找到 pactl 命令（需要 PulseAudio 或 PipeWire-pulse）")):
            desc = driver_check._inspect_linux(cfg)
        self.assertEqual(desc["state"], "missing")
        self.assertIn("pactl", desc["message"])

    def test_unsupported_platform(self):
        with mock.patch.object(driver_check, "platform_key", return_value="plan9"):
            desc = driver_check.inspect_driver({"audio": {}})
        self.assertEqual(desc["state"], "unsupported")
        self.assertFalse(desc["uninstall"]["supported"])

    def test_uninstall_unsupported(self):
        ok, msg = driver_check.uninstall_driver({"platform": "plan9", "uninstall": {"supported": False}})
        self.assertFalse(ok)
        self.assertIn("不提供", msg)


if __name__ == "__main__":
    unittest.main(verbosity=2)

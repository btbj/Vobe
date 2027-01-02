# -*- coding: utf-8 -*-
"""跨平台平台层单元测试（不依赖真实 macOS / Linux 环境）。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import i18n  # noqa: E402
from src.core.platform import factory, linux, macos  # noqa: E402
from src.core.platform.base import parse_combo, split_combo  # noqa: E402
from src.core.platform.linux import LinuxBackend, keysym_name, parse_source_blocks  # noqa: E402
from src.core.platform.macos import MacOSBackend, keycode_for  # noqa: E402
from src.core.platform.unsupported import UnsupportedPlatformBackend  # noqa: E402


class FactoryTests(unittest.TestCase):
    def test_platform_key(self):
        self.assertEqual(factory.platform_key("win32"), "windows")
        self.assertEqual(factory.platform_key("darwin"), "macos")
        self.assertEqual(factory.platform_key("linux2"), "linux")
        self.assertEqual(factory.platform_key("freebsd14"), "freebsd14")

    def test_create_backend_selection(self):
        self.assertIsInstance(factory.create_backend("darwin"), MacOSBackend)
        self.assertEqual(factory.create_backend("darwin").platform_name, "macos")
        self.assertEqual(factory.create_backend("darwin").display_name, "macOS")
        self.assertIsInstance(factory.create_backend("linux"), LinuxBackend)
        self.assertEqual(factory.create_backend("linux").platform_name, "linux")
        self.assertIsInstance(factory.create_backend("plan9"), UnsupportedPlatformBackend)

    def test_default_audio_keywords(self):
        self.assertEqual(factory.default_audio_keywords("win32"), ("CABLE Output", "CABLE Input"))
        self.assertEqual(factory.default_audio_keywords("darwin"), ("BlackHole 2ch", "BlackHole 2ch"))
        self.assertEqual(factory.default_audio_keywords("linux"), ("vobe_sink", "vobe_sink"))
        self.assertEqual(factory.default_wechat_hotkey("darwin"), "ctrl+cmd")
        self.assertEqual(factory.default_wechat_hotkey("win32"), "ctrl+win")


class ComboTests(unittest.TestCase):
    def test_parse_and_split(self):
        mods, mains = split_combo("ctrl+shift+a")
        self.assertEqual([m[1] for m in mods], ["ctrl", "shift"])
        self.assertEqual(mains, ["a"])

        mods, mains = split_combo("right+ctrl+c")
        self.assertEqual(mods, [(True, "ctrl", "ctrl")])
        self.assertEqual(mains, ["c"])

        mods, mains = split_combo("cmd+option+tab")
        self.assertEqual([m[1] for m in mods], ["cmd", "alt"])
        self.assertEqual(mains, ["tab"])

        self.assertEqual(parse_combo("right+alt+f4"), [(True, "alt"), (False, "f4")])

    def test_macos_keycodes(self):
        self.assertEqual(keycode_for("a"), 0)
        self.assertEqual(keycode_for("c"), 8)
        self.assertEqual(keycode_for("enter"), 36)
        self.assertEqual(keycode_for("esc"), 53)
        self.assertEqual(keycode_for("f4"), 118)
        with self.assertRaises(ValueError):
            keycode_for("not_a_key")
        self.assertEqual(macos.MAC_MODIFIERS["cmd"], (55, 54, 1 << 20))

    def test_linux_keysyms(self):
        self.assertEqual(keysym_name("enter"), "Return")
        self.assertEqual(keysym_name(";"), "semicolon")
        self.assertEqual(keysym_name("f12"), "F12")
        self.assertEqual(keysym_name("a"), "a")
        with self.assertRaises(ValueError):
            keysym_name("not_a_key")

    def test_linux_pactl_parser(self):
        sample = (
            "Source #0\n"
            "\tState: SUSPENDED\n"
            "\tName: alsa_output.pci.analog-stereo.monitor\n"
            "\tDescription: Monitor of Built-in Audio\n"
            "\tProperties:\n"
            "\t\tdevice.description = \"ignored\"\n"
            "Source #1\n"
            "\tState: RUNNING\n"
            "\tName: vobe_sink.monitor\n"
            "\tDescription: Monitor of VOBE-Mic\n"
        )
        items = parse_source_blocks(sample)
        self.assertEqual([item["name"] for item in items],
                         ["alsa_output.pci.analog-stereo.monitor", "vobe_sink.monitor"])
        self.assertEqual(items[1]["description"], "Monitor of VOBE-Mic")


class AudioSwitchMockTests(unittest.TestCase):
    def test_macos_switch_and_restore(self):
        backend = MacOSBackend()
        state = {"current": "MacBook Pro Microphone"}

        def fake_run(cmd, **kwargs):
            args = cmd[3:]
            out = ""
            rc = 0
            if args == ["-a"]:
                out = "MacBook Pro Microphone\nBlackHole 2ch\n"
            elif args == ["-c"]:
                out = state["current"] + "\n"
            elif len(args) == 2 and args[0] == "-s":
                state["current"] = args[1]
            else:
                rc = 1
            return mock.Mock(returncode=rc, stdout=out, stderr="")

        with mock.patch.object(macos.shutil, "which", return_value="/opt/bin/SwitchAudioSource"):
            with mock.patch.object(macos.subprocess, "run", side_effect=fake_run):
                ok, msg = backend.switch_default_input("blackhole")
                self.assertTrue(ok, msg)
                self.assertEqual(state["current"], "BlackHole 2ch")
                self.assertEqual(backend.current_default_input(), "BlackHole 2ch")
                ok, msg = backend.restore_default_input()
                self.assertTrue(ok, msg)
                self.assertEqual(state["current"], "MacBook Pro Microphone")
                self.assertEqual(backend.current_default_input(), "MacBook Pro Microphone")
                ok, msg = backend.switch_default_input("missing-device")
                self.assertFalse(ok)

    def test_macos_switch_without_cli(self):
        backend = MacOSBackend()
        with mock.patch.object(macos.shutil, "which", return_value=None):
            ok, msg = backend.switch_default_input("BlackHole")
            self.assertFalse(ok)
            self.assertIn("SwitchAudioSource", msg)

    def test_linux_switch_and_restore(self):
        backend = LinuxBackend()
        state = {"current": "alsa_output.pci.analog-stereo.monitor"}
        sources_text = (
            "Source #0\n\tName: alsa_output.pci.analog-stereo.monitor\n"
            "\tDescription: Monitor of Built-in Audio\n"
            "Source #1\n\tName: vobe_sink.monitor\n\tDescription: Monitor of VOBE-Mic\n"
        )

        def fake_pactl(*args):
            res = mock.Mock(returncode=0, stdout="", stderr="")
            if args == ("list", "sources"):
                res.stdout = sources_text
            elif args == ("get-default-source",):
                res.stdout = state["current"] + "\n"
            elif args and args[0] == "set-default-source":
                state["current"] = args[1]
            else:
                res.returncode = 1
            return res

        with mock.patch.object(LinuxBackend, "_which_pactl", staticmethod(lambda: "/usr/bin/pactl")):
            with mock.patch.object(backend, "_run_pactl", side_effect=fake_pactl):
                ok, msg = backend.switch_default_input("vobe_sink")
                self.assertTrue(ok, msg)
                self.assertEqual(state["current"], "vobe_sink.monitor")
                self.assertEqual(backend.current_default_input(), "vobe_sink.monitor")
                ok, msg = backend.restore_default_input()
                self.assertTrue(ok, msg)
                self.assertEqual(state["current"], "alsa_output.pci.analog-stereo.monitor")
                self.assertEqual(backend.current_default_input(), "alsa_output.pci.analog-stereo.monitor")
                ok, msg = backend.switch_default_input("no-such-source")
                self.assertFalse(ok)


class WindowsAudioHelperTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows COM 环境专用")
    def test_keyword_is_applied_to_cached_helper_after_status_probe(self):
        """状态查询用空关键字创建缓存实例后，切换仍应使用配置里的设备关键字。"""
        from src.core.platform.windows import WindowsBackend

        backend = object.__new__(WindowsBackend)
        helper = mock.Mock()
        helper._keyword = ""
        backend._default_audio = helper
        returned = backend._audio_input("CABLE Output")
        self.assertIs(returned, helper)
        helper.set_input_keyword.assert_called_once_with("CABLE Output")

    @unittest.skipUnless(sys.platform == "win32", "Windows COM 环境专用")
    def test_keyword_setter_normalizes_and_ignores_blank(self):
        from src.core.platform.windows_audio import DefaultAudioInput

        helper = DefaultAudioInput(mock.Mock(), "")
        helper.set_input_keyword("  CABLE Output  ")
        self.assertEqual(helper._keyword, "cable output")
        helper.set_input_keyword("   ")
        self.assertEqual(helper._keyword, "cable output")


class HotkeyTests(unittest.TestCase):
    def test_dashboard_hotkey_validation(self):
        from src.dashboard import VobeDashboard

        dummy = object.__new__(VobeDashboard)
        self.assertTrue(dummy._valid_hotkey("ctrl+shift+f"))
        self.assertTrue(dummy._valid_hotkey("cmd+c"))
        self.assertTrue(dummy._valid_hotkey("right+alt"))
        self.assertTrue(dummy._valid_hotkey("right+cmd"))
        self.assertFalse(dummy._valid_hotkey("bogus"))
        self.assertFalse(dummy._valid_hotkey(""))
        self.assertEqual(dummy._pretty_hotkey("cmd+c"), "Cmd+C")
        old_locale = i18n.get_locale()
        self.addCleanup(i18n.set_locale, old_locale)
        i18n.set_locale("zh-CN")
        self.assertEqual(dummy._pretty_hotkey("right+alt"), "右Alt")
        i18n.set_locale("en-US")
        self.assertEqual(dummy._pretty_hotkey("right+alt"), "Right Alt")
        self.assertEqual(dummy._pretty_hotkey("ctrl+win"), "Ctrl+Win")


if __name__ == "__main__":
    unittest.main(verbosity=2)

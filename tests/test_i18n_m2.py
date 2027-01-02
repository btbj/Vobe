# -*- coding: utf-8 -*-
"""多语言 M2 测试：电脑端 Tkinter 字典、结构化日志、去文案化逻辑与外部语言同步。"""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import config, i18n  # noqa: E402
from src.core import driver_check  # noqa: E402
from src.dashboard import COLORS, VobeDashboard  # noqa: E402

CATALOGS = {
    "zh-CN": json.loads((ROOT / "src/i18n/locales/zh-CN.json").read_text(encoding="utf-8")),
    "en-US": json.loads((ROOT / "src/i18n/locales/en-US.json").read_text(encoding="utf-8")),
}
CJK = re.compile("[\u4e00-\u9fff]")
PLACEHOLDER = re.compile(r"\{([a-zA-Z0-9_]+)\}")


class FakeLabel:
    def __init__(self, text: str = "") -> None:
        self.text = text
        self.last_kwargs: dict = {}

    def configure(self, **kw):
        self.last_kwargs = dict(kw)
        if "text" in kw:
            self.text = kw["text"]

    def cget(self, key: str):
        if key == "text":
            return self.text
        raise KeyError(key)


class FakeLogText:
    """最小 tk.Text 替身：只支持日志写入/重绘用到的 insert/delete/index/see/configure。"""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.state = "disabled"

    def insert(self, index: str, text: str) -> None:
        for part in text.split("\n")[:-1]:
            self.lines.append(part)

    def delete(self, start: str, end: str) -> None:
        if start == "1.0" and end == "end":
            self.lines.clear()
        elif end.endswith(".0"):
            try:
                keep = int(end.split(".")[0]) - 1
                del self.lines[max(0, keep):]
            except ValueError:
                pass

    def index(self, _index: str) -> str:
        return f"{len(self.lines) + 1}.0"

    def see(self, _index: str) -> None:
        pass

    def configure(self, **kw) -> None:
        if "state" in kw:
            self.state = kw["state"]

    def get(self, *_args) -> str:
        return "\n".join(self.lines)


def make_dash(locale: str = "zh-CN") -> VobeDashboard:
    dash = VobeDashboard.__new__(VobeDashboard)
    dash._locale = locale
    dash._modal_windows = []
    dash._hotkey_dialog = None
    dash._tooltip = None
    dash.cfg = {"locale": locale, "port": 8080, "audio": {"save_path": "recordings"}}
    dash.status = {}
    dash.hotkey_label = FakeLabel()
    return dash


class LocaleCatalogM2Tests(unittest.TestCase):
    def test_m2_keys_exist_in_both_locales(self):
        required = [
            "app.window_title", "top.hide", "top.show", "top.lang.short.zh", "top.lang.short.en",
            "top.lang.tooltip", "left.title", "left.pair.title", "left.frames",
            "route.title", "route.output.title", "route.out.sub.normal", "route.in.sub.normal",
            "config.hotkey.disabled", "config.hotkey.right", "config.save.clear",
            "modal.hotkey.title", "modal.hotkey.mode.hold", "modal.hotkey.error.syntax",
            "modal.clear.title", "driver.card.missing_name", "driver.card.unsupported_name",
            "driver.card.uninstall_copy",
            "driver.card.download", "driver.card.copy_guide_cmd",
            "drawer.log.title", "drawer.log.collapsed", "drawer.log.filter_hint",
            "drawer.strip.title", "drawer.strip.hint", "drawer.count.ok#other",
            "diag.service.label", "diag.rt_output.detail_error_code",
            "diag.macos.framework.label", "diag.linux.pactl.value.missing",
            "tray.quit", "tray.icon_title", "tray.notify.hidden",
            "log.dashboard.debug", "log.server.thread_error", "log.app.dashboard_started",
            "log.hotkey.updated", "log.hotkey.updated.hold", "log.hotkey.updated.toggle",
            "log.hotkey.cleared", "log.locale.dialogs_closed",
            "driver.uninstall.label.windows",
            "driver.uninstall.hint.macos", "driver.uninstall.hint.linux",
        ]
        for key in required:
            self.assertIn(key, CATALOGS["zh-CN"], key)
            self.assertIn(key, CATALOGS["en-US"], key)

    def test_english_catalog_has_no_chinese_except_language_button_label(self):
        # 语言选择按钮需要显示语言的自称（中文/English），因此英文目录里只允许这两个键含中文。
        allowed = {"top.lang.short.zh", "h5.lang.zh"}
        for key, value in CATALOGS["en-US"].items():
            if key in allowed:
                continue
            self.assertIsNone(CJK.search(value), f"{key}={value!r}")

    def test_placeholder_names_match_between_locales(self):
        zh, en = CATALOGS["zh-CN"], CATALOGS["en-US"]
        for key, zh_value in zh.items():
            if key not in en:
                continue
            self.assertEqual(sorted(PLACEHOLDER.findall(zh_value)),
                             sorted(PLACEHOLDER.findall(en[key])), key)
        for key, en_value in en.items():
            if key.endswith("#one") and key.replace("#one", "#other") in zh:
                other = en.get(key.replace("#one", "#other"), "")
                self.assertEqual(sorted(PLACEHOLDER.findall(en_value)),
                                 sorted(PLACEHOLDER.findall(other)), key)

    def test_english_length_budgets_key_values(self):
        en = CATALOGS["en-US"]
        for key in ("top.status.startup_error", "top.status.driver_missing",
                    "top.status.driver_partial", "top.status.recording",
                    "top.status.idle", "top.status.waiting"):
            self.assertLessEqual(len(en[key]), 22, key)
        self.assertLessEqual(len(en["left.pair.rotate"]), 10)
        self.assertLessEqual(len(en["left.pair.title"]), 22)
        self.assertLessEqual(len(en["drawer.strip.hint"]), 44)
        self.assertLessEqual(len(en["config.mic.desc"]), 22)
        self.assertLessEqual(len(en["modal.hotkey.title"]), 20)
        self.assertLessEqual(len(en["modal.hotkey.combo.title"]), 24)
        self.assertLessEqual(len(en["modal.hotkey.note"]), 64)

    def test_driver_uninstall_descriptor_exposes_translatable_codes(self):
        for platform in ("windows", "macos", "linux"):
            desc = driver_check._uninstall_descriptor(platform)
            self.assertTrue(desc.get("label_code"), platform)
            self.assertTrue(desc.get("hint_code"), platform)
            self.assertTrue(i18n.has_key(desc["label_code"]))
            self.assertTrue(i18n.has_key(desc["hint_code"]))
        self.assertEqual(driver_check._uninstall_descriptor("windows")["label_code"],
                         "driver.uninstall.label.windows")
        self.assertEqual(driver_check._uninstall_descriptor("macos")["label_code"],
                         "driver.card.uninstall_copy")


class DashboardDeTextLogicTests(unittest.TestCase):
    def setUp(self):
        self._old_locale = i18n.get_locale()
        i18n.reload_catalogs()
        i18n.set_locale("zh-CN")

    def tearDown(self):
        i18n.set_locale(self._old_locale)

    def test_audio_routing_is_structured_and_locale_aware(self):
        payload = {
            "output_keyword": "CABLE Input",
            "output_enabled": False,
            "current_input": "",
            "input_keyword": "CABLE Output",
        }
        route_zh = VobeDashboard._format_audio_routing(payload, {})
        self.assertEqual(route_zh["out_code"], "disabled")
        self.assertEqual(route_zh["out_name"], "CABLE Input")
        self.assertEqual(route_zh["in_code"], "configured")
        self.assertEqual(route_zh["in_name"], "CABLE Output")
        i18n.set_locale("en-US")
        route_en = VobeDashboard._format_audio_routing(payload, {})
        self.assertEqual(route_en["out_code"], "disabled")
        self.assertTrue(route_en["out_display"].endswith(" (off)"))
        self.assertTrue(route_en["in_display"].endswith(" (configured)"))

    def test_hotkey_helpers_do_not_depend_on_chinese_text(self):
        i18n.set_locale("zh-CN")
        dash = make_dash("zh-CN")
        self.assertEqual(dash._pretty_hotkey("right+alt"), "右Alt")
        self.assertEqual(dash._describe_hotkey({"voice_trigger": "off"}), "未启用")
        self.assertEqual(
            dash._describe_hotkey({"voice_trigger": "custom", "voice_hotkey": "ctrl+alt+v",
                                   "voice_mode": "toggle"}),
            "Ctrl+Alt+V · 单击",
        )
        i18n.set_locale("en-US")
        dash = make_dash("en-US")
        self.assertEqual(dash._pretty_hotkey("right+alt"), "Right Alt")
        self.assertEqual(dash._describe_hotkey({"voice_trigger": "off"}), "Off")
        self.assertEqual(
            dash._describe_hotkey({"voice_trigger": "custom", "voice_hotkey": "ctrl+alt+v",
                                   "voice_mode": "hold"}),
            "Ctrl+Alt+V · Hold",
        )
        self.assertEqual(dash._hotkey_log_label("ctrl+alt+v"), "Ctrl+Alt+V")
        self.assertEqual(dash._hotkey_log_label("right+alt"), "Right Alt")
        # 启用态只看结构化 enabled，不看显示文案
        dash._style_hotkey_button("未启用", True)
        self.assertEqual(dash.hotkey_label.text, "未启用")
        self.assertEqual(dash.hotkey_label.last_kwargs.get("fg"), COLORS["accent"])
        dash._style_hotkey_button("任意文案", False)
        self.assertEqual(dash.hotkey_label.text, "任意文案")
        self.assertEqual(dash.hotkey_label.last_kwargs.get("fg"), COLORS["text_disabled"])

    def test_drawer_toggle_uses_explicit_kind_and_locale(self):
        i18n.set_locale("zh-CN")
        hint = FakeLabel()
        log_toggle = {"kind": "log", "hint": hint}
        selfcheck_toggle = {"kind": "selfcheck", "hint": hint}
        dash = make_dash("zh-CN")
        dash._update_toggle_arrow(log_toggle, True)
        self.assertEqual(hint.text, "已折叠 · 点击标题栏展开")
        dash._update_toggle_arrow(log_toggle, False)
        self.assertEqual(hint.text, "正在输出最近日志")
        dash._update_toggle_arrow(selfcheck_toggle, False)
        self.assertEqual(hint.text, "17 项基线 · 平台专属项")

        i18n.set_locale("en-US")
        dash = make_dash("en-US")
        dash._update_toggle_arrow(log_toggle, True)
        self.assertEqual(hint.text, "Collapsed · Click to expand")
        dash._update_toggle_arrow(selfcheck_toggle, False)
        self.assertEqual(hint.text, "17 baseline checks · platform extras")

    def test_structured_log_history_redraws_in_new_locale(self):
        dash = make_dash("zh-CN")
        dash.log_text = FakeLogText()
        dash._log_entries = []
        dash._append_log_main({"code": "log.pair.rotated_code", "params": {"code": "654321"}})
        dash._append_log_main({"code": "log.status.waiting", "params": {}})
        self.assertEqual(len(dash._log_entries), 2)
        self.assertEqual(dash._log_entries[0]["code"], "log.pair.rotated_code")
        first_line = dash.log_text.lines[0]
        self.assertIn("配对码已更换为 654321", first_line)
        self.assertRegex(first_line, r"^\[\d\d:\d\d:\d\d\] ")

        i18n.set_locale("en-US")
        dash._locale = "en-US"
        dash._render_log_history()
        self.assertEqual(len(dash.log_text.lines), 2)
        self.assertIn("Pair code changed to 654321", dash.log_text.lines[0])
        self.assertIn("Waiting for status endpoint", dash.log_text.lines[1])

        # 缓存裁剪到最近 LOG_HISTORY_MAX 条
        for i in range(VobeDashboard.LOG_HISTORY_MAX + 20):
            dash._append_log_main({"code": "log.dashboard.debug", "params": {"detail": str(i)}})
        self.assertEqual(len(dash._log_entries), VobeDashboard.LOG_HISTORY_MAX)
        self.assertIn("419", dash._log_entries[-1]["params"]["detail"])

    def test_diagnostics_switch_language_and_use_message_codes(self):
        sample_status = {
            "platform": "windows",
            "host": "0.0.0.0",
            "port": 8080,
            "pair_code": "123456",
            "connected": 1,
            "https_enabled": True,
            "has_cert": True,
            "tls_bound": True,
            "discovery": {"enabled": True, "running": True},
            "audio": {"stats": {"frames": 5}, "save_enabled": False,
                      "level": {"peak": 0.5},
                      "rt_output": {"enabled": True, "device": "CABLE Input",
                                    "state": "running", "queued_ms": 10}},
            "audio_uplink": {"active": True},
            "default_input": {
                "enabled": True, "switched": True,
                "message": "旧中文缓存", "message_code": "msg.di.switched",
                "params": {"device": "CABLE Output"}, "code": "switched",
                "cli_missing": False,
            },
            "platform_permission": {"ok": True, "message": "旧中文缓存",
                                    "message_code": "msg.perm.windows.ready", "params": {}},
            "audio_driver": {"state": "ready", "name": "VB-Cable",
                             "message": "旧中文缓存", "message_code": "driver.state.ready",
                             "params": {"name": "VB-Cable", "matched": "CABLE Input"}},
        }
        dash = make_dash("zh-CN")
        dash.status = sample_status
        zh_items = {i["id"]: i for i in dash._build_diagnostics()}
        self.assertEqual(zh_items["startup"]["label"], "服务启动")
        self.assertEqual(zh_items["ws"]["value"], "1 台已连接")
        self.assertIn("已切换", zh_items["mic_switch"]["detail"])

        i18n.set_locale("en-US")
        dash._locale = "en-US"
        en_items = {i["id"]: i for i in dash._build_diagnostics()}
        self.assertEqual(en_items["startup"]["label"], "Service startup")
        self.assertEqual(en_items["ws"]["value"], "1 connected")
        self.assertIn("CABLE Output", en_items["mic_switch"]["detail"])
        self.assertNotIn("旧中文缓存", en_items["mic_switch"]["detail"])
        self.assertEqual(en_items["driver"]["label"], "Local driver")
        self.assertIn("VB-Cable", en_items["driver"]["value"])
        self.assertEqual(en_items["cert"]["state"], "ok")
        self.assertIn("HTTPS", str(en_items["scheme"]["value"]))

    def test_platform_extra_diagnostics_use_structured_fields_in_english(self):
        i18n.set_locale("en-US")
        dash = make_dash("en-US")
        extra = dash._platform_extra_diagnostics(
            "linux",
            {"ok": False, "message": "old text", "message_code": "msg.perm.linux.wayland"},
            {"enabled": True, "message": "old text", "message_code": "msg.di.cli_missing",
             "code": "cli_missing", "cli_missing": True},
            {},
        )
        by_id = {i["id"]: i for i in extra}
        self.assertEqual(by_id["linux_inject"]["label"], "X11 injection")
        self.assertEqual(by_id["linux_inject"]["value"], "Native Wayland session")
        self.assertEqual(by_id["linux_pactl"]["value"], "pactl missing")
        for item in extra:
            self.assertIsNone(CJK.search(item["label"]), item)
            self.assertIsNone(CJK.search(item["value"]), item)
        mac = dash._platform_extra_diagnostics(
            "macos",
            {"ok": False, "message": "old", "message_code": "msg.perm.macos.error"},
            {"enabled": True, "message_code": "msg.di.cli_missing", "code": "cli_missing",
             "cli_missing": True},
            {},
        )
        mac_by_id = {i["id"]: i for i in mac}
        self.assertEqual(mac_by_id["macos_framework"]["label"], "Framework load")
        self.assertEqual(mac_by_id["macos_cli"]["value"], "SwitchAudioSource missing")

    def test_apply_locale_persists_config_and_updates_global_locale(self):
        dash = make_dash("zh-CN")
        dash._close_transient_dialogs = lambda: None
        saved = []
        with mock.patch.object(config, "save_config", side_effect=lambda cfg: saved.append(cfg["locale"])):
            dash._apply_locale("en-US")
        self.assertEqual(dash._locale, "en-US")
        self.assertEqual(dash.cfg["locale"], "en-US")
        self.assertEqual(saved, ["en-US"])
        self.assertEqual(i18n.get_locale(), "en-US")

        # 外部同步（persist=False）不写文件，但同步内存配置与全局 locale
        dash2 = make_dash("en-US")
        dash2._close_transient_dialogs = lambda: None
        with mock.patch.object(config, "save_config", side_effect=AssertionError("must not save")):
            dash2._apply_locale("zh-CN", persist=False)
        self.assertEqual(dash2._locale, "zh-CN")
        self.assertEqual(dash2.cfg["locale"], "zh-CN")
        self.assertEqual(i18n.get_locale(), "zh-CN")

    def test_render_status_follows_remote_locale_without_persisting(self):
        dash = make_dash("zh-CN")
        dash.status = {"locale": "en-US"}
        calls = []
        dash._apply_locale = lambda locale, persist=True: calls.append((locale, persist))
        dash.render_status()
        self.assertEqual(calls, [("en-US", False)])

    def test_append_log_accepts_code_placeholder_without_kwarg_conflict(self):
        dash = make_dash("zh-CN")
        dash.log_text = FakeLogText()
        dash._log_entries = []
        dash.append_log("log.pair.rotated_code", code="654321")
        self.assertEqual(dash._log_entries[-1]["code"], "log.pair.rotated_code")
        self.assertEqual(dash._log_entries[-1]["params"], {"code": "654321"})
        self.assertIn("654321", dash.log_text.lines[-1])

    def test_local_locale_switch_updates_stale_status_snapshot(self):
        # 真实场景：状态快照还是 old locale，点击顶栏语言后重建里会再跑 render_status；
        # 快照必须先同步为目标语言，否则会被误判为“手机端外部切换”而弹回旧语言。
        dash = make_dash("zh-CN")
        dash.status = {"locale": "zh-CN"}
        dash._close_transient_dialogs = lambda: None
        with mock.patch.object(config, "save_config"):
            dash._apply_locale("en-US")
        self.assertEqual(dash._locale, "en-US")
        self.assertEqual(dash.status["locale"], "en-US")
        dash.toggle_language()
        self.assertEqual(dash._locale, "zh-CN")
        self.assertEqual(dash.status["locale"], "zh-CN")

    def test_tray_texts_refresh_on_locale_switch(self):
        class FakeTray:
            def __init__(self):
                self.title = ""
                self.update_menu_calls = 0

            def update_menu(self):
                self.update_menu_calls += 1

        i18n.set_locale("en-US")
        dash = make_dash("en-US")
        dash._tray = FakeTray()
        dash._refresh_tray_texts()
        self.assertEqual(dash._tray.title, "VOBE · Phone remote")
        self.assertEqual(dash._tray.update_menu_calls, 1)
        i18n.set_locale("zh-CN")
        dash._tray.title = ""
        dash._refresh_tray_texts()
        self.assertEqual(dash._tray.title, "VOBE · 手机遥控器")

    def test_localized_message_prefers_code_and_params_over_stale_cache(self):
        dash = make_dash("en-US")
        payload = {"message": "旧中文", "message_code": "msg.di.switched",
                   "params": {"device": "CABLE Output"}}
        self.assertEqual(dash._localized_message(payload),
                         i18n.render("msg.di.switched", {"device": "CABLE Output"}, "en-US"))
        self.assertEqual(dash._localized_message({"message": "legacy only"}), "legacy only")
        self.assertEqual(dash._localized_message({}, "fallback"), "fallback")

    def test_count_plural_uses_english_one_and_other(self):
        i18n.set_locale("en-US")
        self.assertIn("ok", i18n.t("drawer.count.ok", count=2))
        self.assertEqual(i18n.render("drawer.count.error", {"count": 1}, "en-US"),
                         "1 error")
        self.assertEqual(i18n.render("drawer.count.error", {"count": 3}, "en-US"),
                         "3 errors")


if __name__ == "__main__":
    unittest.main()

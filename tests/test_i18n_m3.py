# -*- coding: utf-8 -*-
"""M3 手机端 H5 多语言静态/字典/接线验收测试。"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCALES = ROOT / "src" / "i18n" / "locales"
INDEX = ROOT / "static" / "index.html"
APP = ROOT / "static" / "app.js"
STYLE = ROOT / "static" / "style.css"

CJK = re.compile("[\u4e00-\u9fff]")
PLACEHOLDER = re.compile(r"\{([a-zA-Z0-9_]+)\}")
FALLBACK_RE = re.compile(r"/\* I18N-FALLBACK:START \*/.*?/\* I18N-FALLBACK:END \*/", re.S)
HTML_FALLBACK_RE = re.compile(r"<!-- I18N-FALLBACK:START.*?<!-- I18N-FALLBACK:END -->", re.S)


def load_catalog(locale: str) -> dict[str, str]:
    return json.loads((LOCALES / f"{locale}.json").read_text(encoding="utf-8"))


def strip_js_comments(source: str) -> str:
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
    return re.sub(r"//[^\n]*", "", source)


def strip_html_for_text_scan(source: str) -> str:
    source = re.sub(r"<!--.*?-->", "", source, flags=re.S)
    source = re.sub(r"<script\b.*?</script>", "", source, flags=re.S | re.I)
    source = re.sub(r"<style\b.*?</style>", "", source, flags=re.S | re.I)
    source = re.sub(r"<svg\b.*?</svg>", "", source, flags=re.S | re.I)
    source = re.sub(r"<[^>]+>", " ", source)
    return source


class TestM3Catalogs(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.zh = load_catalog("zh-CN")
        cls.en = load_catalog("en-US")
        cls.app = APP.read_text(encoding="utf-8")
        cls.html = INDEX.read_text(encoding="utf-8")
        cls.css = STYLE.read_text(encoding="utf-8")

    def test_h5_keys_exist_in_both_locales_and_are_aligned(self):
        zh_h5 = {k for k in self.zh if k.startswith("h5.")}
        en_h5 = {k for k in self.en if k.startswith("h5.")}
        self.assertGreaterEqual(len(zh_h5), 120, "h5 字典键数量不足")
        # 除英文复数 #one 外，两端 h5 键集合必须完全一致
        self.assertEqual(zh_h5, {k for k in en_h5 if k != "h5.audio.sent#one"})
        self.assertIn("h5.audio.sent#one", self.en)
        self.assertIn("h5.audio.sent#other", self.zh)
        self.assertIn("h5.audio.sent#other", self.en)

    def test_required_h5_sections_present(self):
        required = [
            "h5.doc.title", "h5.status.connecting", "h5.status.connected_idle",
            "h5.status.recording", "h5.status.finishing", "h5.status.permission_limited",
            "h5.status.output_error", "h5.status.auth_failed", "h5.status.disconnected",
            "h5.theme.toggle", "h5.theme.to_dark", "h5.theme.to_light", "h5.top.settings",
            "h5.banner.default_title", "h5.banner.secure.title", "h5.banner.secure.code",
            "h5.banner.support.title", "h5.banner.auth.title", "h5.banner.rt.title",
            "h5.banner.rt.buffer_code", "h5.banner.permission.title", "h5.banner.permission.code",
            "h5.track.aria", "h5.track.hint1", "h5.track.hint2", "h5.wheel.aria", "h5.wheel.label",
            "h5.keys.aria", "h5.key.aria", "h5.key.copy", "h5.key.paste", "h5.key.enter",
            "h5.key.backspace", "h5.key.switch_window", "h5.key.escape",
            "h5.voice.hold", "h5.voice.toggle", "h5.voice.hold_end", "h5.voice.toggle_end",
            "h5.voice.hold_after_connect", "h5.voice.requesting", "h5.voice.need_https",
            "h5.voice.browser_unsupported", "h5.voice.unavailable", "h5.voice.busy_other_device",
            "h5.voice.allow_in_browser", "h5.voice.check_output", "h5.voice.releasing",
            "h5.voice.hotkey_off", "h5.voice.hotkey_held", "h5.voice.hotkey_ready",
            "h5.voice.hotkey_summary", "h5.ime.mode.hold", "h5.ime.mode.toggle",
            "h5.ime.trigger.off", "h5.ime.trigger.wechat", "h5.ime.trigger.doubao",
            "h5.ime.trigger.custom", "h5.hotkey.right", "h5.hotkey.unbound",
            "h5.audio.sent_zero", "h5.audio.sent#other", "h5.audio.denied",
            "h5.audio.uplink_ok_output_fail", "h5.audio.wait_tail", "h5.audio.unavailable",
            "h5.audio.status_fetch_failed", "h5.audio.network_congested",
            "h5.audio.send_interrupted", "h5.audio.send_failed", "h5.audio.network_ended",
            "h5.audio.busy_other_device", "h5.audio.busy_other", "h5.audio.pc_stopped",
            "h5.audio.session_updated", "h5.audio.init_failed", "h5.audio.start_failed",
            "h5.audio.recorder_error", "h5.audio.ready_hold", "h5.audio.ready_toggle",
            "h5.audio.connect_error_detail", "h5.audio.connect_error_tls",
            "h5.audio.error_generic", "h5.audio.tail_timeout", "h5.audio.output_error",
            "h5.stats.idle", "h5.stats.unavailable", "h5.stats.link_error",
            "h5.stats.finishing", "h5.stats.disconnected",
            "h5.drawer.title", "h5.drawer.reconnect", "h5.settings.pair.title",
            "h5.settings.pair.desc", "h5.settings.pair.aria", "h5.settings.sens.title",
            "h5.settings.sens.desc", "h5.settings.wheel.title", "h5.settings.wheel.desc",
            "h5.settings.clients.title", "h5.settings.clients.desc", "h5.settings.platform.title",
            "h5.settings.platform.desc", "h5.settings.language.title", "h5.settings.language.desc",
            "h5.settings.language.switch", "h5.lang.zh", "h5.lang.en", "h5.settings.mic.title",
            "h5.settings.mic.desc", "h5.settings.mic.aria", "h5.settings.output.title",
            "h5.settings.output.role", "h5.settings.permission.title", "h5.settings.permission.desc",
            "h5.settings.security_note", "h5.output.running", "h5.output.error",
            "h5.output.disabled", "h5.output.idle", "h5.output.state_detail",
            "h5.permission.checking", "h5.permission.insecure", "h5.permission.unsupported",
            "h5.permission.granted", "h5.permission.denied", "h5.permission.available",
        ]
        for key in required:
            self.assertIn(key, self.zh, f"zh 缺少 {key}")
            self.assertIn(key, self.en, f"en 缺少 {key}")

    def test_h5_placeholder_names_match_between_locales(self):
        for key, zh_value in self.zh.items():
            if not key.startswith("h5.") or key not in self.en:
                continue
            self.assertEqual(
                set(PLACEHOLDER.findall(zh_value)),
                set(PLACEHOLDER.findall(self.en[key])),
                f"{key}: zh={zh_value!r} en={self.en[key]!r}",
            )

    def test_english_catalog_has_no_chinese_except_language_names(self):
        allowed = {"top.lang.short.zh", "h5.lang.zh"}
        for key, value in self.en.items():
            if key in allowed:
                continue
            self.assertIsNone(CJK.search(value), f"{key}={value!r}")

    def test_english_length_budgets(self):
        en = self.en
        # 状态条：Recording · 128 实际渲染长度不超过 18
        status_samples = {
            "h5.status.connected_idle": "Connected · Idle",
            "h5.status.recording": en["h5.status.recording"].format(frames=128),
            "h5.status.finishing": en["h5.status.finishing"],
            "h5.status.permission_limited": en["h5.status.permission_limited"],
            "h5.status.output_error": en["h5.status.output_error"],
            "h5.status.auth_failed": en["h5.status.auth_failed"],
            "h5.status.disconnected": en["h5.status.disconnected"],
        }
        for key, text in status_samples.items():
            self.assertLessEqual(len(text), 18, f"{key}={text!r}")
        # 触控板提示每行 <= 26
        self.assertLessEqual(len(en["h5.track.hint1"]), 26)
        self.assertLessEqual(len(en["h5.track.hint2"]), 26)
        # 滚轮竖排短词
        self.assertLessEqual(len(en["h5.wheel.label"]), 8)
        # 语音大按钮 <= 20
        for key in (
            "h5.voice.hold", "h5.voice.toggle", "h5.voice.hold_end", "h5.voice.toggle_end",
            "h5.voice.hold_after_connect", "h5.voice.requesting", "h5.voice.need_https",
            "h5.voice.browser_unsupported", "h5.voice.unavailable", "h5.voice.busy_other_device",
        ):
            self.assertLessEqual(len(en[key]), 20, f"{key}={en[key]!r}")
        # 键帽主名：switch_window 必须为 Switch；copy/paste/enter/escape 不超过 7
        self.assertEqual(en["h5.key.switch_window"], "Switch")
        for key in ("h5.key.copy", "h5.key.paste", "h5.key.enter", "h5.key.escape"):
            self.assertLessEqual(len(en[key]), 7, f"{key}={en[key]!r}")
        # 电平 meta 单行省略（保守上限 40）
        self.assertLessEqual(len(en["h5.audio.sent#other"].format(count=128)), 40)
        self.assertLessEqual(len(en["h5.audio.sent_zero"]), 40)
        # banner 标题 <= 46
        for key in (
            "h5.banner.secure.title", "h5.banner.support.title", "h5.banner.auth.title",
            "h5.banner.rt.title", "h5.banner.permission.title",
        ):
            self.assertLessEqual(len(en[key]), 46, f"{key}={en[key]!r}")
        # 设置行标题 <= 18，说明 <= 30
        for key, value in en.items():
            if key.startswith("h5.settings.") and key.endswith(".title"):
                self.assertLessEqual(len(value), 18, f"{key}={value!r}")
            if key.startswith("h5.settings.") and key.endswith(".desc"):
                self.assertLessEqual(len(value), 30, f"{key}={value!r}")
        # 安全说明 <= 220 可滚动
        self.assertLessEqual(len(en["h5.settings.security_note"]), 220)

    def test_plural_keys_render_through_i18n_catalog(self):
        import sys

        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from src import i18n

        self.assertEqual(i18n.render("h5.audio.sent", {"count": 1}, locale="en-US"), "WebM/Opus · 1 frame sent")
        self.assertEqual(i18n.render("h5.audio.sent", {"count": 3}, locale="en-US"), "WebM/Opus · 3 frames sent")
        self.assertEqual(i18n.render("h5.audio.sent", {"count": 3}, locale="zh-CN"), "WebM/Opus · 已传 3 分片")


class TestM3StaticFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.zh = load_catalog("zh-CN")
        cls.en = load_catalog("en-US")
        cls.html = INDEX.read_text(encoding="utf-8")
        cls.app = APP.read_text(encoding="utf-8")
        cls.css = STYLE.read_text(encoding="utf-8")
        cls.app_no_fallback = FALLBACK_RE.sub("", cls.app)

    def test_index_uses_i18n_attributes_and_chinese_only_as_fallback(self):
        self.assertIn("<!-- I18N-FALLBACK:START", self.html)
        self.assertIn("<!-- I18N-FALLBACK:END -->", self.html)
        self.assertTrue(HTML_FALLBACK_RE.search(self.html))
        fallback_removed = HTML_FALLBACK_RE.sub("", self.html)
        text_only = strip_html_for_text_scan(fallback_removed)
        self.assertIsNone(CJK.search(text_only), f"fallback 块外存在业务中文: {CJK.search(text_only)}")
        keys = set(re.findall(r'data-i18n="([^"]+)"', self.html))
        for spec in re.findall(r'data-i18n-attr="([^"]+)"', self.html):
            for pair in spec.split(","):
                self.assertIn(":", pair)
                keys.add(pair.split(":", 1)[1].strip())
        self.assertGreaterEqual(len(keys), 35)
        for key in keys:
            self.assertIn(key, self.zh, key)
            self.assertIn(key, self.en, key)

    def test_index_has_required_h5_markup(self):
        self.assertIn('id="lang-btn"', self.html)
        self.assertIn('id="language-row"', self.html)
        self.assertEqual(self.html.count('class="set-row"'), 9, "设置抽屉应为 9 个设置行")
        self.assertEqual(self.html.count('class="set-row" id="language-row"'), 1)
        self.assertIn('id="drawer-rt-device"', self.html)
        self.assertIn('id="mic-permission"', self.html)
        self.assertIn('data-i18n="h5.settings.security_note"', self.html)
        self.assertNotIn("style.css?v=20270102-theme", self.html)
        self.assertNotIn("app.js?v=20270102-theme", self.html)
        self.assertIn("app.js?v=20270102-m3", self.html)

    def test_css_has_language_button_with_existing_tokens(self):
        self.assertIn(".lang-btn", self.css)
        block = self.css.split(".lang-btn", 1)[1].split("}", 1)[0] + "}"
        for token in ("var(--channel)", "var(--line)", "var(--accent)"):
            self.assertIn(token, block)
        self.assertNotRegex(block, r"#[0-9a-fA-F]{3,8}")

    def test_app_js_has_i18n_runtime_and_fallback(self):
        self.assertIn("I18N-FALLBACK:START", self.app)
        self.assertIn("function t(key, params)", self.app)
        self.assertIn("function applyLocale()", self.app)
        self.assertIn("function ensureLocale(", self.app)
        self.assertIn("function switchLanguage()", self.app)
        self.assertIn("fetch(`/api/i18n/${encodeURIComponent(target)}`", self.app)
        self.assertIn("document.documentElement.lang = locale", self.app)
        self.assertIn("document.title = docTitle", self.app)
        self.assertIn("data-i18n-attr", self.app)
        self.assertIn("type: 'config_set', locale: target", self.app)
        self.assertIn("console.warn('VOBE i18n catalog unavailable; keeping Chinese fallback'", self.app)
        self.assertIn("h5.hotkey.right", self.app)
        self.assertIn("h5.hotkey.unbound", self.app)
        self.assertIn("i18nWarned", self.app)
        # 录音中切语言只重绘文案，不得在 applyLocale 内调用停止/结束录音或重连
        apply_block = self.app.split("function applyLocale()", 1)[1].split("\n  }", 1)[0]
        for forbidden in ("stopRecording(", "forceStopLocalRecording(", "connect(", "new WebSocket"):
            self.assertNotIn(forbidden, apply_block)
        # 既有有序发送/结束链逻辑保持
        self.assertIn("session.chain = session.chain.then(async () =>", self.app)
        self.assertIn("audioInfoNotice", self.app)

    def test_app_js_has_no_chinese_business_text_outside_fallback(self):
        stripped = strip_js_comments(self.app_no_fallback)
        self.assertIsNone(CJK.search(stripped), f"app.js fallback 外仍存在中文: {CJK.search(stripped)}")

    def test_app_js_literal_h5_keys_exist_in_catalogs(self):
        keys = set(re.findall(r"['\"](h5\.[a-zA-Z0-9_#.]+)['\"]", self.app_no_fallback))
        self.assertGreaterEqual(len(keys), 60)
        for key in keys:
            if key == "h5.audio.sent":
                continue  # 复数基键由 #one/#other 提供
            self.assertIn(key, self.zh, f"zh 缺少 {key}")
            self.assertIn(key, self.en, f"en 缺少 {key}")

    def test_fallback_block_contains_zh_h5_catalog(self):
        match = FALLBACK_RE.search(self.app)
        self.assertIsNotNone(match)
        block = match.group(0)
        payload = block.split("/* I18N-FALLBACK:START */", 1)[1].split("/* I18N-FALLBACK:END */", 1)[0]
        data = json.loads(payload)
        zh_h5 = {k: v for k, v in self.zh.items() if k.startswith("h5.")}
        self.assertEqual(set(data), set(zh_h5))
        for key, value in zh_h5.items():
            self.assertEqual(data[key], value, key)


if __name__ == "__main__":
    unittest.main()

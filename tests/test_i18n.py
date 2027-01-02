# -*- coding: utf-8 -*-
"""多语言基础设施（M0）测试：字典对齐、格式化、复数、回退、配置与接口。"""
from __future__ import annotations

import json
import logging
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import config, i18n, server  # noqa: E402
from src.i18n import formatter  # noqa: E402


class CatalogAlignmentTests(unittest.TestCase):
    def setUp(self):
        self.zh = json.loads((ROOT / "src/i18n/locales/zh-CN.json").read_text(encoding="utf-8"))
        self.en = json.loads((ROOT / "src/i18n/locales/en-US.json").read_text(encoding="utf-8"))

    def test_values_are_non_empty_strings_and_flat_keys(self):
        for catalog in (self.zh, self.en):
            self.assertTrue(catalog)
            for key, value in catalog.items():
                self.assertIsInstance(key, str)
                self.assertIsInstance(value, str)
                self.assertTrue(key.strip())
                self.assertIn(".", key)
                self.assertTrue(value.strip(), f"空文案: {key}")

    def test_key_sets_aligned_with_plural_exception(self):
        zh_keys = set(self.zh)
        en_keys = set(self.en)
        # 中文不写 #one；除 #one 外两语言键集合完全一致。
        self.assertFalse([k for k in zh_keys if k.endswith("#one")])
        self.assertEqual(
            {k for k in zh_keys if not k.endswith("#one")},
            {k for k in en_keys if not k.endswith("#one")},
        )

    def test_plural_keys_paired_in_english(self):
        en_keys = set(self.en)
        plural_bases = {k[: -len("#other")] for k in en_keys if k.endswith("#other")}
        self.assertTrue(plural_bases)
        for base in plural_bases:
            self.assertIn(f"{base}#one", en_keys, f"英文缺少 #one: {base}")
            self.assertIn(f"{base}#other", en_keys, f"英文缺少 #other: {base}")
            self.assertIn(f"{base}#other", set(self.zh), f"中文缺少 #other: {base}")

    def test_placeholders_match_for_shared_keys(self):
        for key in set(self.zh) & set(self.en):
            self.assertEqual(
                formatter.extract_placeholders(self.zh[key]),
                formatter.extract_placeholders(self.en[key]),
                f"占位符不一致: {key}",
            )


class FormatterTests(unittest.TestCase):
    def test_extract_and_single_pass_substitution(self):
        self.assertEqual(formatter.extract_placeholders("{a} 与 {b} 和 {a}"), {"a", "b"})
        self.assertEqual(formatter.format_text("{a} {b}", {"a": "X"}), "X {b}")
        # 替换值里的 {b} 不参与二次展开
        self.assertEqual(formatter.format_text("{a} {b}", {"a": "{b}", "b": "Y"}), "{b} Y")

    def test_plural_categories(self):
        self.assertEqual(formatter.plural_category("en-US", 1), "one")
        self.assertEqual(formatter.plural_category("en-US", 0), "other")
        self.assertEqual(formatter.plural_category("en-US", 2), "other")
        self.assertEqual(formatter.plural_category("en-US", "1"), "one")
        self.assertEqual(formatter.plural_category("zh-CN", 1), "other")

    def test_plural_and_fallback_selection(self):
        en = {
            "msg.frames#one": "{count} frame",
            "msg.frames#other": "{count} frames",
            "msg.only_other#other": "{count} items",
            "exact": "Exact",
        }
        self.assertEqual(formatter.format_from(en, "msg.frames", {"count": 1}, "en-US"), "1 frame")
        self.assertEqual(formatter.format_from(en, "msg.frames", {"count": 3}, "en-US"), "3 frames")
        self.assertEqual(formatter.format_from(en, "msg.only_other", {"count": 1}, "en-US"), "1 items")
        self.assertEqual(formatter.format_from(en, "exact", {"count": 1}, "en-US"), "Exact")
        self.assertIsNone(formatter.format_from(en, "missing", {}, "en-US"))
        self.assertIsNone(formatter.format_from(en, "msg.frames", {}, "en-US"))


class LocaleResolutionTests(unittest.TestCase):
    def setUp(self):
        self._old_locale = i18n.get_locale()

    def tearDown(self):
        i18n._set_effective(self._old_locale)

    def test_available_and_normalize(self):
        self.assertEqual(i18n.available_locales(), ["zh-CN", "en-US"])
        self.assertEqual(i18n.normalize_locale_setting(None), "auto")
        self.assertEqual(i18n.normalize_locale_setting(""), "auto")
        self.assertEqual(i18n.normalize_locale_setting("auto"), "auto")
        self.assertEqual(i18n.normalize_locale_setting("zh-CN"), "zh-CN")
        self.assertEqual(i18n.normalize_locale_setting("en-US"), "en-US")
        self.assertIsNone(i18n.normalize_locale_setting("fr-FR"))
        self.assertIsNone(i18n.normalize_locale_setting("zh-TW"))

    def test_match_language_by_primary_subtag(self):
        self.assertEqual(i18n.match_language("zh-Hans-CN"), "zh-CN")
        self.assertEqual(i18n.match_language("zh_TW"), "zh-CN")
        self.assertEqual(i18n.match_language("zh"), "zh-CN")
        self.assertEqual(i18n.match_language("en-GB"), "en-US")
        self.assertEqual(i18n.match_language("fr-FR"), "en-US")
        self.assertEqual(i18n.match_language("ja-JP"), "en-US")
        self.assertEqual(i18n.match_language(""), "en-US")
        self.assertEqual(i18n.match_language(None), "en-US")

    def test_default_fallback_locale_is_english(self):
        self.assertEqual(i18n.FALLBACK_LOCALE, "en-US")
        self.assertEqual(i18n.DEFAULT_LOCALE, "en-US")
        self.assertEqual(i18n.SOURCE_LOCALE, "zh-CN")
        self.assertEqual(i18n.messages_for("fr-FR")["top.status.waiting"], "Waiting for phone")
        # 不受支持的具体 locale 值回退默认回退语言 en-US；系统 zh-TW 由 match_language 优先映射 zh-CN。
        self.assertEqual(i18n.messages_for("zh-TW")["top.status.waiting"], "Waiting for phone")

    def test_resolve_locale_auto_and_explicit(self):
        self.assertEqual(i18n.resolve_locale("en-US", system_lang="zh-CN"), "en-US")
        self.assertEqual(i18n.resolve_locale("zh-CN", system_lang="en-US"), "zh-CN")
        self.assertEqual(i18n.resolve_locale("auto", system_lang="en-GB"), "en-US")
        self.assertEqual(i18n.resolve_locale("auto", system_lang="zh-TW"), "zh-CN")
        self.assertEqual(i18n.resolve_locale("auto", system_lang="zh-CN"), "zh-CN")
        self.assertEqual(i18n.resolve_locale("auto", system_lang="fr-FR"), "en-US")
        self.assertEqual(i18n.resolve_locale("auto", system_lang="ja-JP"), "en-US")
        self.assertEqual(i18n.resolve_locale("auto", system_lang=""), "en-US")
        self.assertEqual(i18n.resolve_locale(None, system_lang="en-US"), "en-US")
        self.assertEqual(i18n.resolve_locale("fr-FR", system_lang="en-US"), "en-US")
        self.assertEqual(i18n.resolve_locale("fr-FR", system_lang="zh-CN"), "zh-CN")

    def test_auto_uses_system_ui_language(self):
        with mock.patch.object(i18n, "system_ui_language", return_value="en-GB"):
            self.assertEqual(i18n.resolve_locale("auto"), "en-US")
            self.assertEqual(i18n.set_locale("auto"), "en-US")
        with mock.patch.object(i18n, "system_ui_language", return_value="zh-TW"):
            self.assertEqual(i18n.resolve_locale("auto"), "zh-CN")
            self.assertEqual(i18n.set_locale("auto"), "zh-CN")
        with mock.patch.object(i18n, "system_ui_language", return_value="fr-FR"):
            self.assertEqual(i18n.resolve_locale("auto"), "en-US")
            self.assertEqual(i18n.set_locale("auto"), "en-US")

    def test_set_locale_valid_auto_and_invalid_fallback(self):
        self.assertEqual(i18n.set_locale("en-US"), "en-US")
        self.assertEqual(i18n.get_locale(), "en-US")
        self.assertEqual(i18n.set_locale("zh-CN"), "zh-CN")
        with mock.patch.object(i18n, "system_ui_language", return_value="en-US"):
            self.assertEqual(i18n.set_locale("auto"), "en-US")
        with mock.patch.object(i18n, "system_ui_language", return_value="zh-CN"):
            self.assertEqual(i18n.set_locale(None), "zh-CN")
        with mock.patch.object(i18n, "system_ui_language", return_value="ja-JP"):
            self.assertEqual(i18n.set_locale(None), "en-US")
        # 非法/不受支持的语言值走默认回退 en-US。
        self.assertEqual(i18n.set_locale("fr-FR"), "en-US")
        self.assertEqual(i18n.set_locale("zh-TW"), "en-US")

    def test_set_locale_restores_supported_only(self):
        self.assertEqual(i18n._set_effective("zh-TW"), "en-US")
        self.assertEqual(i18n.set_locale("zh-TW"), "en-US")


class TranslationTests(unittest.TestCase):
    def setUp(self):
        i18n.reload_catalogs()
        self._old_locale = i18n.get_locale()
        i18n.set_locale("zh-CN")

    def tearDown(self):
        i18n.reload_catalogs()
        i18n._set_effective(self._old_locale)

    def test_zh_and_en_translation(self):
        self.assertEqual(i18n.t("top.status.waiting"), "等待手机接入")
        self.assertEqual(i18n.t("err.bad_message", type="wheel"), "未知指令: wheel")
        i18n.set_locale("en-US")
        self.assertEqual(i18n.t("top.status.waiting"), "Waiting for phone")
        self.assertEqual(i18n.t("err.bad_message", type="wheel"), "Unknown command: wheel")

    def test_plural_translation(self):
        self.assertEqual(i18n.t("msg.frames", count=1), "1 个分片")
        self.assertEqual(i18n.t("msg.frames", count=5), "5 个分片")
        i18n.set_locale("en-US")
        self.assertEqual(i18n.t("msg.frames", count=1), "1 frame")
        self.assertEqual(i18n.t("msg.frames", count=0), "0 frames")
        self.assertEqual(i18n.t("msg.clients", count=2), "2 clients connected")

    def test_missing_param_keeps_placeholder(self):
        i18n.set_locale("en-US")
        self.assertEqual(i18n.t("log.rt.error"), "Realtime output error: {detail}")

    def test_missing_key_returns_key_and_warns_once(self):
        with self.assertLogs("vobe.i18n", level="WARNING") as cm:
            first = i18n.t("no.such.key")
            second = i18n.t("no.such.key")
        self.assertEqual(first, "no.such.key")
        self.assertEqual(second, "no.such.key")
        self.assertEqual(len(cm.output), 1)
        self.assertIn("missing i18n key", cm.output[0])
        self.assertIn("no.such.key", cm.output[0])

    def test_fallback_to_default_locale_then_key(self):
        with mock.patch.object(i18n, "_catalogs", {
            "zh-CN": {"only.zh": "中文 {name}"},
            "en-US": {"en.only": "English {name}"},
        }):
            # 中文界面缺键时回退默认回退语言 en-US。
            i18n.set_locale("zh-CN")
            self.assertEqual(i18n.t("en.only", name="A"), "English A")
            self.assertEqual(i18n.t("en.only"), "English {name}")
            self.assertEqual(i18n.t("only.zh", name="A"), "中文 A")
            # 英文界面缺键时同语言无候选，最终返回键名。
            i18n.set_locale("en-US")
            self.assertEqual(i18n.t("only.zh"), "only.zh")
            self.assertEqual(i18n.t("missing.key"), "missing.key")

    def test_plural_fallback_to_default_locale(self):
        with mock.patch.object(i18n, "_catalogs", {
            "zh-CN": {},
            "en-US": {"msg.items#other": "{count} items"},
        }), mock.patch.object(i18n, "_warned_missing", set()):
            i18n.set_locale("zh-CN")
            self.assertEqual(i18n.t("msg.items", count=2), "2 items")


class CatalogLoadingTests(unittest.TestCase):
    def setUp(self):
        i18n.reload_catalogs()
        self._old_locale = i18n.get_locale()

    def tearDown(self):
        i18n.reload_catalogs()
        i18n._set_effective(self._old_locale)

    def test_source_catalog_status(self):
        status = i18n.catalog_status()
        self.assertTrue(status["ok"])
        self.assertGreater(status["counts"]["zh-CN"], 0)
        self.assertGreater(status["counts"]["en-US"], 0)
        self.assertEqual(status["errors"], [])
        self.assertTrue(status["dir"].endswith("src\\i18n\\locales") or status["dir"].endswith("src/i18n/locales"))

    def test_missing_and_empty_files_fall_back_to_builtin_catalogs(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(i18n, "locales_dir", return_value=Path(tmp)):
                with self.assertLogs("vobe.i18n", level="ERROR"):
                    i18n.reload_catalogs()
                status = i18n.catalog_status()
                self.assertFalse(status["ok"])
                self.assertGreater(status["counts"]["en-US"], 0)
                self.assertGreater(status["counts"]["zh-CN"], 0)
                self.assertTrue(status["errors"])
                i18n.set_locale("zh-CN")
                self.assertEqual(i18n.t("app.title"), "VOBE")
                self.assertEqual(i18n.t("top.status.waiting"), "等待手机接入")
                i18n.set_locale("en-US")
                self.assertEqual(i18n.t("top.status.waiting"), "Waiting for phone")
                self.assertEqual(i18n.t("msg.frames", count=2), "2 frames")

    def test_initialize_reports_errors_and_resolves_locale(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "zh-CN.json").write_text("[]", encoding="utf-8")
            (Path(tmp) / "en-US.json").write_text("", encoding="utf-8")
            with mock.patch.object(i18n, "locales_dir", return_value=Path(tmp)):
                with self.assertLogs("vobe.i18n", level="ERROR"):
                    i18n.reload_catalogs()
                status = i18n.catalog_status()
                self.assertFalse(status["ok"])

    def test_initialize_with_valid_and_invalid_setting(self):
        logger = logging.getLogger("vobe.i18n")
        self.assertEqual(i18n.initialize("en-US", logger, system_lang="zh-CN"), "en-US")
        self.assertEqual(i18n.get_locale(), "en-US")
        self.assertEqual(i18n.initialize("zh-CN", logger, system_lang="en-US"), "zh-CN")
        with self.assertLogs("vobe.i18n", level="WARNING"):
            resolved = i18n.initialize("fr-FR", logger, system_lang="en-US")
        self.assertEqual(resolved, "en-US")
        self.assertEqual(i18n.get_locale(), "en-US")
        self.assertEqual(i18n.initialize(None, logger, system_lang="zh-CN"), "zh-CN")
        self.assertEqual(i18n.initialize("auto", logger, system_lang="zh-TW"), "zh-CN")
        self.assertEqual(i18n.initialize("auto", logger, system_lang="fr-FR"), "en-US")
        self.assertEqual(i18n.initialize("auto", logger, system_lang="ja-JP"), "en-US")
        # 非法配置归一化为 auto：系统中文仍优先中文，非中文系统回退英文。
        with self.assertLogs("vobe.i18n", level="WARNING"):
            resolved = i18n.initialize("fr-FR", logger, system_lang="zh-CN")
        self.assertEqual(resolved, "zh-CN")
        with self.assertLogs("vobe.i18n", level="WARNING"):
            resolved = i18n.initialize("de-DE", logger, system_lang="de-DE")
        self.assertEqual(resolved, "en-US")

    def test_frozen_locales_dir_and_loading(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "i18n" / "locales"
            dest.mkdir(parents=True)
            for name in ("zh-CN.json", "en-US.json"):
                shutil.copy2(ROOT / "src" / "i18n" / "locales" / name, dest / name)
            old_locale = i18n.get_locale()
            try:
                with mock.patch.object(sys, "frozen", True, create=True), \
                     mock.patch.object(sys, "_MEIPASS", tmp, create=True):
                    self.assertEqual(i18n.locales_dir(), dest)
                    i18n.reload_catalogs()
                    i18n.set_locale("en-US")
                    self.assertEqual(i18n.t("top.status.waiting"), "Waiting for phone")
                    expected_count = len(json.loads(
                        (ROOT / "src/i18n/locales/en-US.json").read_text(encoding="utf-8")
                    ))
                    self.assertEqual(i18n.catalog_status()["counts"]["en-US"], expected_count)
            finally:
                i18n.reload_catalogs()
                i18n._set_effective(old_locale)


class ConfigLocaleTests(unittest.TestCase):
    def test_default_config_has_locale_and_example(self):
        self.assertEqual(config.DEFAULT_CONFIG["locale"], "auto")
        example = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8"))
        self.assertEqual(example["locale"], "auto")

    def test_invalid_locale_is_corrected_to_auto_and_removed_from_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"pair_code": "482913", "locale": "fr-FR"}), encoding="utf-8")
            with mock.patch.object(config, "CONFIG_PATH", path):
                with self.assertLogs("vobe", level="WARNING") as cm:
                    cfg = config.load_config()
                raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(cfg["locale"], "auto")
            self.assertNotIn("locale", raw)
            self.assertTrue(any("locale" in line for line in cm.output))

    def test_missing_locale_uses_default_auto_without_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"pair_code": "482913"}), encoding="utf-8")
            with mock.patch.object(config, "CONFIG_PATH", path):
                cfg = config.load_config()
                raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(cfg["locale"], "auto")
            self.assertEqual(raw, {"pair_code": "482913"})

    def test_valid_locale_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"pair_code": "482913", "locale": "en-US"}), encoding="utf-8")
            with mock.patch.object(config, "CONFIG_PATH", path):
                cfg = config.load_config()
                config.save_config(cfg)
                raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(cfg["locale"], "en-US")
            self.assertEqual(raw["locale"], "en-US")


class ServerI18nTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._old_locale = i18n.get_locale()
        i18n.reload_catalogs()
        i18n.set_locale("zh-CN")

    def tearDown(self):
        i18n.reload_catalogs()
        i18n._set_effective(self._old_locale)

    def _server(self):
        try:
            from tests.test_status_split import make_status_server
        except ImportError:
            from test_status_split import make_status_server

        s, _ = make_status_server()
        s.cfg.setdefault("locale", "zh-CN")
        s.logger = logging.getLogger("test-i18n-server")
        return s

    async def test_i18n_endpoint_returns_catalog_and_404_for_unknown(self):
        s = self._server()
        for locale in ("zh-CN", "en-US"):
            resp = await s.i18n_handler(SimpleNamespace(match_info={"locale": locale}))
            self.assertEqual(resp.status, 200)
            self.assertIn("application/json", resp.content_type)
            self.assertEqual(resp.headers.get("Cache-Control"), "no-cache")
            data = json.loads(resp.body.decode("utf-8"))
            self.assertEqual(data["locale"], locale)
            self.assertTrue(data["messages"])
            self.assertEqual(data["messages"]["app.title"], "VOBE")
        resp = await s.i18n_handler(SimpleNamespace(match_info={"locale": "fr-FR"}))
        self.assertEqual(resp.status, 404)
        data = json.loads(resp.body.decode("utf-8"))
        self.assertEqual(data["error"], "unsupported_locale")
        self.assertEqual(data["available_locales"], ["zh-CN", "en-US"])

    async def test_status_and_local_status_expose_locale(self):
        s = self._server()
        s.cfg["locale"] = "en-US"
        public_resp = await s.status_handler(SimpleNamespace(remote="192.168.1.50"))
        public = json.loads(public_resp.body.decode("utf-8"))
        self.assertEqual(public["locale"], "en-US")
        self.assertEqual(public["available_locales"], ["zh-CN", "en-US"])
        local_resp = await s.local_status_handler(SimpleNamespace(remote="127.0.0.1"))
        local = json.loads(local_resp.body.decode("utf-8"))
        self.assertEqual(local["locale"], "en-US")
        self.assertEqual(local["available_locales"], ["zh-CN", "en-US"])

    async def test_status_auto_locale_follows_system(self):
        s = self._server()
        s.cfg["locale"] = "auto"
        cases = [
            ("en-GB", "en-US"),
            ("fr-FR", "en-US"),
            ("ja-JP", "en-US"),
            ("zh-CN", "zh-CN"),
            ("zh-TW", "zh-CN"),
        ]
        for system_lang, expected in cases:
            with mock.patch.object(i18n, "system_ui_language", return_value=system_lang):
                resp = await s.status_handler(SimpleNamespace(remote="192.168.1.50"))
                data = json.loads(resp.body.decode("utf-8"))
            self.assertEqual(data["locale"], expected, system_lang)
        with mock.patch.object(i18n, "system_ui_language", return_value="fr-FR"):
            payload = s._config_payload()
        self.assertEqual(payload["locale"], "en-US")
        self.assertEqual(payload["locale_setting"], "auto")

    async def test_config_payload_and_config_set_locale(self):
        s = self._server()
        s.cfg["locale"] = "zh-CN"
        payload = s._config_payload()
        self.assertEqual(payload["locale"], "zh-CN")
        self.assertEqual(payload["locale_setting"], "zh-CN")

        class FakeWS:
            def __init__(self):
                self.sent = []

            async def send_str(self, text):
                self.sent.append(json.loads(text))

        ws = FakeWS()
        with mock.patch.object(config, "save_config") as save:
            await s._handle_config_set(ws, {"locale": "en-US"})
        self.assertTrue(save.called)
        self.assertEqual(s.cfg["locale"], "en-US")
        reply = ws.sent[-1]
        self.assertEqual(reply["locale"], "en-US")
        self.assertEqual(reply["locale_setting"], "en-US")
        self.assertTrue(reply["saved"])
        self.assertEqual(i18n.get_locale(), "en-US")

        # 非法值被忽略，不写配置、不崩
        with mock.patch.object(config, "save_config") as save:
            await s._handle_config_set(ws, {"locale": "fr-FR"})
        self.assertFalse(save.called)
        self.assertEqual(s.cfg["locale"], "en-US")
        self.assertFalse(ws.sent[-1]["saved"])

    async def test_i18n_route_registered(self):
        s = self._server()
        app = s.build_app()
        paths = {route.resource.canonical for route in app.router.routes()}
        self.assertIn("/api/i18n/{locale}", paths)


if __name__ == "__main__":
    unittest.main()

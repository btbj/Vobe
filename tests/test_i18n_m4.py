# -*- coding: utf-8 -*-
"""M4 多语言终验：英文审校、门禁脚本与文档/原型回写。"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCALES = ROOT / "src" / "i18n" / "locales"
TOOL = ROOT / "tools" / "check_i18n.py"
DESIGN = ROOT.parent / "design"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import check_i18n


class TestM4CatalogReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.zh = json.loads((LOCALES / "zh-CN.json").read_text(encoding="utf-8"))
        cls.en = json.loads((LOCALES / "en-US.json").read_text(encoding="utf-8"))
        cls.app = (ROOT / "static" / "app.js").read_text(encoding="utf-8")

    def test_reviewed_terminology_and_tone_applied(self):
        self.assertEqual(self.en["top.status.driver_missing"], "No driver · Input OK")
        self.assertEqual(self.en["h5.settings.mic.title"], "Default mic switch")
        self.assertEqual(self.en["route.in.sub.normal"], "IME mic · Input end")
        self.assertEqual(self.en["h5.voice.busy_other_device"], "Voice busy elsewhere")
        self.assertEqual(self.en["h5.banner.auth.title"], "Pairing expired. Rescan the QR code on the PC")
        self.assertEqual(self.en["h5.audio.ready_hold"], "Microphone ready. Hold to talk")
        self.assertEqual(self.en["h5.audio.ready_toggle"], "Microphone ready. Tap to talk")
        self.assertNotIn("file(s)", json.dumps(self.en, ensure_ascii=False))
        self.assertEqual(
            set(check_i18n.PLACEHOLDER_RE.findall(self.zh["modal.clear.body"])),
            set(check_i18n.PLACEHOLDER_RE.findall(self.en["modal.clear.body"])),
        )
        self.assertIn("consecutive_failures={failures}", self.en["log.auth.failed"])
        self.assertIn("retry in {seconds}s", self.en["log.ws.rate_limited"])

    def test_shortcut_clicks_send_localized_label_to_desktop(self):
        self.assertIn("send({ type: 'key', code: item.code, label: labelText });", self.app)
        self.assertNotIn("send({ type: 'key', code: item.code, label: item.label })", self.app)


class TestM4GateScript(unittest.TestCase):
    def test_gate_passes_on_repository(self):
        proc = subprocess.run(
            [sys.executable, str(TOOL), "--json"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["errors"], [])
        self.assertEqual(data["stats"]["zh_keys"], 556)
        self.assertEqual(data["stats"]["en_keys"], 562)
        self.assertEqual(data["stats"]["app_fallback_keys"], 127)
        self.assertGreaterEqual(data["stats"]["python_allowlisted"], 11)

    def test_gate_detects_residual_and_logic_coupled_chinese(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src" / "i18n" / "locales").mkdir(parents=True)
            (root / "static").mkdir()
            (root / "src" / "i18n" / "locales" / "zh-CN.json").write_text(
                json.dumps({"a.b": "中文"}, ensure_ascii=False), encoding="utf-8"
            )
            (root / "src" / "i18n" / "locales" / "en-US.json").write_text(
                json.dumps({"a.b": "English"}), encoding="utf-8"
            )
            (root / "src" / "sample.py").write_text(
                'x = "残留中文"\n'
                'y = "比较中文"  # i18n-allow: test\n'
                'if x == "比较中文":\n'
                '    pass\n',
                encoding="utf-8",
            )
            (root / "static" / "index.html").write_text(
                "<!-- I18N-FALLBACK:START -->\n<p data-i18n=\"a.b\">中文</p>\n"
                "<!-- I18N-FALLBACK:END -->\n<p>外面中文</p>\n",
                encoding="utf-8",
            )
            (root / "static" / "app.js").write_text(
                "/* I18N-FALLBACK:START */ {} /* I18N-FALLBACK:END */\n"
                "const x = 'ok'; // 中文注释允许\n",
                encoding="utf-8",
            )
            (root / "static" / "style.css").write_text("/* 中文注释允许 */\nbody{}\n", encoding="utf-8")
            report = check_i18n.run_checks(root)
            text = "\n".join(report.errors)
            self.assertFalse(report.ok())
            self.assertIn("Chinese literal outside catalog/allowlist: src/sample.py:1", text)
            self.assertIn("logic-coupled Chinese literal: src/sample.py:3", text)
            self.assertIn("index.html Chinese outside fallback block", text)

    def test_gate_detects_catalog_drift_and_english_chinese(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src" / "i18n" / "locales").mkdir(parents=True)
            (root / "static").mkdir()
            (root / "src" / "i18n" / "locales" / "zh-CN.json").write_text(
                json.dumps({"k.one": "值 {n}", "k.extra": "多"}, ensure_ascii=False), encoding="utf-8"
            )
            (root / "src" / "i18n" / "locales" / "en-US.json").write_text(
                json.dumps({"k.one": "Value {m} 中文", "k.en_only": "x"}), encoding="utf-8"
            )
            for name, content in (
                ("index.html", "<!-- I18N-FALLBACK:START --><!-- I18N-FALLBACK:END -->"),
                ("app.js", "/* I18N-FALLBACK:START */ {} /* I18N-FALLBACK:END */"),
                ("style.css", ""),
            ):
                (root / "static" / name).write_text(content, encoding="utf-8")
            report = check_i18n.run_checks(root)
            text = "\n".join(report.errors)
            self.assertIn("catalog key sets differ", text)
            self.assertIn("placeholder mismatch: k.one", text)
            self.assertIn("en-US contains Chinese outside allowlist: k.one", text)

    def test_ci_workflows_invoke_gate(self):
        for rel in (".github/workflows/build.yml", ".github/workflows/release.yml"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("tools/check_i18n.py", text, rel)


class TestM4DocsAndPrototypes(unittest.TestCase):
    def test_design_system_has_multilingual_section(self):
        path = DESIGN / "system" / "VOBE-设计系统.md"
        text = path.read_text(encoding="utf-8")
        self.assertIn("## 10. 多语言与文案规范", text)
        for term in ("默认麦克风切换", "Default mic switch", "实时输出", "Realtime output", "语音输入热键", "Voice input hotkey"):
            self.assertIn(term, text)
        self.assertIn("语音输入热键", text)
        self.assertIn("语言按钮", text)
        self.assertNotIn("热键弹窗：触发类型下拉", text)
        self.assertNotIn("ttk.Combobox；按住/单击", text)

    def test_acceptance_checklist_has_multilingual_section(self):
        path = DESIGN / "system" / "VOBE-组件规范与验收清单.md"
        text = path.read_text(encoding="utf-8")
        self.assertIn("多语言验收清单", text)
        for item in ("中/英切换", "录音中切语言", "字典失败回退", "英文长度预算", "36 张截图矩阵", "28 张截图矩阵"):
            self.assertIn(item, text)
        self.assertIn("9 个设置行", text)
        self.assertNotIn("触发类型", text)

    def test_prototypes_match_current_controls(self):
        desktop = (DESIGN / "prototype" / "desktop.html").read_text(encoding="utf-8")
        mobile = (DESIGN / "prototype" / "mobile.html").read_text(encoding="utf-8")
        self.assertIn('id="langBtn"', desktop)
        self.assertIn('id="lang-btn"', mobile)
        self.assertIn("语音输入热键", desktop)
        self.assertNotIn("触发类型", desktop)
        self.assertNotIn("平台能力边界", desktop)
        self.assertIn('id="language-row"', mobile)
        self.assertEqual(mobile.count('class="set-row'), 9)
        self.assertIn("滚轮灵敏度", mobile)
        self.assertIn("平台", mobile)


if __name__ == "__main__":
    unittest.main()

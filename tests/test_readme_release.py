# -*- coding: utf-8 -*-
"""多语言 README 发版信息块与同步约束测试。"""
from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from src.version import APP_VERSION
from tools.update_readme_release import (
    END,
    LABELS,
    ROOT,
    START,
    TARGETS,
    update_all,
    update_content,
    update_readme,
)

RELEASE_BLOCK_RE = re.compile(re.escape(START) + r"\n.*?\n" + re.escape(END), re.S)
RELEASE_LINE_RE = re.compile(
    r"\[v(\d+\.\d+\.\d+)\]\(https://github\.com/btbj/Vobe/releases/tag/v(\d+\.\d+\.\d+)\) · (\d{4}-\d{2}-\d{2})"
)


class ReadmeReleaseTest(unittest.TestCase):
    @staticmethod
    def _relative_paths(text: str) -> list[str]:
        targets = re.findall(r"\]\(([^)\s]+)\)", text)
        targets += re.findall(r'src="([^"]+)"', text)
        result: list[str] = []
        for target in targets:
            if target.startswith(("http://", "https://", "#", "mailto:", "data:")):
                continue
            path = target.split("#", 1)[0]
            if path:
                result.append(path)
        return result

    def test_updates_release_block(self):
        text = f"# VOBE\n\n{START}\nold\n{END}\n\ntail\n"
        out = update_content(text, "1.5.0", "2027-02-03")
        self.assertIn("**当前版本：** [v1.5.0](https://github.com/btbj/Vobe/releases/tag/v1.5.0) · 2027-02-03", out)
        self.assertNotIn("old", out)
        self.assertTrue(out.endswith("\n\ntail\n"))

    def test_updates_english_release_block(self):
        text = f"# VOBE\n\n{START}\nold\n{END}\n"
        out = update_content(text, "1.5.0", "2027-02-03", "en-US")
        self.assertIn("**Current version:** [v1.5.0](https://github.com/btbj/Vobe/releases/tag/v1.5.0) · 2027-02-03", out)
        self.assertNotIn("当前版本", out)

    def test_update_is_idempotent(self):
        text = f"# VOBE\n{START}\n{END}\n"
        once = update_content(text, "1.5.0", "2027-02-03")
        twice = update_content(once, "1.5.0", "2027-02-03")
        self.assertEqual(once, twice)

    def test_missing_markers_rejected(self):
        with self.assertRaises(ValueError):
            update_content("# VOBE\n", "1.5.0", "2027-02-03")

    def test_invalid_input_rejected(self):
        text = f"# VOBE\n{START}\n{END}\n"
        with self.assertRaises(ValueError):
            update_content(text, "v1.5", "2027-02-03")
        with self.assertRaises(ValueError):
            update_content(text, "1.5.0", "20270203")
        with self.assertRaises(ValueError):
            update_content(text, "1.5.0", "2027-02-03", "fr-FR")

    def test_update_readme_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "README.md"
            path.write_text(f"# VOBE\n{START}\n{END}\n", encoding="utf-8")
            self.assertTrue(update_readme(path, "1.5.0", "2027-02-03"))
            self.assertFalse(update_readme(path, "1.5.0", "2027-02-03"))
            self.assertIn("v1.5.0", path.read_text(encoding="utf-8"))

    def test_update_all_targets_localized(self):
        with tempfile.TemporaryDirectory() as tmp:
            en = Path(tmp) / "README.md"
            zh = Path(tmp) / "README.zh-CN.md"
            for path in (en, zh):
                path.write_text(f"# VOBE\n{START}\n{END}\n", encoding="utf-8")
            targets = ((en, "en-US"), (zh, "zh-CN"))
            results = update_all("1.5.0", "2027-02-03", targets)
            self.assertEqual([changed for _, changed in results], [True, True])
            self.assertIn("**Current version:** [v1.5.0]", en.read_text(encoding="utf-8"))
            self.assertIn("**当前版本：** [v1.5.0]", zh.read_text(encoding="utf-8"))
            again = update_all("1.5.0", "2027-02-03", targets)
            self.assertEqual([changed for _, changed in again], [False, False])

    def test_repo_readmes_are_synchronized(self):
        en = (ROOT / "README.md").read_text(encoding="utf-8")
        zh = (ROOT / "README.zh-CN.md").read_text(encoding="utf-8")
        self.assertTrue(en.startswith("# VOBE\n\n**English** | [简体中文](README.zh-CN.md)"))
        self.assertTrue(zh.startswith("# VOBE\n\n[English](README.md) | **简体中文**"))
        self.assertEqual(en.count("```"), zh.count("```"))

        versions: list[tuple[str, str]] = []
        for path, locale in TARGETS:
            text = path.read_text(encoding="utf-8")
            blocks = RELEASE_BLOCK_RE.findall(text)
            self.assertEqual(len(blocks), 1, path.name)
            self.assertIn(LABELS[locale], blocks[0], path.name)
            match = RELEASE_LINE_RE.search(blocks[0])
            self.assertIsNotNone(match, path.name)
            assert match is not None
            version, link_version, date = match.groups()
            self.assertEqual(version, link_version)
            self.assertEqual(version, APP_VERSION)
            versions.append((version, date))
            for rel in self._relative_paths(text):
                self.assertTrue((ROOT / rel).exists(), f"{path.name}: missing relative target {rel}")
        self.assertEqual(versions[0], versions[1])

    def test_release_scripts_sync_both_readmes(self):
        release = (ROOT / "release.ps1").read_text(encoding="utf-8")
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn("README.zh-CN.md", release)
        self.assertIn("README.zh-CN.md", workflow)
        add_cmd = "git add src/version.py README.md README.zh-CN.md"
        self.assertIn(add_cmd, release)
        self.assertIn(add_cmd, workflow)


if __name__ == "__main__":
    unittest.main()

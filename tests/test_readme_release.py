# -*- coding: utf-8 -*-
"""README 发版信息块更新脚本测试。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.update_readme_release import END, START, update_content, update_readme


class ReadmeReleaseTest(unittest.TestCase):
    def test_updates_release_block(self):
        text = f"# VOBE\n\n{START}\nold\n{END}\n\ntail\n"
        out = update_content(text, "1.5.0", "2027-02-03")
        self.assertIn("**当前版本：** [v1.5.0](https://github.com/btbj/Vobe/releases/tag/v1.5.0) · 2027-02-03", out)
        self.assertNotIn("old", out)
        self.assertTrue(out.endswith("\n\ntail\n"))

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

    def test_update_readme_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "README.md"
            path.write_text(f"# VOBE\n{START}\n{END}\n", encoding="utf-8")
            self.assertTrue(update_readme(path, "1.5.0", "2027-02-03"))
            self.assertFalse(update_readme(path, "1.5.0", "2027-02-03"))
            self.assertIn("v1.5.0", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

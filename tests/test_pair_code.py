# -*- coding: utf-8 -*-
"""配对码生成、持久化、热更新与鉴权单元测试。"""
from __future__ import annotations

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

from src import auth, config, server  # noqa: E402


class PairCodeConfigTests(unittest.TestCase):
    def test_generate_pair_code_format_and_exclude(self):
        code = config.generate_pair_code()
        self.assertEqual(len(code), 6)
        self.assertTrue(code.isdigit())
        self.assertNotEqual(code, "000000")
        with mock.patch.object(config.secrets, "randbelow", side_effect=[0, 1]):
            self.assertEqual(config.generate_pair_code(exclude="100000"), "100001")

    def test_first_launch_generates_and_persists(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            with mock.patch.object(config, "CONFIG_PATH", path):
                cfg = config.load_config()
                self.assertTrue(path.exists())
                code = cfg["pair_code"]
                self.assertEqual(len(code), 6)
                self.assertTrue(code.isdigit())
                self.assertNotEqual(code, "000000")
                reloaded = config.load_config()
                self.assertEqual(reloaded["pair_code"], code)

    def test_legacy_zero_migrates_and_persists(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"pair_code": "000000", "audio": {"save_enabled": False}}),
                            encoding="utf-8")
            with mock.patch.object(config, "CONFIG_PATH", path):
                cfg = config.load_config()
                self.assertNotEqual(cfg["pair_code"], "000000")
                self.assertEqual(len(cfg["pair_code"]), 6)
                self.assertFalse(cfg["audio"]["save_enabled"])
                saved = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(saved["pair_code"], cfg["pair_code"])

    def test_custom_code_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"pair_code": "482913"}), encoding="utf-8")
            with mock.patch.object(config, "CONFIG_PATH", path):
                cfg = config.load_config()
                self.assertEqual(cfg["pair_code"], "482913")


class PairCodeRuntimeTests(unittest.TestCase):
    def test_auth_session_uses_current_expected_code(self):
        session = auth.AuthSession("111111")
        self.assertFalse(session.authenticate("111111", "222222"))
        self.assertFalse(session.authenticated)
        self.assertTrue(session.authenticate("222222", "222222"))
        self.assertTrue(session.authenticated)

    def test_rotate_pair_code_updates_runtime_and_persists(self):
        srv = object.__new__(server.VobeServer)
        srv.cfg = {"pair_code": "482913"}
        srv.logger = logging.getLogger("pair-test")
        with mock.patch.object(config, "save_config") as save:
            new_code = srv.rotate_pair_code()
        self.assertEqual(len(new_code), 6)
        self.assertTrue(new_code.isdigit())
        self.assertNotEqual(new_code, "482913")
        self.assertEqual(srv.cfg["pair_code"], new_code)
        save.assert_called_once_with(srv.cfg)

    def test_rotate_pair_code_reverts_when_save_fails(self):
        srv = object.__new__(server.VobeServer)
        srv.cfg = {"pair_code": "482913"}
        srv.logger = logging.getLogger("pair-test")
        with mock.patch.object(config, "save_config", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                srv.rotate_pair_code()
        self.assertEqual(srv.cfg["pair_code"], "482913")


if __name__ == "__main__":
    unittest.main()

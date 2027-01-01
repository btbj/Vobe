# -*- coding: utf-8 -*-
"""音频调试落盘默认关闭、热切换与统计单元测试。"""
from __future__ import annotations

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
from src.core.audio_bridge import AudioRecorder  # noqa: E402


class AudioSaveConfigTests(unittest.TestCase):
    def test_default_save_disabled(self):
        self.assertFalse(config.DEFAULT_CONFIG["audio"]["save_enabled"])
        self.assertEqual(config.DEFAULT_CONFIG["audio"]["save_path"], "recordings")


class AudioRecorderTests(unittest.TestCase):
    def test_disabled_keeps_stats_without_writing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            save_dir = Path(tmp) / "recordings"
            rec = AudioRecorder(False, save_dir, logging.getLogger("audio-test"))
            rec.start()
            rec.feed(b"abc")
            rec.feed(b"de")
            stats = rec.stats()
            self.assertTrue(stats["active"])
            self.assertEqual(stats["frames"], 2)
            self.assertEqual(stats["bytes"], 5)
            self.assertEqual(stats["file"], "")
            rec.stop()
            self.assertFalse(save_dir.exists() and any(save_dir.iterdir()))

    def test_enable_takes_effect_next_session_and_disable_closes_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            save_dir = Path(tmp) / "recordings"
            rec = AudioRecorder(False, save_dir, logging.getLogger("audio-test"))
            rec.start()
            rec.feed(b"ignored")
            rec.set_save_enabled(True)
            rec.feed(b"still-not-written")
            rec.stop()
            self.assertFalse(save_dir.exists())

            rec.start()
            self.assertTrue(rec.current_file.endswith(".webm"))
            rec.feed(b"hello")
            rec.set_save_enabled(False)
            rec.feed(b"after-off")
            rec.stop()
            files = list(save_dir.glob("*.webm"))
            self.assertEqual(len(files), 1)
            self.assertEqual(files[0].read_bytes(), b"hello")


class ServerSaveToggleTests(unittest.TestCase):
    def test_set_save_enabled_updates_runtime_and_persists(self):
        srv = object.__new__(server.VobeServer)
        srv.cfg = {"audio": {"save_enabled": False, "save_path": "recordings"}}
        srv.logger = logging.getLogger("audio-test")
        srv.audio = mock.Mock()
        with mock.patch.object(config, "save_config") as save:
            enabled = srv.set_save_enabled(True)
        self.assertTrue(enabled)
        self.assertTrue(srv.cfg["audio"]["save_enabled"])
        srv.audio.set_save_enabled.assert_called_once_with(True)
        save.assert_called_once_with(srv.cfg)

    def test_set_save_enabled_reverts_on_save_failure(self):
        srv = object.__new__(server.VobeServer)
        srv.cfg = {"audio": {"save_enabled": False, "save_path": "recordings"}}
        srv.logger = logging.getLogger("audio-test")
        srv.audio = mock.Mock()
        with mock.patch.object(config, "save_config", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                srv.set_save_enabled(True)
        self.assertFalse(srv.cfg["audio"]["save_enabled"])
        self.assertEqual(srv.audio.set_save_enabled.call_args_list[-1], mock.call(False))


if __name__ == "__main__":
    unittest.main()

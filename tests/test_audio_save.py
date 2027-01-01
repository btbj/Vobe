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
from src.core.audio_bridge import (  # noqa: E402
    AudioRecorder,
    clear_recordings,
    list_recording_files,
)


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


class ClearRecordingsTests(unittest.TestCase):
    def test_clears_audio_files_keeps_other_files_dirs_and_active(self):
        with tempfile.TemporaryDirectory() as tmp:
            save_dir = Path(tmp) / "recordings"
            save_dir.mkdir()
            (save_dir / "vobe-1.webm").write_bytes(b"1234")
            (save_dir / "vobe-2.opus").write_bytes(b"12")
            (save_dir / "live.webm").write_bytes(b"active")
            (save_dir / "note.txt").write_text("keep", encoding="utf-8")
            (save_dir / "nested.webm").mkdir()
            result = clear_recordings(save_dir, keep={"live.webm"})
            self.assertEqual(result["deleted"], 2)
            self.assertEqual(result["freed"], 6)
            self.assertEqual(result["failed"], [])
            self.assertEqual(result["kept"], ["live.webm"])
            self.assertFalse((save_dir / "vobe-1.webm").exists())
            self.assertFalse((save_dir / "vobe-2.opus").exists())
            self.assertTrue((save_dir / "live.webm").exists())
            self.assertTrue((save_dir / "note.txt").exists())
            self.assertTrue((save_dir / "nested.webm").is_dir())

    def test_list_and_clear_missing_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "not-created"
            self.assertEqual(list_recording_files(missing), [])
            result = clear_recordings(missing)
            self.assertEqual(result, {"deleted": 0, "freed": 0, "failed": [], "kept": []})

    def test_failed_unlink_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            save_dir = Path(tmp) / "recordings"
            save_dir.mkdir()
            (save_dir / "vobe-locked.webm").write_bytes(b"123")
            with mock.patch.object(Path, "unlink", side_effect=OSError("locked")):
                result = clear_recordings(save_dir)
            self.assertEqual(result["deleted"], 0)
            self.assertEqual(result["failed"], ["vobe-locked.webm"])
            self.assertTrue((save_dir / "vobe-locked.webm").exists())


class ServerSaveToggleTests(unittest.TestCase):
    def test_server_clear_recordings_keeps_active_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            save_dir = Path(tmp) / "recordings"
            save_dir.mkdir()
            (save_dir / "old.webm").write_bytes(b"old-data")
            (save_dir / "live.webm").write_bytes(b"live")
            srv = object.__new__(server.VobeServer)
            srv.logger = logging.getLogger("audio-test")
            srv.audio = mock.Mock()
            srv.audio.save_dir = save_dir
            srv.audio.current_file = "live.webm"
            result = srv.clear_recordings()
            self.assertEqual(result["deleted"], 1)
            self.assertEqual(result["kept"], ["live.webm"])
            self.assertTrue((save_dir / "live.webm").exists())
            self.assertFalse((save_dir / "old.webm").exists())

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

# -*- coding: utf-8 -*-
"""实时输出缓冲可靠性测试：延迟/字节上限、错误态、动态收尾与写入失败。"""
from __future__ import annotations

import logging
import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import i18n  # noqa: E402
from src.core.rt_output import (  # noqa: E402
    RealtimeAudioOutput,
    _LiveAudioInput,
    _RtFatal,
)


class FakeStream:
    def __init__(self, fail_write: bool = False):
        self.data = bytearray()
        self.fail_write = fail_write
        self.stop_count = 0
        self.close_count = 0
        self.abort_count = 0

    def write(self, chunk: bytes):
        if self.fail_write:
            raise RuntimeError("device lost")
        self.data.extend(chunk)
        return len(chunk)

    def stop(self):
        self.stop_count += 1

    def close(self):
        self.close_count += 1

    def abort(self):
        self.abort_count += 1


class FakeFrame:
    def to_ndarray(self):
        return b"\x00\x00"


class FakeLive:
    def __init__(self, age: float = 0.0):
        self.age = age
        self.closed = False
        self.abort_reason = ""
        self.chunks = [True]

    def feed(self, data: bytes) -> bool:
        self.chunks.append(data)
        return True

    def close_input(self):
        self.closed = True

    def abort(self, reason: str = "stopped"):
        self.abort_reason = reason

    def oldest_age(self) -> float:
        return self.age


class FakeThread:
    def __init__(self, alive: bool = True):
        self.alive = alive
        self.join_timeouts: list[float | None] = []

    def is_alive(self):
        return self.alive

    def join(self, timeout=None):
        self.join_timeouts.append(timeout)
        # 模拟线程始终不退出，用于触发收尾超时分支


class LiveBufferReliabilityTests(unittest.TestCase):
    def test_latency_overflow_aborts_without_truncating_stream(self):
        live = _LiveAudioInput(max_buffer_seconds=2.0, max_buffer_bytes=1024 * 1024)
        self.assertTrue(live.feed(b"a" * 16))
        # 模拟最旧分片已在缓冲中停留超过 2 秒
        live._chunks[0][1] = time.monotonic() - 3.0
        self.assertFalse(live.feed(b"b" * 16))
        self.assertTrue(live.overflowed)
        self.assertEqual(live.abort_reason, "seconds")
        self.assertEqual(live.queued_bytes(), 0)
        self.assertEqual(live.read(16), b"")
        # 已经中止后不再接受任何数据
        self.assertFalse(live.feed(b"c" * 16))

    def test_byte_cap_aborts_instead_of_dropping_oldest(self):
        live = _LiveAudioInput(max_buffer_seconds=10.0, max_buffer_bytes=64 * 1024)
        self.assertTrue(live.feed(b"a" * (40 * 1024)))
        self.assertFalse(live.feed(b"b" * (30 * 1024)))
        self.assertTrue(live.overflowed)
        self.assertEqual(live.abort_reason, "bytes")
        self.assertEqual(live.queued_bytes(), 0)

    def test_graceful_close_drains_buffer_and_abort_is_immediate(self):
        live = _LiveAudioInput()
        live.feed(b"hello")
        live.close_input()
        self.assertEqual(live.read(-1), b"hello")
        self.assertEqual(live.read(-1), b"")

        live2 = _LiveAudioInput()
        live2.feed(b"hello")
        live2.abort("stopped")
        self.assertEqual(live2.read(-1), b"")
        self.assertFalse(live2.overflowed)


class RealtimeOutputReliabilityTests(unittest.TestCase):
    def _make_output(self, callback=None, drain_timeout: float = 5.0):
        return RealtimeAudioOutput(
            {
                "rt_output_enabled": True,
                "buffer_max_seconds": 0.5,
                "buffer_max_bytes": 65536,
                "rt_drain_timeout_seconds": drain_timeout,
            },
            logging.getLogger("rt-output-reliability"),
            on_fatal=callback,
        )

    def test_feed_overflow_marks_error_and_notifies_once(self):
        old_locale = i18n.get_locale()
        self.addCleanup(i18n.set_locale, old_locale)
        i18n.set_locale("zh-CN")
        calls = []
        out = self._make_output(lambda *args: calls.append(args))
        live = _LiveAudioInput(max_buffer_seconds=0.5, max_buffer_bytes=65536)
        out._state = "running"
        out._running = True
        out._session_id = 7
        out._live = live
        self.assertTrue(live.feed(b"x" * 32))
        live._chunks[0][1] = time.monotonic() - 1.5

        self.assertFalse(out.feed(b"y" * 32))
        status = out.status()
        self.assertEqual(status["state"], "error")
        self.assertEqual(status["error_code"], "rt_overflow")
        self.assertFalse(status["running"])
        self.assertEqual(status["message_code"], "rt.error.rt_overflow")
        self.assertIn("缓冲溢出", status["error"])
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], 7)
        self.assertEqual(calls[0][1], "rt_overflow")
        self.assertGreaterEqual(status["rejected_bytes"], 32)

        # 后续分片直接拒绝，且 fatal 回调只通知一次
        self.assertFalse(out.feed(b"z" * 32))
        self.assertEqual(len(calls), 1)
        self.assertEqual(out.status()["state"], "error")

    def test_write_failure_raises_rt_fatal(self):
        out = self._make_output()
        with self.assertRaises(_RtFatal) as ctx:
            out._write_frame(FakeStream(fail_write=True), FakeFrame())
        self.assertEqual(ctx.exception.code, "rt_write_error")

    def test_decode_write_failure_marks_error_and_finish_returns_error(self):
        import av
        import numpy as np

        from tests.test_rt_output import _make_webm

        webm = _make_webm(1)
        calls = []
        out = self._make_output(lambda *args: calls.append(args))
        live = _LiveAudioInput(max_buffer_seconds=10.0, max_buffer_bytes=4 * 1024 * 1024)
        stream = FakeStream(fail_write=True)
        out._state = "running"
        out._running = True
        out._session_id = 11
        out._live = live
        out._stream = stream
        live.feed(webm)
        th = threading.Thread(target=out._decode_loop, args=(stream, live, 11), daemon=True)
        out._thread = th
        th.start()
        th.join(timeout=3.0)
        self.assertFalse(th.is_alive())
        self.assertEqual(out.status()["state"], "error")
        self.assertEqual(out.status()["error_code"], "rt_write_error")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1], "rt_write_error")

        result = out.finish(timeout=2.0)
        self.assertEqual(result, "error", "写入失败后 finish 不应返回成功")
        self.assertEqual(stream.stop_count, 1)
        self.assertEqual(stream.close_count, 1)

    def test_finish_dynamic_timeout_uses_backlog_and_returns_timeout(self):
        out = self._make_output(drain_timeout=5.0)
        live = FakeLive(age=1.2)
        stream = FakeStream()
        thread = FakeThread(alive=True)
        out._state = "running"
        out._running = True
        out._session_id = 21
        out._live = live
        out._thread = thread
        out._stream = stream

        result = out.finish()
        self.assertEqual(result, "timeout")
        self.assertTrue(live.closed)
        self.assertEqual(live.abort_reason, "timeout")
        self.assertTrue(thread.join_timeouts)
        # 动态超时 = max(1.5, 积压 1.2 + 余量 1.0) = 2.2 秒
        self.assertAlmostEqual(thread.join_timeouts[0], 2.2, places=2)
        self.assertEqual(stream.abort_count, 1)
        self.assertEqual(stream.stop_count, 1)
        self.assertEqual(stream.close_count, 1)
        self.assertEqual(out.status()["state"], "stopped")
        self.assertEqual(out.status()["last_finish_result"], "timeout")

    def test_finish_caps_dynamic_timeout_by_config(self):
        out = self._make_output(drain_timeout=2.0)
        live = FakeLive(age=10.0)
        thread = FakeThread(alive=True)
        out._state = "running"
        out._running = True
        out._session_id = 22
        out._live = live
        out._thread = thread
        out._stream = FakeStream()
        self.assertEqual(out.finish(), "timeout")
        self.assertAlmostEqual(thread.join_timeouts[0], 2.0, places=2)

    def test_status_exposes_extended_diagnostics(self):
        out = self._make_output()
        status = out.status()
        for key in (
            "state", "error_code", "queued_ms", "rejected_bytes",
            "last_finish_result", "session_id", "buffer_max_seconds", "buffer_max_bytes",
        ):
            self.assertIn(key, status)

    def test_start_failure_enters_error_state_and_stop_preserves_error(self):
        out = RealtimeAudioOutput(
            {"rt_output_enabled": True, "output_device_keyword": "__vobe_no_such_device__"},
            logging.getLogger("rt-output-reliability"),
        )
        out.start()
        status = out.status()
        self.assertEqual(status["state"], "error")
        self.assertIn(status["error_code"], ("rt_device_missing", "rt_missing_dependency"))
        self.assertFalse(status["running"])
        self.assertEqual(out.finish(), "error")
        out.stop()
        self.assertEqual(out.status()["error_code"], status["error_code"])
        self.assertEqual(out.status()["state"], "error")

    def test_disabled_output_finish_returns_idle(self):
        out = RealtimeAudioOutput(
            {"rt_output_enabled": False}, logging.getLogger("rt-output-reliability")
        )
        out.start()
        self.assertEqual(out.status()["state"], "idle")
        self.assertEqual(out.finish(), "idle")


if __name__ == "__main__":
    unittest.main()

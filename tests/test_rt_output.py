# -*- coding: utf-8 -*-
"""实时输出流式解码回归测试：避免播放过的音频被反复重解码。"""
from __future__ import annotations

import logging
import sys
import threading
import time
import unittest
from pathlib import Path

import av
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.core.rt_output import RealtimeAudioOutput, _LiveAudioInput  # noqa: E402


def _make_webm(seconds: int = 8) -> bytes:
    import io

    buf = io.BytesIO()
    with av.open(buf, "w", format="webm") as out:
        st = out.add_stream("libopus", rate=48000, layout="mono")
        st.cctx.bit_rate = 24000
        for i in range(0, 48000 * seconds, 960):
            frame = av.AudioFrame.from_ndarray(
                np.zeros((1, 960), dtype=np.int16), format="s16", layout="mono"
            )
            frame.sample_rate = 48000
            frame.pts = i
            for packet in st.encode(frame):
                out.mux(packet)
        for packet in st.encode(None):
            out.mux(packet)
    return buf.getvalue()


class _FakeStream:
    def __init__(self):
        self.data = bytearray()
        self._lock = threading.Lock()

    def write(self, chunk: bytes):
        with self._lock:
            self.data.extend(chunk)
        return len(chunk)


class RealtimeOutputIncrementalTests(unittest.TestCase):
    def test_streaming_decode_outputs_once_and_never_blocks_stop(self):
        seconds = 8
        webm = _make_webm(seconds)
        out = RealtimeAudioOutput(
            {"rt_output_enabled": True, "output_device_keyword": "none"},
            logging.getLogger("rt-output-test"),
        )
        live = _LiveAudioInput()
        stream = _FakeStream()
        out._running = True
        out._live = live
        th = threading.Thread(target=out._decode_loop, args=(stream, live), daemon=True)
        th.start()
        try:
            # 模拟实时分片到达（约 0.8 秒喂完 8 秒音频）
            chunk = max(64, len(webm) // 40)
            for i in range(0, len(webm), chunk):
                live.feed(webm[i:i + chunk])
                time.sleep(0.02)
            # 首帧必须在 EOF 前产出，避免 libavformat 探测缓冲导致数秒延迟
            deadline = time.time() + 1.0
            while out._frames == 0 and time.time() < deadline:
                time.sleep(0.02)
            self.assertGreater(out._frames, 0, "首帧应在输入流关闭前产出")
            self.assertTrue(th.is_alive(), "输入流未关闭前解码线程应继续等待新分片")
            live.close_input()
            th.join(timeout=3)
            self.assertFalse(th.is_alive(), "关闭输入流后解码线程应快速退出")
        finally:
            out._running = False
            live.close_input()
            th.join(timeout=1)

        expected = seconds * 48000 * 2  # s16 mono
        produced = len(stream.data)
        self.assertGreater(produced, expected * 0.9)
        self.assertLess(produced, expected * 1.1)
        self.assertGreater(out._frames, 0)
        self.assertEqual(out._bytes, produced)
        self.assertEqual(out._error, "")

    def test_feed_after_stop_is_ignored(self):
        out = RealtimeAudioOutput(
            {"rt_output_enabled": True}, logging.getLogger("rt-output-test")
        )
        out.feed(b"abc")
        self.assertEqual(out.status()["queued_bytes"], 0)

    def test_live_input_read_returns_eof_after_close(self):
        live = _LiveAudioInput()
        live.feed(b"hello")
        self.assertEqual(live.read(2), b"he")
        self.assertEqual(live.read(-1), b"llo")
        # 缓冲为空后 read 阻塞，close_input 立即唤醒并返回 EOF
        result = {}

        def reader():
            result["data"] = live.read(-1)

        th = threading.Thread(target=reader, daemon=True)
        th.start()
        time.sleep(0.1)
        self.assertTrue(th.is_alive())
        live.close_input()
        th.join(timeout=1)
        self.assertFalse(th.is_alive())
        self.assertEqual(result["data"], b"")


if __name__ == "__main__":
    unittest.main()

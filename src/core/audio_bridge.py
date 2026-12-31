# -*- coding: utf-8 -*-
"""音频分片接收与落盘。

一期优先保存浏览器 MediaRecorder 输出的 WebM/Opus 分片；
实时写入虚拟声卡的解码链路在二期接入。
"""
from __future__ import annotations

import time
from pathlib import Path


class AudioRecorder:
    def __init__(self, save_enabled: bool, save_dir: Path, logger):
        self.save_enabled = save_enabled
        self.save_dir = Path(save_dir)
        self.logger = logger
        self._file = None
        self._session_started = False
        self.bytes_received = 0
        self.frames_received = 0
        self.current_file = ""

    def stats(self) -> dict:
        return {
            "active": self._session_started,
            "bytes": self.bytes_received,
            "frames": self.frames_received,
            "file": self.current_file,
        }

    def start(self) -> None:
        self.stop()
        if not self.save_enabled:
            self.logger.info("音频落盘已关闭")
            return
        self.save_dir.mkdir(parents=True, exist_ok=True)
        filename = f"vobe-{time.strftime('%Y%m%d-%H%M%S')}.webm"
        self.current_file = filename
        self._file = (self.save_dir / filename).open("ab")
        self._session_started = True
        self.bytes_received = 0
        self.frames_received = 0
        self.logger.info("音频录制开始: %s", filename)

    def feed(self, data: bytes) -> None:
        if not self._session_started:
            return
        self.bytes_received += len(data)
        self.frames_received += 1
        if self._file is not None:
            self._file.write(data)
            self._file.flush()

    def stop(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None
        self._session_started = False
        self.logger.info("音频录制结束，帧=%s 字节=%s", self.frames_received, self.bytes_received)
        self.current_file = ""

    def close(self) -> None:
        self.stop()

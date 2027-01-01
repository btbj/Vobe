# -*- coding: utf-8 -*-
"""音频分片接收、统计与调试落盘。

默认不落盘，音频仍会累计分片/字节统计并交由实时输出链路；
仅在调试时通过看板开关手动开启，按会话写入 WebM/Opus 文件。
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
        self.bytes_received = 0
        self.frames_received = 0
        self.current_file = ""
        # 即使关闭落盘，也要进入会话态以持续统计上行分片，供看板与自检观测。
        self._session_started = True
        if not self.save_enabled:
            self.logger.info("音频落盘已关闭（仅统计与实时输出）")
            return
        self.save_dir.mkdir(parents=True, exist_ok=True)
        filename = f"vobe-{time.strftime('%Y%m%d-%H%M%S')}.webm"
        self.current_file = filename
        self._file = (self.save_dir / filename).open("ab")
        self.logger.info("调试落盘开始: %s", filename)

    def set_save_enabled(self, enabled: bool) -> None:
        """热切换落盘开关；关闭时立即收尾当前文件，开启时从下一次会话开始写入。"""
        enabled = bool(enabled)
        if enabled == self.save_enabled:
            return
        self.save_enabled = enabled
        if not enabled:
            if self._file is not None:
                try:
                    self._file.close()
                except Exception:
                    pass
                self._file = None
            self.current_file = ""
            self.logger.info("音频落盘已关闭")
        else:
            self.logger.info("音频落盘已开启（下一次开始收音时写入文件）")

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
        self.logger.info("音频会话结束，帧=%s 字节=%s", self.frames_received, self.bytes_received)
        self.current_file = ""

    def close(self) -> None:
        self.stop()

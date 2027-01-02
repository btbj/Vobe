# -*- coding: utf-8 -*-
"""音频分片接收、统计与调试落盘。

默认不落盘，音频仍会累计分片/字节统计并交由实时输出链路；
仅在调试时通过看板开关手动开启，按会话写入 WebM/Opus 文件。
"""
from __future__ import annotations

import time
from pathlib import Path

from .. import i18n


# 落盘目录内只清理这些音频文件，避免误删用户放在同一目录下的其他资料。
RECORDING_SUFFIXES = {".webm", ".opus", ".ogg", ".m4a", ".mp4", ".wav"}


def list_recording_files(save_dir: Path, keep: set[str] | None = None) -> list[Path]:
    """列出落盘目录内可清理的音频文件（跳过目录、符号链接与 keep 中的当前文件）。"""
    directory = Path(save_dir)
    if not directory.is_dir():
        return []
    kept = {str(name).lower() for name in (keep or set())}
    files: list[Path] = []
    try:
        for path in directory.iterdir():
            if path.is_symlink() or not path.is_file():
                continue
            if path.suffix.lower() not in RECORDING_SUFFIXES:
                continue
            if path.name.lower() in kept:
                continue
            files.append(path)
    except OSError:
        return []
    return sorted(files, key=lambda item: item.name)


def clear_recordings(save_dir: Path, keep: set[str] | None = None) -> dict:
    """清空落盘目录内的音频文件，返回删除数量、释放字节数、失败与保留文件列表。"""
    directory = Path(save_dir)
    kept_names = {str(name).lower() for name in (keep or set())}
    files = list_recording_files(directory, keep=keep)
    deleted = 0
    freed = 0
    failed: list[str] = []
    kept: list[str] = []
    try:
        if directory.is_dir():
            for path in sorted(directory.iterdir(), key=lambda item: item.name):
                if (not path.is_symlink() and path.is_file()
                        and path.suffix.lower() in RECORDING_SUFFIXES
                        and path.name.lower() in kept_names):
                    kept.append(path.name)
    except OSError:
        pass
    for path in files:
        try:
            size = path.stat().st_size
            path.unlink()
            deleted += 1
            freed += size
        except OSError:
            failed.append(path.name)
    return {"deleted": deleted, "freed": freed, "failed": failed, "kept": kept}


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
            i18n.log_event(self.logger, "info", "log.audio.save_off_stats")
            return
        self.save_dir.mkdir(parents=True, exist_ok=True)
        filename = f"vobe-{time.strftime('%Y%m%d-%H%M%S')}.webm"
        self.current_file = filename
        self._file = (self.save_dir / filename).open("ab")
        i18n.log_event(self.logger, "info", "log.audio.save_started", {"filename": filename})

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
            i18n.log_event(self.logger, "info", "log.audio.save_off")
        else:
            i18n.log_event(self.logger, "info", "log.audio.save_armed")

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
        i18n.log_event(
            self.logger, "info", "log.audio.session_ended",
            {"frames": self.frames_received, "bytes": self.bytes_received},
        )
        self.current_file = ""

    def close(self) -> None:
        self.stop()

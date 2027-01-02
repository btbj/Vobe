# -*- coding: utf-8 -*-
"""未实现平台的占位后端。

支持的平台见 factory.py：
- Windows: windows.py
- macOS: macos.py
- Linux: linux.py
其他平台使用本占位实现，明确报错而不是静默失败。
"""
from __future__ import annotations

from .base import PlatformBackend


class UnsupportedPlatformBackend(PlatformBackend):
    platform_name = "unsupported"

    def __init__(self, platform_name: str):
        self.platform_name = platform_name
        self.display_name = f"Unsupported platform ({platform_name})"

    def _unsupported(self) -> None:
        raise RuntimeError(f"Keyboard/mouse injection is not implemented on platform {self.platform_name}")

    def move_relative(self, dx: int, dy: int) -> None:
        self._unsupported()

    def click(self, button: str = "left", double: bool = False) -> None:
        self._unsupported()

    def wheel(self, delta: int) -> None:
        self._unsupported()

    def press_combo(self, code: str) -> None:
        self._unsupported()

    def hold_combo(self, code: str) -> None:
        self._unsupported()

    def release_combo(self, code: str) -> None:
        self._unsupported()

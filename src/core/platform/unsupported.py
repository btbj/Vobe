# -*- coding: utf-8 -*-
"""macOS / Linux 占位后端。

一期不实现具体注入；后续可按 PlatformBackend 分别补齐：
- macOS: Quartz / CGEvent 相关接口；
- Linux: uinput 或桌面环境等价输入后端。
"""
from __future__ import annotations

from .base import PlatformBackend


class UnsupportedPlatformBackend(PlatformBackend):
    platform_name = "unsupported"

    def __init__(self, platform_name: str):
        self.platform_name = platform_name

    def _unsupported(self) -> None:
        raise RuntimeError(f"当前平台 {self.platform_name} 尚未实现键鼠注入")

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

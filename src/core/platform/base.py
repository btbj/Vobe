# -*- coding: utf-8 -*-
"""跨平台平台能力抽象。

一期只提供 Windows 实现；macOS / Linux 后端在此接口契约后续补齐。
路由层只依赖 PlatformBackend，不直接调用操作系统专有 API。
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class PlatformBackend(ABC):
    """键鼠与音频设备能力契约。"""

    platform_name: str = "unknown"

    @abstractmethod
    def move_relative(self, dx: int, dy: int) -> None:
        """相对移动鼠标指针。"""

    @abstractmethod
    def click(self, button: str = "left", double: bool = False) -> None:
        """鼠标点击。button: left / right / middle。"""

    @abstractmethod
    def wheel(self, delta: int) -> None:
        """注入有符号滚轮量。"""

    @abstractmethod
    def press_combo(self, code: str) -> None:
        """按下并抬起单键或组合键。"""

    @abstractmethod
    def hold_combo(self, code: str) -> None:
        """保持按住组合键，供输入法热键使用。"""

    @abstractmethod
    def release_combo(self, code: str) -> None:
        """释放按住的组合键。"""

    def release_all(self) -> None:
        """断线兜底释放，默认无额外动作。"""

    # ---- 音频端点能力（可选，二期） ----
    def switch_default_input(self, keyword: str) -> tuple[bool, str]:
        """把系统默认麦克风切到名称包含 keyword 的录音端。返回 (成功, 状态文案)。"""
        return False, "当前平台未实现默认麦克风切换"

    def restore_default_input(self) -> tuple[bool, str]:
        """恢复连接前的默认麦克风。"""
        return True, "未改动默认麦克风"

    def list_input_devices(self) -> list[str]:
        """列出可用录音端点友好名（诊断用）。"""
        return []


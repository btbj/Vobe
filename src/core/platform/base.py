# -*- coding: utf-8 -*-
"""跨平台平台能力抽象。

平台实现：
- Windows：windows.py（SendInput 用户态键鼠注入 + COM 默认麦克风切换）
- macOS：macos.py（Quartz CGEvent 注入 + SwitchAudioSource 默认输入切换）
- Linux：linux.py（X11 XTest 注入 + pactl 默认输入切换）
- 其余平台：unsupported.py 占位

路由层只依赖 PlatformBackend，不直接调用操作系统专有 API。
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from ... import i18n

# 统一修饰键规范名：ctrl / shift / alt / win / cmd
MODIFIER_ALIASES = {
    "ctrl": "ctrl",
    "control": "ctrl",
    "shift": "shift",
    "alt": "alt",
    "option": "alt",
    "win": "win",
    "super": "win",
    "cmd": "cmd",
    "command": "cmd",
    "meta": "cmd",
}


def parse_combo(code: str) -> list[tuple[bool, str]]:
    """把 "right+ctrl+c" / "ctrl+shift+a" 解析为 [(是否右键, 键名), ...]。

    支持 right+ 前缀作用在任意修饰键上；其余部分按 + 拆分。
    """
    raw = str(code or "").strip().lower()
    parts = [part.strip() for part in raw.split("+") if part.strip()]
    tokens: list[tuple[bool, str]] = []
    i = 0
    while i < len(parts):
        if parts[i] == "right" and i + 1 < len(parts):
            tokens.append((True, parts[i + 1]))
            i += 2
            continue
        tokens.append((False, parts[i]))
        i += 1
    return tokens


def split_combo(code: str) -> tuple[list[tuple[bool, str, str]], list[str]]:
    """拆分组合键。

    返回 (modifiers, mains)：
    - modifiers: [(是否右键, 规范修饰名, 原始词), ...]，顺序保持输入顺序；
    - mains: 非修饰键主键列表（小写）。
    """
    modifiers: list[tuple[bool, str, str]] = []
    mains: list[str] = []
    for is_right, key in parse_combo(code):
        canon = MODIFIER_ALIASES.get(key)
        if canon is not None:
            modifiers.append((is_right, canon, key))
        else:
            mains.append(key)
    return modifiers, mains


def sounddevice_input_names() -> list[str]:
    """用 sounddevice 枚举录音端点（跨平台兜底，供不具备系统音频 CLI 时诊断）。"""
    try:
        import sounddevice as sd  # type: ignore
    except Exception:
        return []
    try:
        devices = sd.query_devices()
    except Exception:
        return []
    names: list[str] = []
    for dev in devices:
        try:
            if int(dev.get("max_input_channels", 0)) < 1:
                continue
            name = str(dev.get("name", "")).strip()
        except Exception:
            continue
        if name and name not in names:
            names.append(name)
    return names


class PlatformBackend(ABC):
    """键鼠与音频设备能力契约。"""

    platform_name: str = "unknown"
    display_name: str = "Unknown platform"

    @abstractmethod
    def move_relative(self, dx: int, dy: int) -> None:
        """相对移动鼠标指针。"""

    @abstractmethod
    def click(self, button: str = "left", double: bool = False) -> None:
        """鼠标点击。button: left / right / middle。"""

    @abstractmethod
    def wheel(self, delta: int) -> None:
        """注入有符号滚轮量（与 Windows WHEEL_DELTA 同量纲，120 为一格）。"""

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

    def permission_status(self) -> tuple[bool, str]:
        """平台注入权限自检。返回 (是否就绪, 状态文案)；文案携带 message_code/params。"""
        return True, i18n.LocalizedText("msg.perm.generic.ready")

    # ---- 音频端点能力（可选，二期） ----
    def switch_default_input(self, keyword: str) -> tuple[bool, str]:
        """把系统默认麦克风切到名称包含 keyword 的录音端。返回 (成功, 状态文案)。"""
        return False, i18n.LocalizedText("msg.di.not_implemented")

    def restore_default_input(self) -> tuple[bool, str]:
        """恢复连接前的默认麦克风。"""
        return True, i18n.LocalizedText("msg.di.untouched")

    def list_input_devices(self) -> list[str]:
        """列出可用录音端点友好名（诊断用）。"""
        return []

    def current_default_input(self) -> str:
        """返回系统当前默认录音端友好名；平台未实现或读取失败时返回空串。"""
        return ""

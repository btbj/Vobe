# -*- coding: utf-8 -*-
"""平台后端选择工厂与平台相关默认值。"""
from __future__ import annotations

import sys

from .base import PlatformBackend
from .unsupported import UnsupportedPlatformBackend

DEFAULT_AUDIO_KEYWORDS = {
    "windows": ("CABLE Output", "CABLE Input"),
    "macos": ("BlackHole 2ch", "BlackHole 2ch"),
    "linux": ("vobe_sink", "vobe_sink"),
}

WECHAT_DEFAULT_HOTKEYS = {
    "windows": "ctrl+win",
    "macos": "ctrl+cmd",
    "linux": "ctrl+win",
}


def platform_key(platform_name: str | None = None) -> str:
    """把 sys.platform / 传入值归一为 windows / macos / linux / 其他。"""
    raw = (platform_name if platform_name is not None else sys.platform).lower()
    if raw.startswith("win"):
        return "windows"
    if raw == "darwin" or raw.startswith("macos"):
        return "macos"
    if raw.startswith("linux"):
        return "linux"
    return raw


def create_backend(platform_name: str | None = None) -> PlatformBackend:
    """按平台创建 PlatformBackend。可显式传 platform_name 便于测试与诊断。"""
    key = platform_key(platform_name)
    if key == "windows":
        from .windows import WindowsBackend

        return WindowsBackend()
    if key == "macos":
        from .macos import MacOSBackend

        return MacOSBackend()
    if key == "linux":
        from .linux import LinuxBackend

        return LinuxBackend()
    return UnsupportedPlatformBackend(platform_name or sys.platform)


def default_audio_keywords(platform_name: str | None = None) -> tuple[str, str]:
    """返回当前平台默认的 (输入设备关键字, 输出设备关键字)。"""
    key = platform_key(platform_name)
    return DEFAULT_AUDIO_KEYWORDS.get(key, DEFAULT_AUDIO_KEYWORDS["windows"])


def default_wechat_hotkey(platform_name: str | None = None) -> str:
    """返回当前平台微信输入法语音热键的默认组合键。"""
    key = platform_key(platform_name)
    return WECHAT_DEFAULT_HOTKEYS.get(key, WECHAT_DEFAULT_HOTKEYS["windows"])

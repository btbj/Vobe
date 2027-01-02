# -*- coding: utf-8 -*-
"""Windows 用户态键鼠注入。

使用 ctypes 调用 SendInput，不安装内核驱动；默认麦克风切换见 windows_audio.py。
macOS / Linux 实现分别位于 macos.py、linux.py，均实现 PlatformBackend 接口。
"""
from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes

from .base import PlatformBackend
from ... import i18n

user32 = ctypes.WinDLL("user32", use_last_error=True)

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800

KEYEVENTF_KEYUP = 0x0002

MODIFIER_VK = {
    "ctrl": 0x11,
    "control": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "option": 0x12,
    "win": 0x5B,
    "super": 0x5B,
    "cmd": 0x5B,
    "command": 0x5B,
    "meta": 0x5B,
}

RIGHT_MODIFIER_VK = {
    "ctrl": 0xA3,
    "control": 0xA3,
    "shift": 0xA5,
    "alt": 0xA5,
    "option": 0xA5,
    "win": 0x5C,
    "cmd": 0x5C,
}

VK_TABLE = {
    "enter": 0x0D,
    "return": 0x0D,
    "backspace": 0x08,
    "back": 0x08,
    "tab": 0x09,
    "escape": 0x1B,
    "esc": 0x1B,
    "space": 0x20,
    "delete": 0x2E,
    "del": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "capslock": 0x14,
    ";": 0xBA,
    "=": 0xBB,
    ",": 0xBC,
    "-": 0xBD,
    ".": 0xBE,
    "/": 0xBF,
    "`": 0xC0,
    "[": 0xDB,
    "\\": 0xDC,
    "]": 0xDD,
    "'": 0xDE,
}
for i in range(1, 13):
    VK_TABLE[f"f{i}"] = 0x70 + i - 1


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]


def _vk_for(name: str) -> int:
    key = name.strip().lower()
    if key.startswith("right+"):
        _, target = key.split("+", 1)
        vk = RIGHT_MODIFIER_VK.get(target)
        if vk is not None:
            return vk
    if key in MODIFIER_VK:
        return MODIFIER_VK[key]
    if key in VK_TABLE:
        return VK_TABLE[key]
    if len(key) == 1:
        if "a" <= key <= "z":
            return ord(key.upper())
        if "0" <= key <= "9":
            return ord(key)
    raise ValueError(f"Unsupported key: {name}")


def _send(events: list[INPUT]) -> None:
    if not events:
        return
    arr = (INPUT * len(events))(*events)
    user32.SendInput(len(events), arr, ctypes.sizeof(INPUT))


def _mouse_event(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> None:
    evt = INPUT(type=INPUT_MOUSE)
    evt.u.mi = MOUSEINPUT(dx=dx, dy=dy, mouseData=data, dwFlags=flags, time=0, dwExtraInfo=None)
    _send([evt])


def _key_event(vk: int, key_up: bool = False) -> None:
    evt = INPUT(type=INPUT_KEYBOARD)
    evt.u.ki = KEYBDINPUT(
        wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP if key_up else 0, time=0, dwExtraInfo=None
    )
    _send([evt])


def _parse_combo(code: str) -> list[str]:
    return [part.strip() for part in str(code or "").split("+") if part.strip()]


class WindowsBackend(PlatformBackend):
    platform_name = "windows"
    display_name = "Windows"

    def move_relative(self, dx: int, dy: int) -> None:
        _mouse_event(MOUSEEVENTF_MOVE, dx=int(dx), dy=int(dy))

    def click(self, button: str = "left", double: bool = False) -> None:
        if button == "right":
            events = [(MOUSEEVENTF_RIGHTDOWN, 0), (MOUSEEVENTF_RIGHTUP, 0)]
        elif button == "middle":
            events = [(MOUSEEVENTF_MIDDLEDOWN, 0), (MOUSEEVENTF_MIDDLEUP, 0)]
        else:
            events = [(MOUSEEVENTF_LEFTDOWN, 0), (MOUSEEVENTF_LEFTUP, 0)]
        rounds = 2 if double else 1
        for _ in range(rounds):
            for flags, _ in events:
                _mouse_event(flags)

    def wheel(self, delta: int) -> None:
        _mouse_event(MOUSEEVENTF_WHEEL, data=int(delta))

    def _split_parts(self, code: str) -> tuple[list[str], list[str]]:
        parts = _parse_combo(code)
        modifiers = [p for p in parts if p in MODIFIER_VK or p.startswith("right+")]
        mains = [p for p in parts if p not in modifiers]
        return modifiers, mains

    def press_combo(self, code: str) -> None:
        modifiers, mains = self._split_parts(code)
        if not mains:
            for mod in modifiers:
                _key_event(_vk_for(mod))
            for mod in reversed(modifiers):
                _key_event(_vk_for(mod), key_up=True)
            return

        for mod in modifiers:
            _key_event(_vk_for(mod))
        for main in mains:
            _key_event(_vk_for(main))
        for main in reversed(mains):
            _key_event(_vk_for(main), key_up=True)
        for mod in reversed(modifiers):
            _key_event(_vk_for(mod), key_up=True)

    def hold_combo(self, code: str) -> None:
        modifiers, mains = self._split_parts(code)
        for mod in modifiers:
            _key_event(_vk_for(mod))
        for main in mains:
            _key_event(_vk_for(main))

    def release_combo(self, code: str) -> None:
        modifiers, mains = self._split_parts(code)
        for main in reversed(mains):
            _key_event(_vk_for(main), key_up=True)
        for mod in reversed(modifiers):
            _key_event(_vk_for(mod), key_up=True)

    def release_all(self) -> None:
        for mod in ("ctrl", "shift", "alt", "win"):
            _key_event(MODIFIER_VK[mod], key_up=True)

    # ---- 默认麦克风切换（二期，纯 ctypes/COM） ----
    def permission_status(self) -> tuple[bool, str]:
        return True, i18n.LocalizedText("msg.perm.windows.ready")

    def _audio_input(self, keyword: str):
        from .windows_audio import DefaultAudioInput

        helper = getattr(self, "_default_audio", None)
        if helper is None:
            helper = DefaultAudioInput(logging.getLogger("vobe"), keyword)
            self._default_audio = helper
        elif str(keyword or "").strip():
            helper.set_input_keyword(keyword)
        return helper

    def switch_default_input(self, keyword: str) -> tuple[bool, str]:
        return self._audio_input(keyword).switch_to_virtual()

    def restore_default_input(self) -> tuple[bool, str]:
        helper = getattr(self, "_default_audio", None)
        if helper is None:
            return True, i18n.LocalizedText("msg.di.untouched")
        return helper.restore()

    def list_input_devices(self) -> list[str]:
        return self._audio_input("").list_capture_devices()

    def current_default_input(self) -> str:
        return self._audio_input("").current_default_device()

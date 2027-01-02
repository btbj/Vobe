# -*- coding: utf-8 -*-
"""macOS 平台后端：Quartz CGEvent 键鼠注入 + SwitchAudioSource 默认输入切换。

实现约束：
- 键鼠注入用 ctypes 调系统自带 ApplicationServices 框架（CoreGraphics），
  不引入 pyobjc 等额外依赖；需要用户在「系统设置 → 隐私与安全性 → 辅助功能」
  中授权运行 VOBE 的终端或应用，否则 CGEventPost 会被系统丢弃。
- 默认麦克风切换依赖 `SwitchAudioSource`（`brew install switchaudio-osx`），
  缺失或失败时只返回状态文案，不影响主服务与音频落盘。
- 框架库在首次真正注入时懒加载，模块导入本身不触碰系统库，便于其他平台做单元测试。
"""
from __future__ import annotations

import ctypes
import ctypes.util
import logging
import shutil
import subprocess
import time

from .base import PlatformBackend, sounddevice_input_names, split_combo
from ... import i18n

# macOS 虚拟键码（ANSI 布局 kVK_*）
MAC_KEYCODES = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5,
    "z": 6, "x": 7, "c": 8, "v": 9, "b": 11,
    "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17,
    "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23,
    "=": 24, "9": 25, "7": 26, "-": 27, "8": 28, "0": 29,
    "]": 30, "o": 31, "u": 32, "[": 33, "i": 34, "p": 35,
    "enter": 36, "return": 36, "l": 37, "j": 38, "'": 39,
    "k": 40, ";": 41, "\\": 42, ",": 43, "/": 44,
    "n": 45, "m": 46, ".": 47, "tab": 48, "space": 49, "`": 50,
    "backspace": 51, "back": 51, "escape": 53, "esc": 53,
    "delete": 117, "del": 117, "home": 115, "end": 119,
    "left": 123, "right": 124, "down": 125, "up": 126,
    "capslock": 57,
}
for _i in range(1, 13):
    MAC_KEYCODES[f"f{_i}"] = [122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111][_i - 1]

# 修饰键：规范名 -> (左键码, 右键码, CGEventFlags 掩码)
MAC_MODIFIERS = {
    "ctrl": (59, 62, 1 << 18),
    "shift": (56, 60, 1 << 17),
    "alt": (58, 61, 1 << 19),
    "cmd": (55, 54, 1 << 20),
    # 兼容 Windows 习惯写法：win / super 在 macOS 上映射为 Command
    "win": (55, 54, 1 << 20),
}

# CGEventType
CG_EVENT_LEFT_MOUSE_DOWN = 1
CG_EVENT_LEFT_MOUSE_UP = 2
CG_EVENT_RIGHT_MOUSE_DOWN = 3
CG_EVENT_RIGHT_MOUSE_UP = 4
CG_EVENT_MOUSE_MOVED = 5
CG_EVENT_OTHER_MOUSE_DOWN = 25
CG_EVENT_OTHER_MOUSE_UP = 26
CG_HID_EVENT_TAP = 0
CG_SCROLL_EVENT_UNIT_LINE = 1
# 事件字段
CG_MOUSE_EVENT_CLICK_STATE = 1
CG_MOUSE_EVENT_DELTA_X = 4
CG_MOUSE_EVENT_DELTA_Y = 5


def keycode_for(name: str) -> int:
    """把按键名解析为 macOS 虚拟键码；未收录时抛 ValueError。"""
    key = str(name or "").strip().lower()
    if key in MAC_KEYCODES:
        return MAC_KEYCODES[key]
    if len(key) == 1 and key.isalnum():
        if key in MAC_KEYCODES:
            return MAC_KEYCODES[key]
        raise ValueError(f"Unsupported key: {name}")
    raise ValueError(f"Unsupported key: {name}")


def _as_int(value: float) -> int:
    return int(round(float(value)))


class MacOSBackend(PlatformBackend):
    platform_name = "macos"
    display_name = "macOS"

    def __init__(self) -> None:
        self._lib = None
        self._cf = None
        self._bound = False
        self._saved_input: str | None = None

    # ---- 动态库懒加载 ----
    def _load(self) -> None:
        if self._bound:
            return
        try:
            lib = ctypes.cdll.LoadLibrary(
                "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
            )
            cf = ctypes.cdll.LoadLibrary(
                "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
            )
        except OSError as exc:
            raise i18n.LocalizedError(
                "msg.perm.macos.error", {"detail": f"{type(exc).__name__}: {exc}"}
            ) from exc

        from ctypes import c_bool, c_double, c_int32, c_int64, c_uint16, c_uint32, c_uint64, c_void_p

        class CGPoint(ctypes.Structure):
            _fields_ = [("x", c_double), ("y", c_double)]

        self._point_cls = CGPoint
        lib.CGEventCreate.restype = c_void_p
        lib.CGEventCreate.argtypes = [c_void_p]
        lib.CGEventGetLocation.restype = CGPoint
        lib.CGEventGetLocation.argtypes = [c_void_p]
        lib.CGEventCreateMouseEvent.restype = c_void_p
        lib.CGEventCreateMouseEvent.argtypes = [c_void_p, c_uint32, CGPoint, c_uint32]
        lib.CGEventCreateKeyboardEvent.restype = c_void_p
        lib.CGEventCreateKeyboardEvent.argtypes = [c_void_p, c_uint16, c_bool]
        lib.CGEventCreateScrollWheelEvent.restype = c_void_p
        lib.CGEventCreateScrollWheelEvent.argtypes = [c_void_p, c_uint32, c_uint32]
        lib.CGEventSetFlags.restype = None
        lib.CGEventSetFlags.argtypes = [c_void_p, c_uint64]
        lib.CGEventSetIntegerValueField.restype = None
        lib.CGEventSetIntegerValueField.argtypes = [c_void_p, c_uint32, c_int64]
        lib.CGEventPost.restype = None
        lib.CGEventPost.argtypes = [c_uint32, c_void_p]
        lib.AXIsProcessTrusted.restype = c_bool
        lib.AXIsProcessTrusted.argtypes = []
        cf.CFRelease.restype = None
        cf.CFRelease.argtypes = [c_void_p]
        self._lib = lib
        self._cf = cf
        self._bound = True

    # ---- 权限自检 ----
    def permission_status(self) -> tuple[bool, str]:
        try:
            self._load()
            if self._lib.AXIsProcessTrusted():
                return True, i18n.LocalizedText("msg.perm.macos.granted")
            return False, i18n.LocalizedText("msg.perm.macos.denied")
        except Exception as exc:
            if isinstance(exc, i18n.LocalizedError):
                return False, i18n.LocalizedText(exc.code, exc.params)
            return False, i18n.LocalizedText("msg.perm.macos.error", {"detail": str(exc)})

    # ---- 鼠标 ----
    def _location(self):
        self._load()
        ev = self._lib.CGEventCreate(None)
        try:
            return self._lib.CGEventGetLocation(ev)
        finally:
            self._cf.CFRelease(ev)

    def _post(self, event) -> None:
        if event:
            try:
                self._lib.CGEventPost(CG_HID_EVENT_TAP, event)
            finally:
                self._cf.CFRelease(event)

    def move_relative(self, dx: int, dy: int) -> None:
        self._load()
        dx, dy = int(dx), int(dy)
        if dx == 0 and dy == 0:
            return
        loc = self._location()
        target = self._point_cls(loc.x + dx, loc.y + dy)
        ev = self._lib.CGEventCreateMouseEvent(None, CG_EVENT_MOUSE_MOVED, target, 0)
        if ev:
            self._lib.CGEventSetIntegerValueField(ev, CG_MOUSE_EVENT_DELTA_X, dx)
            self._lib.CGEventSetIntegerValueField(ev, CG_MOUSE_EVENT_DELTA_Y, dy)
        self._post(ev)

    def click(self, button: str = "left", double: bool = False) -> None:
        self._load()
        if button == "right":
            down_type, up_type, btn = CG_EVENT_RIGHT_MOUSE_DOWN, CG_EVENT_RIGHT_MOUSE_UP, 1
        elif button == "middle":
            down_type, up_type, btn = CG_EVENT_OTHER_MOUSE_DOWN, CG_EVENT_OTHER_MOUSE_UP, 2
        else:
            down_type, up_type, btn = CG_EVENT_LEFT_MOUSE_DOWN, CG_EVENT_LEFT_MOUSE_UP, 0
        rounds = 2 if double else 1
        loc = self._location()
        for idx in range(1, rounds + 1):
            down = self._lib.CGEventCreateMouseEvent(None, down_type, loc, btn)
            if down:
                self._lib.CGEventSetIntegerValueField(down, CG_MOUSE_EVENT_CLICK_STATE, idx)
            self._post(down)
            time.sleep(0.01)
            up = self._lib.CGEventCreateMouseEvent(None, up_type, loc, btn)
            if up:
                self._lib.CGEventSetIntegerValueField(up, CG_MOUSE_EVENT_CLICK_STATE, idx)
            self._post(up)
            time.sleep(0.02 if double else 0.01)

    def wheel(self, delta: int) -> None:
        self._load()
        delta = int(delta)
        if delta == 0:
            return
        lines = _as_int(delta / 120.0)
        if lines == 0:
            lines = 1 if delta > 0 else -1
        ev = self._lib.CGEventCreateScrollWheelEvent(None, CG_SCROLL_EVENT_UNIT_LINE, 1, lines)
        self._post(ev)

    # ---- 键盘 ----
    def _modifier(self, canon: str, is_right: bool) -> tuple[int, int]:
        left_kc, right_kc, flag = MAC_MODIFIERS[canon]
        return (right_kc if is_right else left_kc), flag

    def _post_key(self, keycode: int, down: bool, flags: int) -> None:
        ev = self._lib.CGEventCreateKeyboardEvent(None, keycode, bool(down))
        if flags:
            self._lib.CGEventSetFlags(ev, flags)
        self._post(ev)

    def press_combo(self, code: str) -> None:
        self._load()
        modifiers, mains = split_combo(code)
        if not modifiers and not mains:
            raise ValueError("Empty key combination")
        flags = 0
        pressed: list[tuple[int, int]] = []
        for is_right, canon, _raw in modifiers:
            kc, flag = self._modifier(canon, is_right)
            flags |= flag
            pressed.append((kc, flag))
            self._post_key(kc, True, flags)
        try:
            if not mains:
                return
            for main in mains:
                kc = keycode_for(main)
                self._post_key(kc, True, flags)
                self._post_key(kc, False, flags)
        finally:
            for kc, flag in reversed(pressed):
                flags &= ~flag
                self._post_key(kc, False, flags)

    def hold_combo(self, code: str) -> None:
        self._load()
        modifiers, mains = split_combo(code)
        if not modifiers and not mains:
            raise ValueError("Empty key combination")
        flags = 0
        for is_right, canon, _raw in modifiers:
            kc, flag = self._modifier(canon, is_right)
            flags |= flag
            self._post_key(kc, True, flags)
        for main in mains:
            self._post_key(keycode_for(main), True, flags)

    def release_combo(self, code: str) -> None:
        self._load()
        modifiers, mains = split_combo(code)
        flags = 0
        for _is_right, canon, _raw in modifiers:
            flags |= MAC_MODIFIERS[canon][2]
        for main in reversed(mains):
            self._post_key(keycode_for(main), False, flags)
        for is_right, canon, _raw in reversed(modifiers):
            kc, flag = self._modifier(canon, is_right)
            flags &= ~flag
            self._post_key(kc, False, flags)

    def release_all(self) -> None:
        try:
            self._load()
        except Exception:
            return
        for canon in ("ctrl", "shift", "alt", "cmd"):
            left_kc, right_kc, _flag = MAC_MODIFIERS[canon]
            for kc in (left_kc, right_kc):
                self._post_key(kc, False, 0)

    # ---- 默认麦克风切换（SwitchAudioSource CLI） ----
    @staticmethod
    def _which_switch() -> str | None:
        return shutil.which("SwitchAudioSource")

    @staticmethod
    def _cli_missing_message() -> str:
        return i18n.LocalizedText(
            "msg.di.cli_missing",
            {"cli": "SwitchAudioSource", "install": "brew install switchaudio-osx"},
        )

    def _run_switch(self, *args: str) -> subprocess.CompletedProcess:
        exe = self._which_switch()
        if not exe:  # pragma: no cover - 由调用方先判断
            raise FileNotFoundError(self._cli_missing_message())
        return subprocess.run([exe, "-t", "input", *args], capture_output=True, text=True, timeout=5)

    def _switch_list(self) -> list[str]:
        if not self._which_switch():
            return []
        try:
            res = self._run_switch("-a")
        except Exception:
            return []
        if res.returncode != 0:
            return []
        return [line.strip() for line in res.stdout.splitlines() if line.strip()]

    def _current_input(self) -> str:
        try:
            res = self._run_switch("-c")
        except Exception:
            return ""
        if res.returncode != 0:
            return ""
        return res.stdout.strip()

    def list_input_devices(self) -> list[str]:
        names = self._switch_list()
        if names:
            return names
        return sounddevice_input_names()

    def current_default_input(self) -> str:
        return self._current_input()

    def switch_default_input(self, keyword: str) -> tuple[bool, str]:
        kw = str(keyword or "").strip().lower()
        if not kw:
            return False, i18n.LocalizedText("msg.di.no_keyword")
        if not self._which_switch():
            return False, self._cli_missing_message()
        devices = self._switch_list()
        if not devices:
            return False, i18n.LocalizedText("msg.di.no_devices")
        match = next((name for name in devices if kw in name.lower()), None)
        if match is None:
            preview = ", ".join(devices[:5]) or "-"
            return False, i18n.LocalizedText(
                "msg.di.not_found", {"keyword": keyword, "preview": preview}
            )
        current = self._current_input()
        if current and current.lower() != match.lower():
            self._saved_input = current
        try:
            res = self._run_switch("-s", match)
        except Exception as exc:
            return False, i18n.LocalizedText("msg.di.switch_failed", {"detail": str(exc)})
        if res.returncode != 0:
            return False, i18n.LocalizedText(
                "msg.di.switch_failed",
                {"detail": res.stderr.strip() or str(res.returncode)},
            )
        verified = self._current_input()
        if verified and verified.lower() != match.lower():
            return False, i18n.LocalizedText("msg.di.verify_failed", {"device": verified})
        return True, i18n.LocalizedText("msg.di.switched", {"device": match})

    def restore_default_input(self) -> tuple[bool, str]:
        saved = self._saved_input
        if not saved:
            return True, i18n.LocalizedText("msg.di.untouched")
        if not self._which_switch():
            return False, self._cli_missing_message()
        try:
            res = self._run_switch("-s", saved)
        except Exception as exc:
            return False, i18n.LocalizedText("msg.di.restore_failed", {"detail": str(exc)})
        self._saved_input = None
        if res.returncode != 0:
            return False, i18n.LocalizedText(
                "msg.di.restore_failed",
                {"detail": res.stderr.strip() or str(res.returncode)},
            )
        return True, i18n.LocalizedText("msg.di.restored", {"device": saved})

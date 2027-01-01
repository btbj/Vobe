# -*- coding: utf-8 -*-
"""Linux 平台后端：X11 XTest 键鼠注入 + pactl 默认输入切换。

实现约束：
- 键鼠注入用 ctypes 调 libX11 + libXtst 的 XTest 扩展，不引入额外 Python 依赖；
  适用于 X11 会话以及 XWayland 下的 X11 应用。
- 原生 Wayland 会话没有通用注入 API，XTest 对原生 Wayland 窗口不生效；
  此时会给出切换到 X11 会话（如 Ubuntu 登录界面选择 "Ubuntu on Xorg"）的提示，
  不假装成功。
- 默认麦克风切换通过 `pactl`（PulseAudio / PipeWire-pulse 均提供）读写默认源；
  虚拟麦克风约定为名为 vobe_sink 的 null sink 的 monitor 源，会话断线/退出时恢复。
- 动态库与显示连接在首次注入时懒加载，模块导入本身不触碰系统库，便于跨平台测试。
"""
from __future__ import annotations

import ctypes
import ctypes.util
import re
import shutil
import subprocess
import time

from .base import PlatformBackend, sounddevice_input_names, split_combo

# 规范修饰名 -> (左 keysym 名, 右 keysym 名)
X11_MODIFIER_KEYSYMS = {
    "ctrl": ("Control_L", "Control_R"),
    "shift": ("Shift_L", "Shift_R"),
    "alt": ("Alt_L", "Alt_R"),
    "win": ("Super_L", "Super_R"),
    "cmd": ("Super_L", "Super_R"),
}

X11_KEYSYM_NAMES = {
    "enter": "Return",
    "return": "Return",
    "backspace": "BackSpace",
    "back": "BackSpace",
    "tab": "Tab",
    "escape": "Escape",
    "esc": "Escape",
    "space": "space",
    "delete": "Delete",
    "del": "Delete",
    "home": "Home",
    "end": "End",
    "left": "Left",
    "up": "Up",
    "right": "Right",
    "down": "Down",
    "capslock": "Caps_Lock",
    ";": "semicolon",
    "=": "equal",
    ",": "comma",
    "-": "minus",
    ".": "period",
    "/": "slash",
    "`": "grave",
    "[": "bracketleft",
    "\\": "backslash",
    "]": "bracketright",
    "'": "apostrophe",
}
for _i in range(1, 13):
    X11_KEYSYM_NAMES[f"f{_i}"] = f"F{_i}"

# XTest 按钮编号
X11_BUTTONS = {"left": 1, "middle": 2, "right": 3}
X11_WHEEL_UP = 4
X11_WHEEL_DOWN = 5

# XTestFakeKeyEvent / ButtonEvent / MotionEvent 布尔参数
_X_TRUE = 1
_X_FALSE = 0
_CURRENT_TIME = 0
_WAYLAND_HINT = (
    "无法连接 X11 显示：当前可能是原生 Wayland 会话，XTest 仅对 X11/XWayland 应用生效；"
    "请改用 X11 会话登录（如 Ubuntu 登录界面选择 “Ubuntu on Xorg”）"
)


def keysym_name(name: str) -> str:
    """把按键名解析为 X11 keysym 名；未收录时抛 ValueError。"""
    key = str(name or "").strip().lower()
    if key in X11_KEYSYM_NAMES:
        return X11_KEYSYM_NAMES[key]
    if len(key) == 1 and key.isalnum():
        return key
    raise ValueError(f"无法识别的按键: {name}")


def parse_source_blocks(text: str) -> list[dict[str, str]]:
    """解析 `pactl list sources` 文本，提取每个源的 Name 与 Description。"""
    sources: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in text.splitlines():
        if re.match(r"^\s*Source\s+#\d+", line):
            if current is not None:
                sources.append(current)
            current = {"name": "", "description": ""}
            continue
        if current is None:
            continue
        stripped = line.strip()
        if stripped.startswith("Name:") and not current["name"]:
            current["name"] = stripped.split(":", 1)[1].strip()
        elif stripped.startswith("Description:") and not current["description"]:
            current["description"] = stripped.split(":", 1)[1].strip()
    if current is not None:
        sources.append(current)
    return [item for item in sources if item.get("name")]


class LinuxBackend(PlatformBackend):
    platform_name = "linux"
    display_name = "Linux"

    def __init__(self) -> None:
        self._xlib = None
        self._xtst = None
        self._display = None
        self._loaded = False
        self._keycode_cache: dict[str, int] = {}
        self._saved_source: str | None = None

    # ---- X11 懒加载 ----
    def _load(self) -> None:
        if self._loaded:
            return
        x11_name = ctypes.util.find_library("X11") or "libX11.so.6"
        xtst_name = ctypes.util.find_library("Xtst") or "libXtst.so.6"
        try:
            xlib = ctypes.CDLL(x11_name)
            xtst = ctypes.CDLL(xtst_name)
        except OSError as exc:
            raise RuntimeError(
                f"加载 X11/XTest 动态库失败（需要 libX11 与 libXtst，例如 apt install libxtst6）: {exc}"
            ) from exc

        xlib.XOpenDisplay.restype = ctypes.c_void_p
        xlib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        xlib.XStringToKeysym.restype = ctypes.c_ulong
        xlib.XStringToKeysym.argtypes = [ctypes.c_char_p]
        xlib.XKeysymToKeycode.restype = ctypes.c_uint
        xlib.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        xlib.XFlush.restype = ctypes.c_int
        xlib.XFlush.argtypes = [ctypes.c_void_p]
        xtst.XTestFakeKeyEvent.restype = ctypes.c_int
        xtst.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        xtst.XTestFakeButtonEvent.restype = ctypes.c_int
        xtst.XTestFakeButtonEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        xtst.XTestFakeRelativeMotionEvent.restype = ctypes.c_int
        xtst.XTestFakeRelativeMotionEvent.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_ulong
        ]

        display = xlib.XOpenDisplay(None)
        if not display:
            raise RuntimeError(_WAYLAND_HINT)
        self._xlib = xlib
        self._xtst = xtst
        self._display = display
        self._loaded = True

    def permission_status(self) -> tuple[bool, str]:
        try:
            self._load()
        except Exception as exc:
            return False, str(exc)
        return True, "X11 XTest 就绪（无需额外授权）"

    # ---- X11 基础调用 ----
    def _flush(self) -> None:
        self._xlib.XFlush(self._display)

    def _keycode(self, keysym: str) -> int:
        cached = self._keycode_cache.get(keysym)
        if cached:
            return cached
        sym = self._xlib.XStringToKeysym(keysym.encode("utf-8"))
        if not sym:
            raise ValueError(f"X11 无法识别 keysym: {keysym}")
        code = int(self._xlib.XKeysymToKeycode(self._display, sym))
        if not code:
            raise ValueError(f"X11 无法映射 keycode: {keysym}")
        self._keycode_cache[keysym] = code
        return code

    def _modifier_keycode(self, canon: str, is_right: bool) -> int:
        left_name, right_name = X11_MODIFIER_KEYSYMS[canon]
        return self._keycode(right_name if is_right else left_name)

    def _key(self, keycode: int, down: bool) -> None:
        self._xtst.XTestFakeKeyEvent(self._display, keycode, _X_TRUE if down else _X_FALSE, _CURRENT_TIME)
        self._flush()

    def _button(self, button: int, down: bool) -> None:
        self._xtst.XTestFakeButtonEvent(
            self._display, button, _X_TRUE if down else _X_FALSE, _CURRENT_TIME
        )
        self._flush()

    # ---- 鼠标 ----
    def move_relative(self, dx: int, dy: int) -> None:
        self._load()
        dx, dy = int(dx), int(dy)
        if dx == 0 and dy == 0:
            return
        self._xtst.XTestFakeRelativeMotionEvent(self._display, dx, dy, _CURRENT_TIME)
        self._flush()

    def click(self, button: str = "left", double: bool = False) -> None:
        self._load()
        num = X11_BUTTONS.get(button, X11_BUTTONS["left"])
        for _ in range(2 if double else 1):
            self._button(num, True)
            time.sleep(0.01)
            self._button(num, False)
            time.sleep(0.02 if double else 0.01)

    def wheel(self, delta: int) -> None:
        self._load()
        delta = int(delta)
        if delta == 0:
            return
        notches = int(round(abs(delta) / 120.0)) or 1
        button = X11_WHEEL_UP if delta > 0 else X11_WHEEL_DOWN
        for _ in range(notches):
            self._button(button, True)
            self._button(button, False)

    # ---- 键盘 ----
    def press_combo(self, code: str) -> None:
        self._load()
        modifiers, mains = split_combo(code)
        if not modifiers and not mains:
            raise ValueError("空的按键指令")
        pressed: list[int] = []
        for is_right, canon, _raw in modifiers:
            kc = self._modifier_keycode(canon, is_right)
            pressed.append(kc)
            self._key(kc, True)
        try:
            if not mains:
                return
            for main in mains:
                kc = self._keycode(keysym_name(main))
                self._key(kc, True)
                self._key(kc, False)
        finally:
            for kc in reversed(pressed):
                self._key(kc, False)

    def hold_combo(self, code: str) -> None:
        self._load()
        modifiers, mains = split_combo(code)
        if not modifiers and not mains:
            raise ValueError("空的按键指令")
        for is_right, canon, _raw in modifiers:
            self._key(self._modifier_keycode(canon, is_right), True)
        for main in mains:
            self._key(self._keycode(keysym_name(main)), True)

    def release_combo(self, code: str) -> None:
        self._load()
        modifiers, mains = split_combo(code)
        for main in reversed(mains):
            self._key(self._keycode(keysym_name(main)), False)
        for is_right, canon, _raw in reversed(modifiers):
            self._key(self._modifier_keycode(canon, is_right), False)

    def release_all(self) -> None:
        try:
            self._load()
        except Exception:
            return
        for canon in ("ctrl", "shift", "alt", "win"):
            left_name, right_name = X11_MODIFIER_KEYSYMS[canon]
            for keysym in (left_name, right_name):
                try:
                    self._key(self._keycode(keysym), False)
                except Exception:
                    continue

    # ---- 默认麦克风切换（pactl） ----
    @staticmethod
    def _which_pactl() -> str | None:
        return shutil.which("pactl")

    def _run_pactl(self, *args: str) -> subprocess.CompletedProcess:
        exe = self._which_pactl()
        if not exe:
            raise FileNotFoundError("未找到 pactl 命令（需要 PulseAudio 或 PipeWire-pulse）")
        return subprocess.run([exe, *args], capture_output=True, text=True, timeout=5)

    def _list_sources(self) -> list[dict[str, str]]:
        res = self._run_pactl("list", "sources")
        if res.returncode != 0:
            raise RuntimeError(res.stderr.strip() or f"pactl list sources 失败（{res.returncode}）")
        return parse_source_blocks(res.stdout)

    def _current_default_source(self) -> str:
        try:
            res = self._run_pactl("get-default-source")
        except Exception:
            return ""
        if res.returncode != 0:
            return ""
        return res.stdout.strip()

    def list_input_devices(self) -> list[str]:
        if self._which_pactl():
            try:
                sources = self._list_sources()
                names = []
                for item in sources:
                    desc = item.get("description") or ""
                    name = item.get("name") or ""
                    label = desc or name
                    if name and desc and name not in desc:
                        label = f"{desc} ({name})"
                    if label and label not in names:
                        names.append(label)
                if names:
                    return names
            except Exception:
                pass
        return sounddevice_input_names()

    def current_default_input(self) -> str:
        return self._current_default_source()

    def switch_default_input(self, keyword: str) -> tuple[bool, str]:
        kw = str(keyword or "").strip().lower()
        if not kw:
            return False, "未配置默认麦克风关键字"
        if not self._which_pactl():
            return False, "未找到 pactl 命令（需要 PulseAudio 或 PipeWire-pulse）"
        try:
            sources = self._list_sources()
        except Exception as exc:
            return False, f"枚举音频输入源失败: {exc}"
        if not sources:
            return False, "系统未报告任何录音源"
        match = None
        for item in sources:
            haystack = f"{item.get('name', '')} {item.get('description', '')}".lower()
            if kw in haystack:
                match = item
                break
        if match is None:
            preview = "、".join((item.get("description") or item.get("name", "")) for item in sources[:5])
            return False, f"未找到名称包含 {keyword} 的录音源（可用: {preview}）"
        target = match["name"]
        current = self._current_default_source()
        if current and current != target:
            self._saved_source = current
        try:
            res = self._run_pactl("set-default-source", target)
        except Exception as exc:
            return False, f"切换默认录音源失败: {exc}"
        if res.returncode != 0:
            return False, f"切换默认录音源失败: {res.stderr.strip() or res.returncode}"
        verified = self._current_default_source()
        if verified and verified != target:
            return False, f"切换未生效，当前默认源仍为 {verified}"
        label = match.get("description") or target
        return True, f"默认麦克风已切换为 {label}"

    def restore_default_input(self) -> tuple[bool, str]:
        saved = self._saved_source
        if not saved:
            return True, "未改动默认麦克风"
        if not self._which_pactl():
            return False, "未找到 pactl 命令，无法恢复默认麦克风"
        try:
            res = self._run_pactl("set-default-source", saved)
        except Exception as exc:
            return False, f"恢复默认麦克风失败: {exc}"
        self._saved_source = None
        if res.returncode != 0:
            return False, f"恢复默认麦克风失败: {res.stderr.strip() or res.returncode}"
        return True, f"默认麦克风已恢复为 {saved}"

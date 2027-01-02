# -*- coding: utf-8 -*-
"""VOBE Python 原生桌面看板。

仅使用 Tkinter 原生控件绘制，不加载任何 HTML 前端页面。
布局遵循深色极简设计：顶部品牌栏、左侧扫码入口、右侧链路监控与快捷配置、底部诊断日志。
"""
from __future__ import annotations

import asyncio
import json
import logging
import queue
import ssl
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from pathlib import Path
from tkinter import ttk
from typing import Any

import qrcode
from aiohttp import ClientSession
from PIL import Image, ImageDraw, ImageTk
from . import config
from . import i18n
from . import icons as icon_set
from . import single_instance
from .core.audio_bridge import clear_recordings as clear_recording_files, list_recording_files
from .core.platform.base import parse_combo
from .core.platform.factory import default_wechat_hotkey
from .server import bind_tls, create_app, server_of
from .version import APP_VERSION as _APP_VERSION


# 设计系统 Token（方向 A「机架通道」）：同一套 Token 名在 dark / light 两主题下仅取值不同。
# 组件内只引用 Token，不允许散落十六进制色值。
DARK_COLORS = {
    "canvas": "#0E1113",
    "panel": "#161A1D",
    "channel": "#1F2429",
    "line": "#2D333A",
    "line_strong": "#3D444D",
    "log_bg": "#0B0E10",
    "accent": "#3CE3A2",
    "accent_hover": "#66ECBC",
    "accent_soft": "#1E3A30",
    "ok": "#35C789",
    "warn": "#F0A04B",
    "error": "#F2605C",
    "idle": "#5C6570",
    "text": "#F1F4F5",
    "text_2": "#9AA4AE",
    "text_disabled": "#59616B",
    # 二维码容器固定白底与深色墨块，不随主题反色
    "qr_paper": "#FFFFFF",
    "qr_ink": "#161B1E",
}

LIGHT_COLORS = {
    "canvas": "#F5F7F8",
    "panel": "#FFFFFF",
    "channel": "#EDF1F3",
    "line": "#DCE2E6",
    "line_strong": "#C3CCD2",
    "log_bg": "#F0F3F4",
    "accent": "#0FA978",
    "accent_hover": "#0C8F66",
    "accent_soft": "#DCEFE7",
    "ok": "#1F9D6B",
    "warn": "#C97A2B",
    "error": "#D64541",
    "idle": "#9AA4AC",
    "text": "#161B1E",
    "text_2": "#5B6670",
    "text_disabled": "#A6AEB6",
    "qr_paper": "#FFFFFF",
    "qr_ink": "#161B1E",
}

# 历史别名：仅作兼容保留，组件内统一使用设计系统 Token 名。
for _palette in (DARK_COLORS, LIGHT_COLORS):
    _palette.update({
        "base": _palette["canvas"],
        "surface": _palette["panel"],
        "border": _palette["line"],
        "border_strong": _palette["line_strong"],
        "log": _palette["log_bg"],
        "cyan": _palette["accent"],
        "green": _palette["ok"],
        "amber": _palette["warn"],
        "red": _palette["error"],
        "text_secondary": _palette["text_2"],
        "hover": _palette["channel"],
    })

COLORS = dict(DARK_COLORS)

# 字族分 UI_FONT / MONO_FONT 两组；设计系统 3.1 给出跨平台字族栈，Tkinter 只接受单一字族，
# 因此按平台取栈内首选字族（Windows: Segoe UI / Consolas；macOS: PingFang SC / Menlo；Linux: Noto / DejaVu）。
# 600 字重（body-strong / section / task-head）采用“借用字体家族名”：优先选用系统自带带 SemiBold/Medium
# 家族名的字体（如 "Segoe UI Semibold"），以 weight=normal 渲染，避免 Tk 只有 normal/bold 两档时把 600 退化成 700。
if sys.platform.startswith("win"):
    _UI_FONT_DEFAULT, _MONO_FONT_DEFAULT = "Segoe UI", "Consolas"
    _UI_FONT_CANDIDATES = ("Segoe UI", "Microsoft YaHei UI", "Microsoft YaHei", "Arial")
    _MONO_FONT_CANDIDATES = ("Consolas", "Cascadia Mono", "Courier New")
    _UI_FONT_SEMIBOLD_CANDIDATES = ("Segoe UI Semibold", "Segoe UI Variable Text Semibold")
elif sys.platform == "darwin":
    _UI_FONT_DEFAULT, _MONO_FONT_DEFAULT = "PingFang SC", "Menlo"
    _UI_FONT_CANDIDATES = ("PingFang SC", "Helvetica Neue", "Arial")
    _MONO_FONT_CANDIDATES = ("Menlo", "SF Mono", "Monaco")
    _UI_FONT_SEMIBOLD_CANDIDATES = ("PingFang SC Semibold", "PingFang SC Medium", "Helvetica Neue Medium")
else:
    _UI_FONT_DEFAULT, _MONO_FONT_DEFAULT = "Noto Sans CJK SC", "DejaVu Sans Mono"
    _UI_FONT_CANDIDATES = ("Noto Sans CJK SC", "Noto Sans SC", "DejaVu Sans")
    _MONO_FONT_CANDIDATES = ("DejaVu Sans Mono", "Liberation Mono", "Noto Sans Mono")
    _UI_FONT_SEMIBOLD_CANDIDATES = (
        "Noto Sans CJK SC SemiBold", "Noto Sans CJK SC Medium",
        "Noto Sans SC SemiBold", "Noto Sans SC Medium",
    )
UI_FONT, MONO_FONT = _UI_FONT_DEFAULT, _MONO_FONT_DEFAULT
UI_FONT_SEMIBOLD = UI_FONT
_UI_SEMIBOLD_BORROWED = False
FONT_SANS = UI_FONT
FONT_MONO = MONO_FONT
APP_VERSION = f"v{_APP_VERSION}"


def _font_tuple(family: str, size: int, weight: str | None = None) -> tuple:
    return (family, size) if weight is None else (family, size, weight)


def _pick_available_family(root: tk.Misc, candidates: tuple[str, ...]) -> str | None:
    """在 Tk 实际可用字族中挑选候选家族名；校验 actual('family')，避免仅存在于清单却回退到默认字体。"""
    try:
        available = {name.lower(): name for name in tkfont.families(root)}
    except Exception:
        return None
    for cand in candidates:
        actual = available.get(cand.lower())
        if not actual:
            continue
        try:
            probe = tkfont.Font(root=root, family=actual, size=10, weight="normal")
            if str(probe.actual("family")).lower() == actual.lower():
                return actual
        except Exception:
            continue
    return None


def configure_font_tokens(root: tk.Misc) -> None:
    """在 Tk root 创建后解析字族与 600 字重借用家族名，并刷新全部 FONT_* 模块常量。"""
    global UI_FONT, MONO_FONT, UI_FONT_SEMIBOLD, _UI_SEMIBOLD_BORROWED
    global FONT_SANS, FONT_MONO, FONT_CAPTION, FONT_CAPTION_SMALL, FONT_BODY
    global FONT_BODY_STRONG, FONT_SECTION, FONT_TASK, FONT_MONO_NUM, FONT_MONO_SMALL
    global FONT_MONO_STRONG, FONT_MONO_BIG
    UI_FONT = _pick_available_family(root, _UI_FONT_CANDIDATES) or _UI_FONT_DEFAULT
    MONO_FONT = _pick_available_family(root, _MONO_FONT_CANDIDATES) or _MONO_FONT_DEFAULT
    borrowed = _pick_available_family(root, _UI_FONT_SEMIBOLD_CANDIDATES)
    if borrowed:
        UI_FONT_SEMIBOLD = borrowed
        _UI_SEMIBOLD_BORROWED = True
        strong_weight: str | None = None
    else:
        UI_FONT_SEMIBOLD = UI_FONT
        _UI_SEMIBOLD_BORROWED = False
        strong_weight = "bold"
    FONT_SANS, FONT_MONO = UI_FONT, MONO_FONT
    # 字号阶梯（设计系统 3.2）：caption 12 / body 13 / body-strong 13 600 / section 14 600 / task-head 18 600
    FONT_CAPTION = _font_tuple(UI_FONT, -12)
    FONT_CAPTION_SMALL = _font_tuple(UI_FONT, -11)
    FONT_BODY = _font_tuple(UI_FONT, -13)
    FONT_BODY_STRONG = _font_tuple(UI_FONT_SEMIBOLD, -13, strong_weight)
    FONT_SECTION = _font_tuple(UI_FONT_SEMIBOLD, -14, strong_weight)
    FONT_TASK = _font_tuple(UI_FONT_SEMIBOLD, -18, strong_weight)
    FONT_MONO_NUM = _font_tuple(MONO_FONT, -12)
    FONT_MONO_SMALL = _font_tuple(MONO_FONT, -11)
    FONT_MONO_STRONG = _font_tuple(MONO_FONT, -12, "bold")
    FONT_MONO_BIG = _font_tuple(MONO_FONT, -22)


# 先按默认字族初始化模块常量；VobeDashboard 创建 Tk root 后会调用 configure_font_tokens 精确解析。
FONT_CAPTION = _font_tuple(UI_FONT, -12)
FONT_CAPTION_SMALL = _font_tuple(UI_FONT, -11)
FONT_BODY = _font_tuple(UI_FONT, -13)
FONT_BODY_STRONG = _font_tuple(UI_FONT, -13, "bold")
FONT_SECTION = _font_tuple(UI_FONT, -14, "bold")
FONT_TASK = _font_tuple(UI_FONT, -18, "bold")
FONT_MONO_NUM = _font_tuple(MONO_FONT, -12)
FONT_MONO_SMALL = _font_tuple(MONO_FONT, -11)
FONT_MONO_STRONG = _font_tuple(MONO_FONT, -12, "bold")
FONT_MONO_BIG = _font_tuple(MONO_FONT, -22)
ICON_STROKE = 1.8


class RoundedPanel(tk.Frame):
    """原生 Frame 圆角描边容器：四角叠 Pillow 4× 超采样圆角补片 + 四边 1px 描边条。

    Tk Frame 的 highlightborder 只能是直角，且子控件无法覆盖高亮环；这里改用
    highlightthickness=0，保持 Frame 原生布局/请求尺寸传播，再用四条 1px 边条和四角
    圆角补片绘制抗锯齿圆角描边。设计系统 4.3：面板/通道条 6px、地址条/平台标签 4px；
    无边框底色容器同样支持圆角。
    """

    def __init__(self, parent: tk.Widget, *, bg: str | None = None, border: str | None = None,
                 radius: int = 6, **kwargs: Any) -> None:
        self._radius = int(radius)
        for key in ("fill_height", "highlightthickness", "highlightbackground",
                    "highlightcolor", "highlightwidth", "relief", "borderwidth", "bd"):
            kwargs.pop(key, None)
        self._surface = bg or COLORS["panel"]
        self._border = border if border is not None else COLORS["line"]
        try:
            self._parent_bg = str(parent.cget("bg"))
        except Exception:
            self._parent_bg = COLORS.get("canvas", COLORS["panel"])
        # Frame 的 padx/pady 会把 place 坐标原点一起内缩，导致圆角补片和边条盖在内容上；
        # 因此这里不把内边距交给 Frame，而是用一个内部 content 容器承载真正的内边距。
        pad_x = int(kwargs.pop("padx", 0) or 0)
        pad_y = int(kwargs.pop("pady", 0) or 0)
        tk.Frame.__init__(self, parent, bg=self._surface, bd=0, highlightthickness=0, **kwargs)
        if pad_x or pad_y:
            self.content = tk.Frame(self, bg=self._surface)
            self.content.pack(fill="both", expand=True, padx=pad_x, pady=pad_y)
        else:
            self.content = self  # 兼容 RoundedPanel(...).content 作为子控件父级的写法
        self._corner_photos: dict[tuple, Any] = {}
        self._corners: list[tk.Label] = []
        self._edges: list[tk.Widget] = []
        for corner in ("nw", "ne", "sw", "se"):
            lbl = tk.Label(self, bd=0, highlightthickness=0, padx=0, pady=0,
                           bg=self._parent_bg, borderwidth=0)
            lbl._corner = corner  # type: ignore[attr-defined]
            self._corners.append(lbl)
        self._refresh_corners()
        self.bind("<Configure>", self._on_configure, add="+")
        self.after_idle(self._place_corners)

    def _sync_edges(self) -> None:
        if self._border and not self._edges:
            for edge in ("top", "bottom", "left", "right"):
                widget = tk.Frame(self, bg=self._border, bd=0, highlightthickness=0)
                widget._edge = edge  # type: ignore[attr-defined]
                self._edges.append(widget)
        elif not self._border and self._edges:
            for widget in self._edges:
                widget.destroy()
            self._edges = []
        elif self._border:
            for widget in self._edges:
                widget.configure(bg=self._border)

    def _corner_photo(self, corner: str) -> Any:
        key = (corner, self._radius, self._surface, self._border, self._parent_bg)
        cached = self._corner_photos.get(key)
        if cached is not None:
            return cached
        scale, full = 4, 64
        size = max(2, self._radius + 4)
        img = Image.new("RGB", (full * scale, full * scale), self._parent_bg)
        draw = ImageDraw.Draw(img)
        r = max(0, min(self._radius * scale, (full * scale - 1) // 2))
        if self._border:
            draw.rounded_rectangle((0, 0, full * scale - 1, full * scale - 1),
                                   radius=r, fill=self._border)
            if full > 2:
                inner_r = max(0, min((self._radius - 1) * scale, ((full - 2) * scale - 1) // 2))
                draw.rounded_rectangle(
                    (scale, scale, (full - 1) * scale - 1, (full - 1) * scale - 1),
                    radius=inner_r, fill=self._surface,
                )
        else:
            draw.rounded_rectangle((0, 0, full * scale - 1, full * scale - 1),
                                   radius=r, fill=self._surface)
        down = img.resize((full, full), Image.Resampling.LANCZOS)
        if corner == "nw":
            box = (0, 0, size, size)
        elif corner == "ne":
            box = (full - size, 0, full, size)
        elif corner == "sw":
            box = (0, full - size, size, full)
        else:
            box = (full - size, full - size, full, full)
        photo = ImageTk.PhotoImage(down.crop(box), master=self)
        if len(self._corner_photos) >= 16:
            self._corner_photos.clear()
        self._corner_photos[key] = photo
        return photo

    def _refresh_corners(self) -> None:
        self._sync_edges()
        for lbl in getattr(self, "_corners", []):
            corner = str(getattr(lbl, "_corner", "nw"))
            photo = self._corner_photo(corner)
            lbl.configure(image=photo, bg=self._parent_bg)
            lbl.image = photo  # type: ignore[attr-defined]
        self._place_corners()

    def _place_corners(self) -> None:
        if not getattr(self, "_corners", None):
            return
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        width, height = self.winfo_width(), self.winfo_height()
        radius = self._radius
        for lbl in self._corners:
            corner = str(getattr(lbl, "_corner", "nw"))
            if corner == "nw":
                lbl.place(x=0, y=0, anchor="nw")
            elif corner == "ne":
                lbl.place(relx=1.0, y=0, x=0, anchor="ne")
            elif corner == "sw":
                lbl.place(x=0, rely=1.0, y=0, anchor="sw")
            else:
                lbl.place(relx=1.0, rely=1.0, x=0, y=0, anchor="se")
            lbl.lift()
        if self._edges and width > 1 and height > 1:
            for widget in self._edges:
                edge = str(getattr(widget, "_edge", "top"))
                if edge == "top":
                    widget.place(x=radius, y=0, width=max(0, width - 2 * radius), height=1)
                elif edge == "bottom":
                    widget.place(x=radius, rely=1.0, y=-1, width=max(0, width - 2 * radius), height=1)
                elif edge == "left":
                    widget.place(x=0, y=radius, width=1, height=max(0, height - 2 * radius))
                else:
                    widget.place(x=width - 1, y=radius, width=1, height=max(0, height - 2 * radius))
                widget.lift()

    def _on_configure(self, _event: Any = None) -> None:
        self._place_corners()

    def configure(self, cnf: Any = None, **kw: Any) -> Any:
        if not getattr(self, "_corners", None):
            return tk.Frame.configure(self, cnf, **kw)
        if isinstance(cnf, dict):
            kw = {**cnf, **kw}
        elif cnf is not None:
            return tk.Frame.configure(self, cnf, **kw)
        redraw = False
        if "bg" in kw or "background" in kw:
            value = kw.pop("bg", kw.pop("background", None))
            if value is not None:
                self._surface = str(value)
                redraw = True
        border_value = None
        if "highlightbackground" in kw:
            border_value = kw.pop("highlightbackground")
        if "border" in kw:
            border_value = kw.pop("border", border_value)
        if border_value is not None:
            self._border = str(border_value)
            redraw = True
        for key in ("highlightthickness", "highlightcolor", "highlightwidth", "borderwidth", "bd"):
            kw.pop(key, None)
        kw["bg"] = self._surface
        result = tk.Frame.configure(self, **kw)
        if getattr(self, "content", None) is not self and self.content is not None:
            try:
                self.content.configure(bg=self._surface)
            except Exception:
                pass
        if redraw:
            self._refresh_corners()
        return result

    config = configure

    def cget(self, key: str) -> Any:
        if getattr(self, "_corners", None):
            if key in ("bg", "background"):
                return self._surface
            if key in ("highlightbackground", "border"):
                return self._border
        return tk.Frame.cget(self, key)


class Card(RoundedPanel):
    """三栏面板容器：panel 表面 + 1px line 圆角 6px 描边 + Lucide 标题图标（原型 .col / .col-title）。"""

    def __init__(self, parent: tk.Widget, title: str, icon: str = "circle",
                 **kwargs: Any) -> None:
        super().__init__(parent, bg=COLORS["panel"], border=COLORS["line"], radius=6, **kwargs)
        head = tk.Frame(self, bg=COLORS["panel"])
        head.pack(fill="x", padx=16, pady=(14, 10))
        photo = ImageTk.PhotoImage(
            icon_set.render_pillow(icon, size=14, color=COLORS["text_2"], stroke=ICON_STROKE))
        self._title_icon = tk.Label(head, bg=COLORS["panel"], image=photo, bd=0, highlightthickness=0)
        self._title_icon.image = photo  # type: ignore[attr-defined]
        self._title_icon.pack(side="left", padx=(0, 8))
        self.title = tk.Label(head, text=title, bg=COLORS["panel"], fg=COLORS["text_2"],
                              font=FONT_CAPTION, anchor="w")
        self.title.pack(side="left")
        self.body = tk.Frame(self, bg=COLORS["panel"])
        self.body.pack(fill="both", expand=True, padx=16, pady=(0, 16))


def detect_system_theme() -> str:
    """未显式配置主题时跟随系统偏好：Windows 注册表 / macOS defaults / Linux gsettings。"""
    try:
        if sys.platform.startswith("win"):
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return "light" if int(value) else "dark"
        if sys.platform == "darwin":
            out = subprocess.run(
                ["defaults", "read", "-g", "AppleInterfaceStyle"],
                capture_output=True, text=True, timeout=1.5,
            )
            return "dark" if out.stdout.strip().lower() == "dark" else "light"
        out = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
            capture_output=True, text=True, timeout=1.5,
        )
        text = (out.stdout or "").strip().lower()
        if "prefer-dark" in text:
            return "dark"
        if text:
            return "light"
    except Exception:
        pass
    return "dark"


class OutlineButton(tk.Canvas):
    """Canvas 自绘的可复用按钮：对齐设计系统 3.2 / 4.3 / 5.7 / 7。

    - 6px 圆角 + 1px Token 描边（外框填边框色、内框填表面色，逐像素圆角无锯齿噪点）；
    - 四态：primary（accent 文字 + channel 底 + accent 描边）/ secondary / ghost / danger，另有 disabled；
    - 悬停：描边切 hover_border、底色/文字切 activebackground/activeforeground；
    - 按压：1px 内缩描边 + 内容下移 1px（设计系统 7 按压反馈）；
    - 支持文字、左侧图标、纯图标，自动按字体度量计算请求宽高；支持键盘 Space/Return 触发与焦点描边；
    - 保留 tk.Button 风格接口：configure/config/cget/invoke/state，便于替换原有调用。
    """

    RADIUS = 6
    ICON_GAP = 6

    @staticmethod
    def _widget_bg(parent: tk.Widget) -> str | None:
        try:
            value = parent.cget("bg")
            if value:
                return str(value)
        except Exception:
            pass
        try:
            value = parent.cget("background")
            if value:
                return str(value)
        except Exception:
            pass
        return None

    @staticmethod
    def _style_palette(style: str, surface: str) -> dict[str, str]:
        if style == "primary":
            return {
                "surface": COLORS["channel"], "fg": COLORS["accent"],
                "border": COLORS["accent"], "hover_border": COLORS["accent_hover"],
                "hover_bg": COLORS["accent_soft"], "hover_fg": COLORS["accent"],
            }
        if style == "danger":
            return {
                "surface": surface, "fg": COLORS["error"],
                "border": COLORS["error"], "hover_border": COLORS["error"],
                "hover_bg": COLORS["channel"], "hover_fg": COLORS["error"],
            }
        if style == "disabled":
            return {
                "surface": surface, "fg": COLORS["text_disabled"],
                "border": COLORS["line"], "hover_border": COLORS["line"],
                "hover_bg": surface, "hover_fg": COLORS["text_disabled"],
            }
        # secondary / ghost 共用设计系统 5.7 次按钮配色，底色可来自父容器（panel/channel/canvas）
        return {
            "surface": surface, "fg": COLORS["text_2"],
            "border": COLORS["line"], "hover_border": COLORS["accent"],
            "hover_bg": COLORS["channel"], "hover_fg": COLORS["text"],
        }

    def __init__(self, parent: tk.Widget, **kw: Any) -> None:
        self._ready = False
        self._style = str(kw.pop("style", "secondary") or "secondary")
        self._text = str(kw.pop("text", "") or "")
        self._command = kw.pop("command", None)
        self._font_spec = kw.pop("font", None) or FONT_CAPTION
        self._padx = int(kw.pop("padx", 10))
        self._pady = int(kw.pop("pady", 5))
        self._radius = int(kw.pop("radius", self.RADIUS))
        self._state = str(kw.pop("state", "normal") or "normal")
        if self._style == "disabled" and "state" not in kw:
            self._state = "disabled"
        self._parent_bg = kw.pop("parent_bg", None) or self._widget_bg(parent) or COLORS["panel"]
        surface_override = kw.pop("bg", None)
        surface = str(surface_override) if surface_override is not None else COLORS["panel"]
        palette = self._style_palette(self._style, surface)
        self._surface = palette["surface"]
        fg_override = kw.pop("fg", None)
        self._fg = str(fg_override) if fg_override is not None else palette["fg"]
        border_override = kw.pop("highlightbackground", kw.pop("border", None))
        self._border = str(border_override) if border_override is not None else palette["border"]
        hover_override = kw.pop("hover_border", None)
        self._hover_border = str(hover_override) if hover_override is not None else palette["hover_border"]
        active_bg = kw.pop("activebackground", kw.pop("hover_bg", None))
        self._hover_bg = str(active_bg) if active_bg is not None else palette["hover_bg"]
        active_fg = kw.pop("activeforeground", kw.pop("hover_fg", None))
        self._hover_fg = str(active_fg) if active_fg is not None else palette["hover_fg"]
        self._press_bg = str(kw.pop("pressbackground", None) or self._hover_bg)
        self._press_fg = str(kw.pop("pressforeground", None) or self._hover_fg)
        image = kw.pop("image", None)
        self._image: Any = image
        self.image: Any = image  # 持有 PhotoImage 引用，防止被 GC 回收
        cursor = kw.pop("cursor", None)
        self._cursor = str(cursor) if cursor else "hand2"
        takefocus = kw.pop("takefocus", True)
        # 兼容旧 tk.Button 构造参数（relief/bd/compound/highlightthickness 等由 Canvas 自绘取代）
        for legacy_key in ("highlightthickness", "highlightcolor", "relief", "bd", "overrelief",
                           "compound", "default", "underline", "wraplength", "justify",
                           "disabledforeground", "textvariable", "bitmap", "anchor", "width", "height"):
            kw.pop(legacy_key, None)
        self._hovered = False
        self._pressed = False
        self._focused = False
        tk.Canvas.__init__(
            self, parent, width=1, height=1, bg=self._parent_bg, bd=0, highlightthickness=0,
            takefocus=(1 if takefocus else 0), cursor=("arrow" if self._state == "disabled" else self._cursor),
        )
        self._font = tkfont.Font(root=self, font=self._font_spec)
        self._icon_w = 0
        self._icon_h = 0
        self._text_w = 0
        self._line_h = int(self._font.metrics("linespace"))
        self._req_w = 1
        self._req_h = 1
        self._surface_cache: dict[tuple, Any] = {}
        self._ready = True
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Configure>", lambda _e: self._redraw())
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<FocusIn>", self._on_focus_in)
        self.bind("<FocusOut>", self._on_focus_out)
        self.bind("<space>", self._on_key_press)
        self.bind("<KeyRelease-space>", self._on_key_release)
        self.bind("<Return>", self._on_key_invoke)
        self._layout()
        self._redraw()

    def _update_cursor(self) -> None:
        tk.Canvas.configure(self, cursor=("arrow" if self._state == "disabled" else self._cursor))

    def _layout(self) -> None:
        """按 token 字体与图标/文字度量计算请求尺寸，供 pack/grid 正确布局。"""
        self._line_h = int(self._font.metrics("linespace"))
        self._text_w = int(self._font.measure(self._text)) if self._text else 0
        self._icon_w = 0
        self._icon_h = 0
        if self._image is not None:
            try:
                self._icon_w = int(self._image.width())
                self._icon_h = int(self._image.height())
            except Exception:
                self._icon_w, self._icon_h = 14, 14
        gap = self.ICON_GAP if (self._image is not None and self._text) else 0
        content_w = self._icon_w + gap + self._text_w
        content_h = max(self._line_h, self._icon_h)
        self._req_w = max(1, int(round(content_w + 2 * self._padx + 2)))
        self._req_h = max(18, int(round(content_h + 2 * self._pady + 2)))
        tk.Canvas.configure(self, width=self._req_w, height=self._req_h)
        self._redraw()

    def _surface_photo(self, w: int, h: int, inset: int, border: str, fill: str) -> Any:
        """用 Pillow 4× 超采样 + LANCZOS 下采样生成抗锯齿圆角底板，消除 Tk 多边形锯齿。"""
        key = (w, h, inset, border, fill, self._radius, self._parent_bg)
        cached = self._surface_cache.get(key)
        if cached is not None:
            return cached
        scale = 4
        sw, sh = max(1, w * scale), max(1, h * scale)
        img = Image.new("RGB", (sw, sh), self._parent_bg)
        draw = ImageDraw.Draw(img)
        x1 = inset * scale
        y1 = inset * scale
        x2 = (w - inset) * scale - 1
        y2 = (h - inset) * scale - 1
        if x2 > x1 and y2 > y1:
            max_r = max(0, min(w - 2 * inset, h - 2 * inset) // 2)
            radius = max(0, min(self._radius - inset, max_r)) * scale
            # 外层边框色 + 内层表面色叠出 1px 描边，再整体下采样得到平滑边缘。
            draw.rounded_rectangle((x1, y1, x2, y2), radius=radius, fill=border)
            if (x2 - x1) > 2 * scale and (y2 - y1) > 2 * scale:
                inner_r = max(0, radius - scale)
                draw.rounded_rectangle((x1 + scale, y1 + scale, x2 - scale, y2 - scale),
                                       radius=inner_r, fill=fill)
        down = img.resize((max(1, w), max(1, h)), Image.Resampling.LANCZOS)
        photo = ImageTk.PhotoImage(down, master=self)
        if len(self._surface_cache) >= 32:
            self._surface_cache.clear()
        self._surface_cache[key] = photo
        return photo

    def _redraw(self) -> None:
        if not self._ready or not self.winfo_exists():
            return
        self.delete("all")
        w = int(self.winfo_width())
        h = int(self.winfo_height())
        if w <= 1 or h <= 1:
            w, h = self._req_w, self._req_h
        disabled = self._state == "disabled"
        pressed = bool(self._pressed and self._hovered and not disabled)
        if disabled:
            border, fill, fg = COLORS["line"], self._surface, COLORS["text_disabled"]
        elif pressed:
            border, fill, fg = self._hover_border, self._press_bg, self._press_fg
        elif self._hovered or self._focused:
            border, fill, fg = self._hover_border, self._hover_bg, self._hover_fg
        else:
            border, fill, fg = self._border, self._surface, self._fg

        # 抗锯齿圆角底板（按下时四周内缩 1px）
        inset = 1 if pressed else 0
        photo = self._surface_photo(w, h, inset, border, fill)
        self.create_image(0, 0, image=photo, anchor="nw", tags="surface")

        content_items: list[int] = []
        gap = self.ICON_GAP if (self._image is not None and self._text) else 0
        content_w = self._icon_w + gap + self._text_w
        cy = h / 2.0 + (1.0 if pressed else 0.0)
        if self._image is not None and self._text:
            start_x = (w - content_w) / 2.0
            content_items.append(self.create_image(start_x + self._icon_w / 2.0, cy,
                                                   image=self._image, anchor="center"))
            content_items.append(self.create_text(start_x + self._icon_w + gap, cy, text=self._text, fill=fg,
                                                  font=self._font_spec, anchor="w"))
        elif self._image is not None:
            content_items.append(self.create_image(w / 2.0, cy, image=self._image, anchor="center"))
        elif self._text:
            content_items.append(self.create_text(w / 2.0, cy, text=self._text, fill=fg,
                                                  font=self._font_spec, anchor="center"))
        # Tk Canvas 的文本/图像 bbox 按整数像素取整，奇数宽高按钮上会出现 1px 偏右/偏下；
        # 按实际 bbox 再居中一次，确保图标+文字组合与纯文字在几何中心对齐。
        self._center_content_items(content_items, w / 2.0, cy)

    def _center_content_items(self, items: list[int], target_x: float, target_y: float) -> None:
        boxes = []
        for item in items:
            try:
                box = self.bbox(item)
            except Exception:
                box = None
            if box:
                boxes.append(box)
        if not boxes:
            return
        x1 = min(b[0] for b in boxes)
        y1 = min(b[1] for b in boxes)
        x2 = max(b[2] for b in boxes)
        y2 = max(b[3] for b in boxes)
        dx = target_x - (x1 + x2) / 2.0
        dy = target_y - (y1 + y2) / 2.0
        if abs(dx) > 1e-6 or abs(dy) > 1e-6:
            for item in items:
                self.move(item, dx, dy)

    def _apply_style(self, style: str) -> None:
        self._style = style or "secondary"
        palette = self._style_palette(self._style, self._surface)
        self._surface = palette["surface"]
        self._fg = palette["fg"]
        self._border = palette["border"]
        self._hover_border = palette["hover_border"]
        self._hover_bg = palette["hover_bg"]
        self._hover_fg = palette["hover_fg"]
        self._press_bg, self._press_fg = self._hover_bg, self._hover_fg
        if self._style == "disabled":
            self._state = "disabled"
        self._update_cursor()

    def _on_enter(self, _event: Any = None) -> None:
        self._hovered = True
        if self._state != "disabled":
            self._redraw()

    def _on_leave(self, _event: Any = None) -> None:
        self._hovered = False
        self._pressed = False
        self._redraw()

    def _inside(self, event: Any) -> bool:
        try:
            return 0 <= int(event.x) <= self.winfo_width() and 0 <= int(event.y) <= self.winfo_height()
        except Exception:
            return False

    def _on_press(self, _event: Any = None) -> str:
        if self._state == "disabled":
            return "break"
        try:
            self.focus_set()
        except Exception:
            pass
        self._hovered = True
        self._pressed = True
        self._redraw()
        return "break"

    def _on_release(self, event: Any = None) -> str:
        if self._state == "disabled":
            return "break"
        was_pressed = self._pressed
        self._pressed = False
        self._hovered = self._inside(event) if event is not None else False
        self._redraw()
        if was_pressed and self._hovered:
            self.invoke()
        return "break"

    def _on_focus_in(self, _event: Any = None) -> None:
        self._focused = True
        self._redraw()

    def _on_focus_out(self, _event: Any = None) -> None:
        self._focused = False
        self._pressed = False
        self._redraw()

    def clear_interaction_state(self) -> None:
        """清除悬停/按压/焦点高亮，用于打开模态弹窗时避免触发按钮残留高亮。"""
        self._hovered = False
        self._pressed = False
        self._focused = False
        self._redraw()

    def _on_key_press(self, _event: Any = None) -> str:
        if self._state == "disabled":
            return "break"
        self._pressed = True
        self._hovered = True
        self._redraw()
        return "break"

    def _on_key_release(self, _event: Any = None) -> str:
        if self._state == "disabled":
            return "break"
        was_pressed = self._pressed
        self._pressed = False
        self._redraw()
        if was_pressed:
            self.invoke()
        return "break"

    def _on_key_invoke(self, _event: Any = None) -> str:
        if self._state != "disabled":
            self.invoke()
        return "break"

    def invoke(self) -> Any:
        if self._state == "disabled" or self._command is None:
            return None
        return self._command()

    def configure(self, cnf: Any = None, **kw: Any) -> Any:
        if not getattr(self, "_ready", False):
            if cnf is not None and not isinstance(cnf, dict):
                return tk.Canvas.configure(self, cnf)
            if isinstance(cnf, dict):
                kw = {**cnf, **kw}
            return tk.Canvas.configure(self, **kw) if kw else None
        if cnf is not None:
            if isinstance(cnf, dict):
                kw = {**cnf, **kw}
            elif isinstance(cnf, str):
                return self.cget(cnf)
            else:
                return tk.Canvas.configure(self, cnf)
        needs_layout = False
        needs_font = False
        changed_style = False
        style = None
        for key, value in kw.items():
            if key == "text":
                self._text = str(value or "")
                needs_layout = True
            elif key == "fg":
                self._fg = str(value)
            elif key == "bg":
                self._surface = str(value)
            elif key in ("highlightbackground", "border"):
                self._border = str(value)
            elif key == "hover_border":
                self._hover_border = str(value)
            elif key in ("activebackground", "hover_bg"):
                self._hover_bg = str(value)
                self._press_bg = str(value)
            elif key in ("activeforeground", "hover_fg"):
                self._hover_fg = str(value)
                self._press_fg = str(value)
            elif key == "state":
                self._state = str(value or "normal")
                self._update_cursor()
            elif key == "command":
                self._command = value
            elif key == "font":
                self._font_spec = value
                self._font = tkfont.Font(root=self, font=self._font_spec)
                needs_font = True
                needs_layout = True
            elif key == "image":
                self._image = value
                self.image = value
                needs_layout = True
            elif key == "padx":
                self._padx = int(value)
                needs_layout = True
            elif key == "pady":
                self._pady = int(value)
                needs_layout = True
            elif key == "radius":
                self._radius = int(value)
            elif key == "style":
                style = str(value or "secondary")
                changed_style = True
            elif key in ("cursor", "takefocus"):
                continue
            else:
                continue
        if changed_style and style is not None:
            self._apply_style(style)
        if needs_font or needs_layout or changed_style:
            self._layout()
        else:
            self._redraw()
        return None

    config = configure

    def cget(self, key: str) -> Any:
        mapping = {
            "text": "_text", "fg": "_fg", "bg": "_surface", "state": "_state",
            "highlightbackground": "_border", "border": "_border",
            "hover_border": "_hover_border", "activebackground": "_hover_bg",
            "activeforeground": "_hover_fg", "command": "_command",
            "font": "_font_spec", "image": "_image", "style": "_style",
            "padx": "_padx", "pady": "_pady", "radius": "_radius",
        }
        if key in mapping:
            return getattr(self, mapping[key])
        return tk.Canvas.cget(self, key)


# 设计系统命名别名：新代码可直接使用 CanvasButton。
CanvasButton = OutlineButton


def _rounded_field_photo(master: tk.Misc, cache: dict[tuple, Any], width: int, height: int,
                         radius: int, border: str, fill: str, parent_bg: str) -> Any:
    """输入类控件抗锯齿圆角底板：Pillow 4× 超采样 + LANCZOS 下采样，设计系统 radius 4px。"""
    key = (width, height, radius, border, fill, parent_bg)
    cached = cache.get(key)
    if cached is not None:
        return cached
    scale = 4
    sw, sh = max(1, width * scale), max(1, height * scale)
    img = Image.new("RGB", (sw, sh), parent_bg)
    draw = ImageDraw.Draw(img)
    r = max(0, min(radius * scale, min(width, height) * scale // 2))
    draw.rounded_rectangle((0, 0, sw - 1, sh - 1), radius=r, fill=border)
    if sw > 2 * scale and sh > 2 * scale:
        inner_r = max(0, r - scale)
        draw.rounded_rectangle((scale, scale, sw - 1 - scale, sh - 1 - scale),
                               radius=inner_r, fill=fill)
    down = img.resize((max(1, width), max(1, height)), Image.Resampling.LANCZOS)
    photo = ImageTk.PhotoImage(down, master=master)
    if len(cache) >= 24:
        cache.clear()
    cache[key] = photo
    return photo


class _RoundedFieldCanvas(tk.Canvas):
    """输入类控件的公共 Canvas 基类：channel 底、1px line-strong 圆角 4px 描边，悬停/聚焦 accent。"""

    def __init__(self, parent: tk.Widget, *, height: int = 36, radius: int = 4,
                 parent_bg: str | None = None, **kw: Any) -> None:
        try:
            bg = parent_bg or str(parent.cget("bg"))
        except Exception:
            bg = COLORS["panel"]
        self._parent_bg = bg
        self._surface = COLORS["channel"]
        self._border = COLORS["line_strong"]
        self._hover_border = COLORS["accent"]
        self._radius = int(radius)
        self._focused = False
        self._hovered = False
        self._field_cache: dict[tuple, Any] = {}
        self._req_h = int(height)
        tk.Canvas.__init__(self, parent, width=120, height=self._req_h, bg=bg,
                           highlightthickness=0, bd=0, takefocus=1, **kw)
        self.bind("<Enter>", self._field_enter, add="+")
        self.bind("<Leave>", self._field_leave, add="+")
        self.bind("<FocusIn>", self._field_focus_in, add="+")
        self.bind("<FocusOut>", self._field_focus_out, add="+")
        self.bind("<Configure>", lambda _e: self._redraw(), add="+")

    def _field_enter(self, _event: Any = None) -> None:
        self._hovered = True
        self._redraw()

    def _field_leave(self, _event: Any = None) -> None:
        self._hovered = False
        self._redraw()

    def _field_focus_in(self, _event: Any = None) -> None:
        self._focused = True
        self._redraw()

    def _field_focus_out(self, _event: Any = None) -> None:
        self._focused = False
        self._redraw()

    def _field_border_color(self) -> str:
        return self._hover_border if (self._focused or self._hovered) else self._border

    def _field_size(self) -> tuple[int, int]:
        w = int(self.winfo_width())
        h = int(self.winfo_height())
        if w <= 1:
            w = 120
        if h <= 1:
            h = self._req_h
        return w, h

    def _draw_field_background(self) -> tuple[int, int]:
        w, h = self._field_size()
        photo = _rounded_field_photo(self, self._field_cache, w, h, self._radius,
                                     self._field_border_color(), self._surface, self._parent_bg)
        self.create_image(0, 0, image=photo, anchor="nw")
        return w, h

    def _redraw(self) -> None:
        raise NotImplementedError


class CanvasSelect(_RoundedFieldCanvas):
    """设计系统下拉选择控件：Canvas 绘制圆角输入框 + 无边框圆角弹出列表，替代原生 ttk.Combobox。"""

    def __init__(self, parent: tk.Widget, values: list[str], variable: tk.StringVar | None = None,
                 command: Any = None, height: int = 36, font: Any = None, **kw: Any) -> None:
        super().__init__(parent, height=height, **kw)
        self._values = [str(v) for v in values]
        if variable is None:
            variable = tk.StringVar(value=self._values[0] if self._values else "")
        self._variable = variable
        self._command = command
        self._font_spec = font or FONT_BODY
        self._font = tkfont.Font(root=self, font=self._font_spec)
        self._chevron_cache: dict[tuple, Any] = {}
        self._menu: tk.Toplevel | None = None
        self._menu_canvas: tk.Canvas | None = None
        self._menu_prev_grab: Any = None
        self._menu_prev_focus: Any = None
        self._menu_size = (0, 0)
        self._menu_row_h = 32
        self._menu_pad = 6
        self._menu_hover = -1
        self._menu_photo_cache: dict[tuple, Any] = {}
        self._row_photo_cache: dict[tuple, Any] = {}
        self._trace_name = self._variable.trace_add("write", self._on_variable_changed)
        self.bind("<ButtonPress-1>", self._on_select_click, add="+")
        self.bind("<KeyPress-Down>", self._on_key_down, add="+")
        self.bind("<KeyPress-Up>", self._on_key_up, add="+")
        self.bind("<KeyPress-Return>", self._on_key_activate, add="+")
        self.bind("<KeyPress-space>", self._on_key_activate, add="+")
        self.bind("<Destroy>", self._on_destroy, add="+")
        self._redraw()

    def _on_variable_changed(self, *_args: Any) -> None:
        try:
            if self.winfo_exists():
                self._redraw()
        except Exception:
            pass

    def _ellipsize(self, text: str, max_width: int) -> str:
        if not text or self._font.measure(text) <= max_width:
            return text
        suffix = "…"
        out = text
        while out and self._font.measure(out + suffix) > max_width:
            out = out[:-1]
        return out + suffix

    def _chevron_photo(self, icon_key: str, color: str) -> Any:
        key = (icon_key, color)
        cached = self._chevron_cache.get(key)
        if cached is not None:
            return cached
        img = icon_set.render_pillow(icon_key, size=14, color=color, stroke=ICON_STROKE)
        photo = ImageTk.PhotoImage(img, master=self)
        if len(self._chevron_cache) >= 12:
            self._chevron_cache.clear()
        self._chevron_cache[key] = photo
        return photo

    def _current_index(self) -> int:
        try:
            return self._values.index(self._variable.get())
        except ValueError:
            return -1

    def _redraw(self) -> None:
        if not getattr(self, "_font", None) or not self.winfo_exists():
            return
        self.delete("all")
        w, h = self._draw_field_background()
        text = self._variable.get()
        display = self._ellipsize(text, max(20, w - 44))
        item = self.create_text(12, h / 2.0, text=display, anchor="w",
                                fill=COLORS["text"], font=self._font_spec)
        box = self.bbox(item)
        if box:
            self.move(item, 0, h / 2.0 - (box[1] + box[3]) / 2.0)
        icon_key = "chevron-up" if self._menu is not None else "chevron-down"
        icon_color = COLORS["accent"] if self._focused else COLORS["text_2"]
        self.create_image(w - 12, h / 2.0, image=self._chevron_photo(icon_key, icon_color), anchor="e")

    def _on_select_click(self, _event: Any = None) -> str:
        try:
            self.focus_set()
        except Exception:
            pass
        if self._menu is not None:
            self._close_menu(focus_back=False)
        else:
            self._open_menu()
        return "break"

    def _on_key_down(self, _event: Any = None) -> str:
        self._open_menu()
        return "break"

    def _on_key_up(self, _event: Any = None) -> str:
        self._open_menu()
        return "break"

    def _on_key_activate(self, _event: Any = None) -> str:
        self._open_menu()
        return "break"

    def _open_menu(self) -> None:
        if self._menu is not None or not self._values:
            return
        root = self.winfo_toplevel()
        width = max(120, int(self.winfo_width()))
        row_h = 32
        pad = 6
        height = pad * 2 + row_h * len(self._values)
        popup = tk.Toplevel(root)
        popup.withdraw()
        popup.overrideredirect(True)
        popup.configure(bg=COLORS["panel"], highlightthickness=0, bd=0)
        try:
            popup.transient(root)
        except Exception:
            pass
        canvas = tk.Canvas(popup, width=width, height=height, bg=COLORS["panel"],
                           highlightthickness=0, bd=0, takefocus=1)
        canvas.pack()
        self._menu = popup
        self._menu_canvas = canvas
        self._menu_size = (width, height)
        self._menu_row_h = row_h
        self._menu_pad = pad
        self._menu_hover = self._current_index()
        x = self.winfo_rootx()
        below = self.winfo_rooty() + self.winfo_height() + 4
        try:
            screen_h = popup.winfo_screenheight()
        except Exception:
            screen_h = 1080
        if below + height > screen_h - 40:
            y = max(0, self.winfo_rooty() - height - 4)
        else:
            y = below
        popup.geometry(f"{width}x{height}+{x}+{y}")
        popup.deiconify()
        popup.lift()
        popup.update_idletasks()
        canvas.bind("<Motion>", self._on_menu_motion)
        canvas.bind("<ButtonPress-1>", self._on_menu_click)
        canvas.bind("<Up>", lambda _e: self._move_menu(-1))
        canvas.bind("<Down>", lambda _e: self._move_menu(1))
        canvas.bind("<Return>", self._choose_hovered)
        canvas.bind("<space>", self._choose_hovered)
        canvas.bind("<Escape>", lambda _e: self._close_menu(focus_back=True))
        popup.bind("<Escape>", lambda _e: self._close_menu(focus_back=True))
        # 抓取必须落在 canvas 上：这样点击列表外的空白处时，事件会携带相对 canvas 的
        # 越界坐标进入 _on_menu_click，从而立即收起下拉层；抓取在 overrideredirect
        # 的 popup 上时，外部点击只到达 Toplevel，不会进入列表点击处理。
        try:
            self._menu_prev_grab = self.grab_current()
            self._menu_prev_focus = popup.focus_get()
        except Exception:
            self._menu_prev_grab = None
            self._menu_prev_focus = None
        try:
            canvas.grab_set()
            popup.focus_force()
            canvas.focus_set()
        except Exception:
            pass
        self._draw_menu()
        self._redraw()

    def _draw_menu(self) -> None:
        canvas = self._menu_canvas
        if canvas is None:
            return
        try:
            if not canvas.winfo_exists():
                return
        except Exception:
            return
        width, height = self._menu_size
        canvas.delete("all")
        photo = _rounded_field_photo(canvas, self._menu_photo_cache, width, height, 4,
                                     COLORS["line_strong"], COLORS["channel"], COLORS["panel"])
        canvas.create_image(0, 0, image=photo, anchor="nw")
        selected = self._current_index()
        row_w = max(1, width - 2 * self._menu_pad)
        row_h = max(1, self._menu_row_h - 2)
        for idx, value in enumerate(self._values):
            y = self._menu_pad + idx * self._menu_row_h
            if idx == selected or idx == self._menu_hover:
                key = (row_w, row_h, COLORS["accent_soft"], COLORS["channel"])
                row_photo = self._row_photo_cache.get(key)
                if row_photo is None:
                    row_photo = _rounded_field_photo(canvas, self._row_photo_cache, row_w, row_h,
                                                     4, COLORS["accent_soft"], COLORS["accent_soft"],
                                                     COLORS["channel"])
                canvas.create_image(self._menu_pad, y + 1, image=row_photo, anchor="nw")
            color = COLORS["accent"] if idx == selected else COLORS["text"]
            cy = y + row_h / 2.0
            item = canvas.create_text(self._menu_pad + 10, cy, text=value, anchor="w",
                                      fill=color, font=self._font_spec)
            box = canvas.bbox(item)
            if box:
                canvas.move(item, 0, cy - (box[1] + box[3]) / 2.0)

    def _on_menu_motion(self, event: Any) -> None:
        if self._menu is None:
            return
        row = int((event.y - self._menu_pad) // self._menu_row_h)
        hover = row if 0 <= row < len(self._values) else -1
        if hover != self._menu_hover:
            self._menu_hover = hover
            self._draw_menu()

    def _on_menu_click(self, event: Any) -> str:
        if self._menu is None:
            return "break"
        width, height = self._menu_size
        if event.x < 0 or event.y < 0 or event.x >= width or event.y >= height:
            self._close_menu(focus_back=False)
            return "break"
        row = int((event.y - self._menu_pad) // self._menu_row_h)
        if 0 <= row < len(self._values):
            self._choose_index(row)
        else:
            self._close_menu(focus_back=False)
        return "break"

    def _move_menu(self, delta: int) -> str:
        if self._menu is None or not self._values:
            return "break"
        count = len(self._values)
        current = self._menu_hover if 0 <= self._menu_hover < count else self._current_index()
        if current < 0:
            current = 0 if delta > 0 else count - 1
        else:
            current = (current + delta) % count
        self._menu_hover = current
        self._draw_menu()
        return "break"

    def _choose_hovered(self, _event: Any = None) -> str:
        if self._menu_hover >= 0:
            self._choose_index(self._menu_hover)
        else:
            self._close_menu(focus_back=True)
        return "break"

    def _choose_index(self, idx: int) -> None:
        if not (0 <= idx < len(self._values)):
            return
        value = self._values[idx]
        self._close_menu(focus_back=True)
        self._variable.set(value)
        if self._command is not None:
            try:
                self._command()
            except Exception:
                pass

    def _close_menu(self, focus_back: bool = False) -> None:
        popup = self._menu
        canvas = self._menu_canvas
        prev_grab = self._menu_prev_grab
        prev_focus = self._menu_prev_focus
        self._menu = None
        self._menu_canvas = None
        self._menu_prev_grab = None
        self._menu_prev_focus = None
        if canvas is not None:
            try:
                canvas.grab_release()
            except Exception:
                pass
        if popup is not None:
            try:
                popup.grab_release()
            except Exception:
                pass
            try:
                popup.destroy()
            except Exception:
                pass
        # 恢复打开下拉前的模态 grab（例如热键弹窗的 grab），避免关闭列表后弹窗失去模态。
        if prev_grab is not None:
            try:
                if prev_grab.winfo_exists():
                    prev_grab.grab_set()
            except Exception:
                pass
        if focus_back:
            try:
                self.focus_set()
            except Exception:
                pass
        elif prev_focus is not None:
            try:
                if prev_focus.winfo_exists():
                    prev_focus.focus_set()
            except Exception:
                pass
        try:
            if self.winfo_exists():
                self._redraw()
        except Exception:
            pass

    def _on_destroy(self, event: Any) -> None:
        if event.widget is not self:
            return
        popup = self._menu
        self._menu = None
        self._menu_canvas = None
        if popup is not None:
            try:
                popup.grab_release()
            except Exception:
                pass
            try:
                popup.destroy()
            except Exception:
                pass


class CanvasHotkeyInput(_RoundedFieldCanvas):
    """可聚焦的组合键显示/捕获框：Canvas 圆角 4px 描边，文本按实际 bbox 居中。"""

    def __init__(self, parent: tk.Widget, text: str = "", placeholder: str | None = None,
                 height: int = 40, font: Any = None, **kw: Any) -> None:
        super().__init__(parent, height=height, **kw)
        self._text = str(text or "")
        self._placeholder = i18n.t("modal.hotkey.placeholder") if placeholder is None else str(placeholder or "")
        self._font_spec = font or FONT_MONO_NUM
        self._font = tkfont.Font(root=self, font=self._font_spec)
        self.bind("<ButtonPress-1>", self._on_hotkey_click, add="+")
        self._redraw()

    def set_text(self, text: str) -> None:
        self._text = str(text or "")
        self._redraw()

    def get_text(self) -> str:
        return self._text

    def _on_hotkey_click(self, _event: Any = None) -> str:
        try:
            self.focus_set()
        except Exception:
            pass
        self._redraw()
        return "break"

    def _ellipsize(self, text: str, max_width: int) -> str:
        if not text or self._font.measure(text) <= max_width:
            return text
        suffix = "…"
        out = text
        while out and self._font.measure(out + suffix) > max_width:
            out = out[:-1]
        return out + suffix

    def _redraw(self) -> None:
        if not getattr(self, "_font", None) or not self.winfo_exists():
            return
        self.delete("all")
        w, h = self._draw_field_background()
        text = self._text if self._text else self._placeholder
        color = COLORS["text"] if self._text else COLORS["text_2"]
        display = self._ellipsize(text, max(20, w - 24))
        item = self.create_text(w / 2.0, h / 2.0, text=display, anchor="center",
                                fill=color, font=self._font_spec)
        box = self.bbox(item)
        if box:
            self.move(item, w / 2.0 - (box[0] + box[2]) / 2.0,
                      h / 2.0 - (box[1] + box[3]) / 2.0)



class TokenScale(tk.Canvas):
    """设计系统滑块：4px 圆头轨道（line）+ accent 已填充段 + 12px accent 圆形滑块，步长固定 0.1。

    设计系统 8.1 首选 ttk.Scale，但 clam 主题在 Windows 上会绘制整圈背景色矩形且滑块带握持条纹，
    无法呈现原型中的细轨道与圆形滑块，因此按 8.1 允许的自绘控件方式用 Canvas 实现，保留 set/get/command 接口。
    """

    def __init__(self, parent: tk.Widget, from_: float = 0.2, to: float = 3.0, value: float = 1.0,
                 step: float = 0.1, command: Any = None, height: int = 22, **kw: Any) -> None:
        super().__init__(parent, height=height, bg=COLORS["panel"], highlightthickness=0, bd=0,
                         cursor="hand2", takefocus=1, **kw)
        self._from = float(from_)
        self._to = float(to)
        self._step = float(step)
        self._command = command
        self._value = self._snap(float(value))
        self._dragging = False
        self._scale_photo_cache: dict[tuple, Any] = {}
        self.bind("<Configure>", lambda _e: self._redraw())
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Left>", lambda _e: self._nudge(-self._step))
        self.bind("<Right>", lambda _e: self._nudge(self._step))
        self.bind("<FocusIn>", lambda _e: self._redraw())
        self.bind("<FocusOut>", lambda _e: self._redraw())

    def _snap(self, value: float) -> float:
        value = max(self._from, min(self._to, value))
        steps = round((value - self._from) / self._step)
        snapped = self._from + steps * self._step
        return round(max(self._from, min(self._to, snapped)), 1)

    def get(self) -> float:
        return self._value

    def set(self, value: float) -> None:
        """外部同步数值（不触发 command，与 ttk.Scale.set 行为一致）。"""
        snapped = self._snap(float(value))
        if snapped != self._value:
            self._value = snapped
        self._redraw()

    def _pad(self) -> int:
        return 8

    def _thumb_x(self, width: int) -> float:
        span = max(1.0, float(width - self._pad() * 2))
        ratio = (self._value - self._from) / (self._to - self._from) if self._to != self._from else 0.0
        return self._pad() + span * max(0.0, min(1.0, ratio))

    def _value_from_x(self, x: float) -> float:
        width = max(int(self.winfo_width()), 40)
        span = max(1.0, float(width - self._pad() * 2))
        ratio = max(0.0, min(1.0, (float(x) - self._pad()) / span))
        return self._snap(self._from + ratio * (self._to - self._from))

    def _apply_value(self, value: float, notify: bool = True) -> None:
        snapped = self._snap(value)
        changed = snapped != self._value
        self._value = snapped
        self._redraw()
        if notify and changed and self._command is not None:
            try:
                self._command(f"{self._value:.1f}")
            except Exception:
                pass

    def _nudge(self, delta: float) -> str:
        self._apply_value(self._value + delta)
        return "break"

    def _on_press(self, event: Any) -> str:
        self.focus_set()
        self._dragging = True
        self._apply_value(self._value_from_x(event.x))
        return "break"

    def _on_drag(self, event: Any) -> str:
        if self._dragging:
            self._apply_value(self._value_from_x(event.x))
        return "break"

    def _on_release(self, event: Any) -> str | None:
        if self._dragging:
            self._dragging = False
            self._apply_value(self._value_from_x(event.x))
        # 不返回 "break"：允许同一控件上 add="+" 的提交绑定（持久化）继续执行。
        return None

    def _render_photo(self, width: int, height: int) -> Any:
        """Pillow 4× 超采样渲染滑块（圆头轨道 + accent 已填充段 + 抗锯齿圆钮），并按状态缓存。"""
        focused = self.focus_get() is self
        line_color, accent, focus_color, bg = COLORS["line"], COLORS["accent"], COLORS["accent_hover"], COLORS["panel"]
        key = (width, height, round(self._value, 2), focused, line_color, accent, focus_color, bg)
        cached = self._scale_photo_cache.get(key)
        if cached is not None:
            return cached
        scale = 4
        img = Image.new("RGB", (max(1, width * scale), max(1, height * scale)), bg)
        draw = ImageDraw.Draw(img)
        y = height / 2.0
        left, right = self._pad(), width - self._pad()

        def bar(x1: float, x2: float, fill: str) -> None:
            if x2 <= x1:
                return
            half = 2.0
            r = min(half * scale, max(0.0, (x2 - x1) * scale / 2.0))
            draw.rounded_rectangle(
                (x1 * scale, (y - half) * scale, x2 * scale - 1, (y + half) * scale - 1),
                radius=r, fill=fill,
            )

        bar(float(left), float(right), line_color)
        thumb_x = self._thumb_x(width)
        if thumb_x > left + 0.5:
            bar(float(left), float(thumb_x), accent)
        cx, cy, radius = thumb_x * scale, y * scale, 6.0 * scale
        draw.ellipse((cx - radius, cy - radius, cx + radius - 1, cy + radius - 1),
                     fill=accent, outline=(focus_color if focused else accent), width=scale)
        down = img.resize((max(1, width), max(1, height)), Image.Resampling.LANCZOS)
        photo = ImageTk.PhotoImage(down, master=self)
        if len(self._scale_photo_cache) >= 64:
            self._scale_photo_cache.clear()
        self._scale_photo_cache[key] = photo
        return photo

    def _redraw(self) -> None:
        if not self.winfo_exists():
            return
        self.delete("all")
        width = int(self.winfo_width())
        height = int(self.winfo_height())
        if width <= 1:
            width = 160
        if height <= 1:
            height = 22
        photo = self._render_photo(width, height)
        self.create_image(0, 0, image=photo, anchor="nw")
        self._scale_image = photo  # 保持当前 PhotoImage 引用


class VobeDashboard:
    """Tkinter 桌面看板，异步线程内运行 aiohttp 服务。"""

    def __init__(self, cfg: dict, logger: logging.Logger, bootstrap_app: Any = None,
                 show_event: Any = None) -> None:
        self.cfg = cfg
        configured_theme = str(cfg.get("theme", "auto")).lower()
        if configured_theme in ("dark", "light"):
            self._theme = configured_theme
        else:
            # 未手动选择过主题：首屏跟随系统偏好；手动切换后由 _apply_theme 写入显式值
            self._theme = detect_system_theme()
        COLORS.update(LIGHT_COLORS if self._theme == "light" else DARK_COLORS)
        self.logger = logger
        self._bootstrap_app = bootstrap_app
        self._show_event = show_event
        self._locale = i18n.resolve_locale(str(cfg.get("locale", "auto")))
        i18n.set_locale(self._locale)
        self._ui_events: queue.Queue[str] = queue.Queue()
        self._log_queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1000)
        self._log_entries: list[dict[str, Any]] = []
        self._modal_windows: list[tk.Toplevel] = []
        self._hotkey_dialog: tk.Toplevel | None = None
        self._tooltip: tk.Toplevel | None = None
        self._tray: Any = None
        self._tray_thread: threading.Thread | None = None
        # 主界面当前是否处于可见状态（供托盘右键菜单在“隐藏主界面/显示主界面”之间切换）
        self._main_window_visible = True
        self._quitting = False
        self._icon_photo: Any = None
        _server = server_of(bootstrap_app)
        if _server is not None:
            _server.log_startup(f"dashboard __init__ dashboard={id(self)} app={id(bootstrap_app)} server={id(_server)}")
        self._server = _server
        self.root = tk.Tk()
        configure_font_tokens(self.root)
        self.root.title(i18n.t("app.window_title"))
        self.root.configure(bg=COLORS["canvas"])
        self.root.geometry("1060x740")
        self.root.minsize(940, 640)
        self._window_target_height: int | None = 740
        self.root.bind("<Configure>", self._on_root_configure, add="+")

        self.status: dict[str, Any] = {}
        self._status_queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=4)
        self._runner: Any = None
        self._site: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event = threading.Event()
        self._qr_matrix: list[list[bool]] = []
        self._qr_redraw_job: str | None = None
        self._qr_last_size: tuple[int, int] = (0, 0)

        self._qr_last_url = ""
        self._shape_photo_cache: dict[tuple, Any] = {}
        self._build_styles()
        self._build_layout()
        # 预渲染自检胶囊，确保启动时若自检抽屉为展开状态，能按完整网格高度一次性撑开窗口。
        try:
            self._render_strip(self._build_diagnostics())
        except Exception:
            pass
        self._apply_window_icon()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.update_idletasks()
        self._window_target_height = self.root.winfo_height()
        # 启动时按配置展开的抽屉：一次性把窗口向下增高，上部面板保持折叠态尺寸。
        init_extra = 0
        if not self._log_collapsed:
            init_extra += int(self._log_body.winfo_reqheight())
        if not self._strip_collapsed:
            init_extra += int(self._strip_body.winfo_reqheight())
        if init_extra > 0:
            self._resize_window_height(self.root.winfo_height() + init_extra)
        if not self._log_collapsed:
            self._pack_drawer_body(self._log_body)
        if not self._strip_collapsed:
            self._pack_drawer_body(self._strip_body)

    def _apply_theme(self, theme: str, persist: bool = True) -> None:
        """切换看板配色，并把选择写回 config.json。"""
        self._theme = "light" if str(theme).lower() == "light" else "dark"
        self.cfg["theme"] = self._theme
        COLORS.update(LIGHT_COLORS if self._theme == "light" else DARK_COLORS)
        self.root.configure(bg=COLORS["canvas"])
        if persist:
            try:
                config.save_config(self.cfg)
            except Exception as exc:
                self.append_log("log.theme.save_failed", detail=str(exc))

    def _refresh_tray_texts(self) -> None:
        """语言切换后刷新 pystray 图标标题与菜单文本（pystray 会缓存菜单）。"""
        tray = getattr(self, "_tray", None)
        if tray is None:
            return
        try:
            tray.title = i18n.t("tray.icon_title")
        except Exception:
            pass
        try:
            tray.update_menu()
        except Exception:
            pass

    def _close_transient_dialogs(self) -> None:
        """重建界面前关闭模态弹窗/提示，避免旧 Toplevel 残留 grab 或焦点。"""
        closed = 0
        for win in list(getattr(self, "_modal_windows", []) or []):
            try:
                win.grab_release()
            except Exception:
                pass
            try:
                win.destroy()
                closed += 1
            except Exception:
                pass
        self._modal_windows = []
        dialog = getattr(self, "_hotkey_dialog", None)
        self._hotkey_dialog = None
        if dialog is not None:
            try:
                dialog.grab_release()
            except Exception:
                pass
            try:
                dialog.destroy()
                closed += 1
            except Exception:
                pass
        try:
            self._hide_tooltip()
        except Exception:
            pass
        if closed:
            self.append_log("log.locale.dialogs_closed")

    def _apply_locale(self, locale: str, persist: bool = True) -> None:
        """切换界面语言：写回配置（本机点击时）并复用主题重建链路。"""
        target = i18n.resolve_locale(locale)
        if target not in i18n.available_locales():
            target = "zh-CN"
        previous = getattr(self, "_locale", "zh-CN")
        self.cfg["locale"] = target
        if persist:
            try:
                config.save_config(self.cfg)
            except Exception as exc:
                self.append_log("log.config.save_failed", detail=str(exc))
        self._locale = target
        i18n.set_locale(target)
        # 本机切换后当前状态快照可能还带着旧语言（服务端下一轮轮询才会返回新值）；
        # 同步更新快照，避免 _rebuild_ui 内的 render_status 把界面又按旧语言切回去。
        if isinstance(getattr(self, "status", None), dict):
            self.status["locale"] = target
        if target == previous:
            # 语言未变化时不重建界面（本机点击仍刷新托盘文案）。
            if persist:
                self._refresh_tray_texts()
            return
        self._close_transient_dialogs()
        if getattr(self, "root", None) is not None and hasattr(self, "_build_layout"):
            self._rebuild_ui()
            self._refresh_tray_texts()
            try:
                self.lang_btn.focus_set()
            except Exception:
                pass

    def toggle_language(self) -> None:
        """顶栏语言按钮：中 / 英直接切换，写回 config.json 并立即重建界面。"""
        next_locale = "en-US" if getattr(self, "_locale", "zh-CN") == "zh-CN" else "zh-CN"
        self._apply_locale(next_locale, persist=True)

    def _rebuild_ui(self) -> None:
        """按当前配色与语言重建原生控件；Tkinter 控件在构造时固化文本/颜色。"""
        prev_log_collapsed = getattr(self, "_log_collapsed", True)
        prev_strip_collapsed = getattr(self, "_strip_collapsed", True)
        self._hide_tooltip()
        self.root.title(i18n.t("app.window_title"))
        for child in list(self.root.winfo_children()):
            child.destroy()

        self._build_styles()
        self._strip_signature = None
        self._qr_last_size = (0, 0)
        self._compact = None
        self._build_layout()
        try:
            width = int(self.root.winfo_width() or 0)
            if width > 200:
                self._apply_compact(width)
        except Exception:
            pass
        self._render_log_history()
        self.render_status()
        if self._qr_matrix:
            self._draw_qrcode()
        try:
            self._render_strip(self._build_diagnostics())
        except Exception:
            pass

        self._log_collapsed = prev_log_collapsed
        self._strip_collapsed = prev_strip_collapsed
        self._update_toggle_arrow(self._log_toggle, self._log_collapsed)
        self._update_toggle_arrow(self._strip_toggle, self._strip_collapsed)
        if not self._log_collapsed:
            self._open_drawer(self._log_body)
        if not self._strip_collapsed:
            self._open_drawer(self._strip_body)

        self._apply_window_icon()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.update_idletasks()
        self._window_target_height = self.root.winfo_height()

    def toggle_theme(self) -> None:
        """顶栏按钮：深色/浅色主题互切并立即重建界面。"""
        self._apply_theme("light" if self._theme == "dark" else "dark")
        self._rebuild_ui()

    def _apply_window_icon(self) -> None:
        """设置窗口/任务栏图标：Windows 用 .ico，macOS/Linux 用 PNG iconphoto。"""
        try:
            if sys.platform.startswith("win"):
                ico = config.ASSET_DIR / "logo.ico"
                if ico.exists():
                    self.root.iconbitmap(default=str(ico))
                return
            png = config.ASSET_DIR / "logo.png"
            if png.exists():
                self._icon_photo = tk.PhotoImage(file=str(png))
                self.root.iconphoto(True, self._icon_photo)
        except Exception as exc:
            self.append_log("log.icon.load_failed", detail=str(exc))

    def _tray_toggle_text(self, item: Any = None) -> str:
        """托盘菜单文本随主界面显隐状态动态变化（右键打开前由 update_menu 刷新）。"""
        return i18n.t("top.hide") if self._main_window_visible else i18n.t("top.show")

    def _tray_toggle_action(self, icon: Any = None, item: Any = None) -> None:
        # 托盘线程只投递事件，真正的 Tk 显示/隐藏动作在主线程执行。
        self._ui_events.put("toggle")

    def _start_tray(self) -> None:
        """启动系统托盘图标：左键/双击切换主界面显隐，右键菜单按状态显示“隐藏/显示主界面”。"""
        if sys.platform == "darwin":
            # pystray 的 macOS 后端要求在主线程运行事件循环，与 Tk mainloop 冲突，
            # 暂不启用托盘：关闭窗口即退出程序，功能不受影响。
            self.append_log("log.tray.macos_disabled")
            return
        try:
            import pystray
            from PIL import Image
        except Exception as exc:
            self.append_log("log.tray.unavailable", detail=str(exc))
            return
        image = None
        for name in ("logo.png", "logo.ico"):
            path = config.ASSET_DIR / name
            try:
                if path.exists():
                    image = Image.open(path).convert("RGBA")
                    break
            except Exception:
                image = None
        if image is None:
            accent = COLORS["accent"].lstrip("#")
            rgba = tuple(int(accent[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
            image = Image.new("RGBA", (64, 64), rgba)  # type: ignore[arg-type]
        try:
            menu = pystray.Menu(
                pystray.MenuItem(
                    self._tray_toggle_text,
                    self._tray_toggle_action,
                    default=True,
                ),
                pystray.MenuItem(lambda item: i18n.t("tray.quit"),
                                 lambda icon, item: self._ui_events.put("quit")),
            )
            icon = pystray.Icon("VOBE", image, i18n.t("tray.icon_title"), menu)
            self._tray = icon
            self._tray_thread = threading.Thread(target=self._run_tray, name="vobe-tray", daemon=True)
            self._tray_thread.start()
        except Exception as exc:
            self._tray = None
            self.append_log("log.tray.init_failed", detail=str(exc))

    def _run_tray(self) -> None:
        try:
            if self._tray is not None:
                self._tray.run()
        except Exception:
            pass

    def _set_main_window_visible(self, visible: bool) -> None:
        """记录显隐状态并刷新托盘菜单文本（仅在状态变化时调用 update_menu）。"""
        visible = bool(visible)
        if self._main_window_visible == visible:
            return
        self._main_window_visible = visible
        tray = self._tray
        if tray is not None:
            try:
                tray.update_menu()
            except Exception:
                pass

    def _refresh_window_visibility(self) -> None:
        """在主线程根据 Tk 窗口实际状态同步显隐标记，兼容标题栏最小化/还原。"""
        try:
            state = self.root.state()
        except Exception:
            return
        self._set_main_window_visible(state not in ("withdrawn", "iconic"))

    def show_window(self) -> None:
        """把主窗口从最小化/托盘状态调回前台。"""
        try:
            self.root.deiconify()
            self.root.state("normal")
            self.root.lift()
            self.root.attributes("-topmost", True)
            self.root.after(200, lambda: self.root.attributes("-topmost", False))
            self.root.focus_force()
        except Exception:
            pass
        self._set_main_window_visible(True)

    def hide_main_window(self) -> None:
        """顶部“隐藏主界面”按钮：存在托盘时收起窗口，无托盘时最小化为图标避免无法找回。"""
        if self._quitting:
            return
        if self._tray is not None:
            try:
                self.root.withdraw()
            except Exception:
                pass
            self._set_main_window_visible(False)
            self.append_log("log.tray.hidden")
            try:
                self._tray.notify(i18n.t("tray.notify.hidden"), "VOBE")
            except Exception:
                pass
            return
        try:
            self.root.iconify()
        except Exception:
            pass
        self._set_main_window_visible(False)
        self.append_log("log.tray.minimized_no_tray")

    def _drain_ui_events(self) -> None:
        """主线程消费托盘菜单事件与后台线程日志（不能跨线程直接操作 Tk）。"""
        if self._quitting:
            return
        try:
            while True:
                message = self._log_queue.get_nowait()
                self._append_log_main(message)
        except queue.Empty:
            pass
        try:
            while True:
                action = self._ui_events.get_nowait()
                if action == "show":
                    self.show_window()
                elif action == "hide":
                    self.hide_main_window()
                elif action == "toggle":
                    try:
                        shown = self.root.state() not in ("withdrawn", "iconic")
                    except Exception:
                        shown = self._main_window_visible
                    if shown:
                        self.hide_main_window()
                    else:
                        self.show_window()
                elif action == "quit":
                    self.quit_app()
                    return
        except queue.Empty:
            pass
        self._refresh_window_visibility()
        self.root.after(150, self._drain_ui_events)

    def _poll_show_event(self) -> None:
        """轮询单实例事件：第二实例启动时通知首实例调出主界面。"""
        if self._quitting:
            return
        try:
            if self._show_event is not None and single_instance.wait_show_event(self._show_event, 0):
                single_instance.reset_show_event(self._show_event)
                self.show_window()
        except Exception:
            pass
        self.root.after(250, self._poll_show_event)

    def _build_styles(self) -> None:
        self.style = ttk.Style(self.root)
        self.style.theme_use("clam")
        self.style.configure("TFrame", background=COLORS["canvas"])
        # 下拉弹层同样走设计 Token，避免深色主题下弹出系统白底列表。
        self.root.option_add("*TCombobox*Listbox.background", COLORS["channel"])
        self.root.option_add("*TCombobox*Listbox.foreground", COLORS["text"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", COLORS["accent_soft"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", COLORS["text"])
        self.root.option_add("*TCombobox*Listbox.font", "TkDefaultFont")
        self.style.configure("Vobe.TCombobox", fieldbackground=COLORS["channel"],
                             background=COLORS["channel"], foreground=COLORS["text"],
                             arrowcolor=COLORS["text_2"], bordercolor=COLORS["line_strong"],
                             lightcolor=COLORS["channel"], darkcolor=COLORS["channel"],
                             selectbackground=COLORS["channel"], selectforeground=COLORS["text"],
                             padding=7)
        self.style.map("Vobe.TCombobox",
                       fieldbackground=[("readonly", COLORS["channel"])],
                       foreground=[("readonly", COLORS["text"])],
                       selectbackground=[("readonly", COLORS["channel"])],
                       selectforeground=[("readonly", COLORS["text"])],
                       bordercolor=[("focus", COLORS["line_strong"])])

    def _build_layout(self) -> None:
        self._build_topbar()

        # 先占用底部日志抽屉（side=bottom），再让中间主体填充剩余空间。
        self._build_log_bar()

        body = tk.Frame(self.root, bg=COLORS["base"], padx=16, pady=12)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=0, minsize=300)
        body.columnconfigure(1, weight=1, minsize=260)
        body.columnconfigure(2, weight=0, minsize=300)
        body.rowconfigure(0, weight=1)
        self._body = body

        self._build_left_card(body)
        self._build_right_panel(body)

    def _build_topbar(self) -> None:
        """顶栏 44px：品牌 + 状态点/文案；右侧版本、平台标签、主题、隐藏主界面。

        原型顶栏沿用窗口底 canvas（不是三栏 panel），底部分隔线 1px line。
        """
        canvas = COLORS["canvas"]
        topbar = tk.Frame(self.root, bg=canvas, height=44)
        topbar.pack(side="top", fill="x")
        topbar.pack_propagate(False)
        tk.Frame(topbar, bg=COLORS["line"], height=1).pack(side="bottom", fill="x")

        brand = tk.Frame(topbar, bg=canvas)
        brand.pack(side="left", padx=16)
        brand_photo = self._brand_photo(24, canvas)
        logo = tk.Label(brand, bg=canvas, image=brand_photo, bd=0, highlightthickness=0)
        logo.image = brand_photo
        logo.pack(side="left", padx=(0, 10))
        tk.Label(brand, text="VOBE", bg=canvas, fg=COLORS["text"],
                 font=(UI_FONT, -15, "bold")).pack(side="left")
        self._svc_dot = self._make_dot(brand, canvas, 8)
        self._svc_dot.pack(side="left", padx=(10, 7))
        self._set_dot(self._svc_dot, COLORS["idle"])
        self.service_label = tk.Label(brand, text=i18n.t("top.status.waiting"), bg=canvas,
                                      fg=COLORS["text_2"], font=FONT_CAPTION)
        self.service_label.pack(side="left")

        meta = tk.Frame(topbar, bg=canvas)
        meta.pack(side="right", padx=16)

        # pack(side="right") 依次从右向左：隐藏主界面、语言、主题、平台标签、版本。
        self.hide_btn = self._ghost_button(
            meta, i18n.t("top.hide"), None, self.hide_main_window,
            fg=COLORS["text_2"], size=14, bg=canvas,
        )
        self.hide_btn.pack(side="right", pady=8)

        lang_key = "top.lang.short.zh" if self._locale == "zh-CN" else "top.lang.short.en"
        self.lang_btn = self._ghost_button(
            meta, i18n.t(lang_key), None, self.toggle_language,
            fg=COLORS["text_2"], size=14, bg=canvas,
        )
        self.lang_btn.pack(side="right", pady=8, padx=(0, 10))
        lang_tip = {"frame": self.lang_btn, "detail": i18n.t("top.lang.tooltip")}
        self.lang_btn.bind("<Enter>", lambda _e, r=lang_tip: self._show_tooltip(r), add="+")
        self.lang_btn.bind("<Leave>", lambda _e: self._hide_tooltip(), add="+")

        theme_icon = "moon" if self._theme == "dark" else "sun"
        self.theme_btn = self._ghost_button(
            meta, "", theme_icon, self.toggle_theme,
            fg=COLORS["text_2"], size=14, bg=canvas,
        )
        self.theme_btn.pack(side="right", pady=8, padx=(0, 10))

        plat_chip = RoundedPanel(meta, bg=canvas, border=COLORS["line"], radius=4)
        plat_chip.pack(side="right", padx=(0, 12))
        self._plat_icon = None  # 原型平台标签为纯文字，不再附加显示器图标
        self.platform_label = tk.Label(plat_chip.content, text="--", bg=canvas,
                                       fg=COLORS["text_2"], font=FONT_CAPTION)
        self.platform_label.pack(side="left", padx=8, pady=2)

        tk.Label(meta, text=APP_VERSION, bg=canvas, fg=COLORS["text_2"],
                 font=FONT_MONO_NUM).pack(side="right", padx=(0, 10))

    def _build_left_card(self, body: tk.Frame) -> None:
        left = Card(body, i18n.t("left.title"), icon="qr-code")
        left.configure(width=300)
        left.grid_propagate(False)
        left.pack_propagate(False)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self._left_card = left

        # 二维码白底容器随左侧卡片剩余空间自适应伸缩，QR 在容器内居中并按整数模块栅格绘制。
        qr_frame = RoundedPanel(left.body, bg=COLORS["qr_paper"], border="", radius=6)
        qr_frame.pack(fill="both", expand=True, pady=(0, 14))
        self.qr_canvas = tk.Canvas(qr_frame.content, width=200, height=200, bg=COLORS["qr_paper"],
                                   highlightthickness=0, bd=0)
        self.qr_canvas.pack(fill="both", expand=True, padx=10, pady=10)
        self.qr_canvas.bind("<Configure>", self._on_qr_configure)

        # 地址行：channel 底 + 1px line 圆角 4px；右侧为次按钮（打开）与图标按钮（复制）。
        url_row = RoundedPanel(left.body, bg=COLORS["channel"], border=COLORS["line"], radius=4)
        url_row.pack(fill="x", pady=(0, 12))
        self._url_icon = self._icon(url_row.content, "link", 14, COLORS["text_2"], COLORS["channel"])
        self._url_icon.pack(side="left", padx=(9, 6), pady=8)
        self.url_label = tk.Label(url_row.content, text="--", bg=COLORS["channel"], fg=COLORS["text"],
                                  font=FONT_MONO_SMALL, anchor="w")
        self.url_label.pack(side="left", fill="x", expand=True)
        self.open_btn = self._button(url_row.content, i18n.t("left.open"), "secondary", command=self.open_url,
                                     bg=COLORS["channel"], padx=8, pady=3)
        self.open_btn.pack(side="right", padx=(4, 6), pady=5)
        self.copy_btn = self._button(url_row.content, "", "secondary", icon="copy",
                                     icon_color=COLORS["text_2"], command=self.copy_url,
                                     bg=COLORS["channel"], padx=6, pady=3)
        self.copy_btn.pack(side="right", pady=5)

        # 配对码框：channel 底，等宽 22px 品牌色读数，主按钮「更换配对码」。
        pair_box = RoundedPanel(left.body, bg=COLORS["channel"], border=COLORS["line"], radius=6)
        pair_box.pack(fill="x", pady=(0, 12))
        tk.Label(pair_box.content, text=i18n.t("left.pair.title"), bg=COLORS["channel"], fg=COLORS["text_2"],
                 font=FONT_CAPTION).pack(pady=(12, 2))
        self.pair_label = tk.Label(pair_box.content, text="------", bg=COLORS["channel"],
                                   fg=COLORS["accent"], font=FONT_MONO_BIG)
        self.pair_label.pack(pady=(0, 8))
        self.rotate_pair_btn = self._button(pair_box.content, i18n.t("left.pair.rotate"), "primary",
                                            command=self.change_pair_code,
                                            bg=COLORS["channel"], padx=14, pady=5,
                                            font=FONT_BODY_STRONG)
        self.rotate_pair_btn.pack(pady=(0, 12))

        # 当前网卡：无底框的纯文本信息行。
        nic_row = tk.Frame(left.body, bg=COLORS["panel"])
        nic_row.pack(fill="x", pady=(0, 12))
        nk = self._icon(nic_row, "wifi", 13, COLORS["text_2"], COLORS["panel"])
        nk.pack(side="left", padx=(2, 6))
        tk.Label(nic_row, text=i18n.t("left.nic"), bg=COLORS["panel"], fg=COLORS["text_2"],
                 font=FONT_CAPTION).pack(side="left", padx=(0, 8))
        self.nic_label = tk.Label(nic_row, text="--", bg=COLORS["panel"],
                                  fg=COLORS["text_2"], font=FONT_MONO_NUM, anchor="w")
        self.nic_label.pack(side="left", fill="x", expand=True)

        # 上行电平：channel 通道条（6px 圆角）+ Canvas 24 段。
        meter = RoundedPanel(left.body, bg=COLORS["channel"], border=COLORS["line"], radius=6)
        meter.pack(fill="x")
        meter_head = tk.Frame(meter.content, bg=COLORS["channel"])
        meter_head.pack(fill="x", padx=12, pady=(10, 8))
        tk.Label(meter_head, text=i18n.t("left.meter"), bg=COLORS["channel"], fg=COLORS["text_2"],
                 font=FONT_CAPTION).pack(side="left")
        self.seg_count_label = tk.Label(meter_head, text=i18n.t("left.frames", frames=0), bg=COLORS["channel"],
                                        fg=COLORS["text_2"], font=FONT_MONO_NUM)
        self.seg_count_label.pack(side="right")
        meter_body = tk.Canvas(meter.content, bg=COLORS["channel"], height=72, highlightthickness=0, bd=0)
        meter_body.pack(fill="x", padx=12, pady=(0, 12))
        self._meter_canvas = meter_body
        self._meter_rects: list[int] = []
        self._meter_level = 0.0
        self._meter_active = False
        meter_body.bind("<Configure>", lambda _event: self._draw_meter_segments())

    def _build_right_panel(self, body: tk.Frame) -> None:
        self._secondary_labels: list[tk.Label] = []
        middle = Card(body, i18n.t("route.title"), icon="link")
        middle.grid(row=0, column=1, sticky="nsew", padx=(0, 12))
        self._middle_card = middle
        config_card = Card(body, i18n.t("config.title"), icon="sliders-horizontal")
        config_card.configure(width=300)
        config_card.grid_propagate(False)
        config_card.pack_propagate(False)
        config_card.grid(row=0, column=2, sticky="nsew")
        self._config_card = config_card

        self.task_head = tk.Label(middle.body, text=i18n.t("route.task.waiting"), bg=COLORS["panel"],
                                  fg=COLORS["text"], font=FONT_TASK, anchor="w")
        self.task_head.pack(fill="x", pady=(0, 12))

        command = RoundedPanel(middle.body, bg=COLORS["channel"], border=COLORS["line"], radius=6)
        command.pack(fill="x", pady=(0, 12))
        tk.Label(command.content, text=i18n.t("route.last.label"), bg=COLORS["channel"], fg=COLORS["text_2"],
                 font=FONT_CAPTION).pack(side="left", padx=12, pady=11)
        self.last_value = tk.Label(command.content, text=i18n.t("route.last.empty"), bg=COLORS["channel"],
                                   fg=COLORS["text_2"], font=FONT_MONO_NUM, anchor="e")
        self.last_value.pack(side="right", padx=12)

        # 输出去向条：单一 channel 通道，内部两段纵向路由（灯条在左、设备名/说明在右）。
        self._route_strip = RoundedPanel(middle.body, bg=COLORS["channel"],
                                         border=COLORS["line"], radius=6)
        self._route_strip.pack(fill="x", pady=(0, 12))
        route_inner = tk.Frame(self._route_strip.content, bg=COLORS["channel"])
        route_inner.pack(fill="x", padx=12, pady=12)
        tk.Label(route_inner, text=i18n.t("route.output.title"), bg=COLORS["channel"],
                 fg=COLORS["text_2"], font=FONT_CAPTION).pack(anchor="w", pady=(0, 10))

        row_out = tk.Frame(route_inner, bg=COLORS["channel"])
        row_out.pack(fill="x", pady=(0, 12))
        self._out_lamp = self._make_lamp(row_out, COLORS["channel"])
        self._out_lamp.pack(side="left", padx=(0, 10))
        out_device = tk.Frame(row_out, bg=COLORS["channel"])
        out_device.pack(side="left", fill="x", expand=True)
        self.output_device_label = tk.Label(out_device, text="—", bg=COLORS["channel"],
                                            fg=COLORS["text"], font=FONT_MONO_NUM, anchor="w")
        self.output_device_label.pack(anchor="w", fill="x")
        self._out_sub = tk.Label(out_device, text=i18n.t("route.out.sub.normal"),
                                 bg=COLORS["channel"], fg=COLORS["text_2"],
                                 font=FONT_CAPTION_SMALL, anchor="w")
        self._out_sub.pack(anchor="w", pady=(2, 0))
        self._out_err = tk.Label(row_out, text="", bg=COLORS["channel"], fg=COLORS["error"],
                                 font=FONT_MONO_SMALL, anchor="e")

        row_in = tk.Frame(route_inner, bg=COLORS["channel"])
        row_in.pack(fill="x")
        self._in_lamp = self._make_lamp(row_in, COLORS["channel"])
        self._in_lamp.pack(side="left", padx=(0, 10))
        in_device = tk.Frame(row_in, bg=COLORS["channel"])
        in_device.pack(side="left", fill="x", expand=True)
        self.input_mic_label = tk.Label(in_device, text="—", bg=COLORS["channel"],
                                        fg=COLORS["text"], font=FONT_MONO_NUM, anchor="w")
        self.input_mic_label.pack(anchor="w", fill="x")
        self._in_sub = tk.Label(in_device, text=i18n.t("route.in.sub.normal"),
                                bg=COLORS["channel"], fg=COLORS["text_2"],
                                font=FONT_CAPTION_SMALL, anchor="w")
        self._in_sub.pack(anchor="w", pady=(2, 0))
        # 驱动部分匹配时在输入段右侧显示 PARTIAL_MATCH（原型 driver-partial 状态）。
        self._in_err = tk.Label(row_in, text="", bg=COLORS["channel"], fg=COLORS["error"],
                                font=FONT_MONO_SMALL, anchor="e")

        self._build_driver_card(middle.body)

        self.sensitivity_label = self._sensitivity_setting(config_card.body)
        self.hotkey_label = self._hotkey_setting(config_card.body)
        self.save_switch = self._save_setting(config_card.body)
        self.device_switch = self._mic_setting(config_card.body)
        # 紧凑宽度下，右侧设置行在“标签 + 控件”超过可用宽度时改为上下堆叠（英文较长时避免截断）。
        self._compact_setting_rows = [
            (self._sensitivity_box.master, self._sensitivity_info, self._sensitivity_box),
            (self.hotkey_label.master, self._hotkey_info, self.hotkey_label),
        ]

    def _meter_photo(self, width: int, height: int, lit: int, active: bool) -> Any:
        count, gap, pad = 24, 3, 1
        bar_width = max(3.0, (width - pad * 2 - gap * (count - 1)) / count)
        line_c, accent, error, bg = COLORS["line"], COLORS["accent"], COLORS["error"], COLORS["channel"]
        key = ("meter", width, height, lit if active else 0, active, line_c, accent, error, bg)

        def paint(draw: Any, scale: int) -> None:
            y1 = pad * scale
            y2 = (height - pad) * scale - 1
            for index in range(count):
                x = pad + index * (bar_width + gap)
                x1 = x * scale
                x2 = (x + bar_width) * scale - 1
                if active and index < lit:
                    fill = error if index >= count - 2 else accent
                else:
                    fill = line_c
                r = max(0.0, min(float(scale), (x2 - x1) / 2.0, (y2 - y1) / 2.0))
                draw.rounded_rectangle((x1, y1, x2, y2), radius=r, fill=fill)
        return self._shape_photo(key, width, height, bg, paint)

    def _draw_meter_segments(self) -> None:
        """Canvas 自绘 24 段上行电平（1px 圆角 + 抗锯齿）：待机 line 灰底，采集中按峰值点亮，末两段超量程 error。"""
        if not hasattr(self, "_meter_canvas"):
            return
        canvas = self._meter_canvas
        canvas.delete("all")
        width = max(int(canvas.winfo_width()), 240)
        height = max(int(canvas.winfo_height()), 72)
        lit = round(self._meter_level * 24) if self._meter_active else 0
        photo = self._meter_photo(width, height, lit, bool(self._meter_active))
        self._meter_item = canvas.create_image(0, 0, anchor="nw", image=photo)
        self._meter_rects = [self._meter_item]

    def _setting_row(self, parent: tk.Frame, first: bool = False) -> tk.Frame:
        """设置行（原型 .setting）：行间 1px line，上下 12px；首行无分隔线。"""
        if not first:
            tk.Frame(parent, bg=COLORS["line"], height=1).pack(fill="x")
        row = tk.Frame(parent, bg=COLORS["panel"])
        row.pack(fill="x")
        holder = tk.Frame(row, bg=COLORS["panel"])
        holder.pack(fill="x", pady=12)
        holder.grid_columnconfigure(0, weight=1)
        return holder

    def _setting_info(self, holder: tk.Frame, title: str,
                      subtitle: str) -> tuple[tk.Frame, tk.Label]:
        info = tk.Frame(holder, bg=COLORS["panel"])
        info.grid(row=0, column=0, sticky="w")
        tk.Label(info, text=title, bg=COLORS["panel"], fg=COLORS["text"],
                 font=FONT_BODY).pack(anchor="w")
        sub = tk.Label(info, text=subtitle, bg=COLORS["panel"], fg=COLORS["text_2"],
                       font=FONT_CAPTION_SMALL)
        sub.pack(anchor="w", pady=(2, 0))
        self._secondary_labels.append(sub)
        return info, sub

    def _sensitivity_setting(self, parent: tk.Frame) -> tk.Label:
        holder = self._setting_row(parent, first=True)
        info, _sub = self._setting_info(holder, i18n.t("config.sensitivity.title"), i18n.t("config.sensitivity.desc"))
        self._sensitivity_info = info
        # 原型控件宽 160：range 滑块占满，右侧等宽品牌色读数宽 34。
        slider_box = tk.Frame(holder, bg=COLORS["panel"], width=160, height=24)
        self._sensitivity_box = slider_box
        slider_box.grid(row=0, column=1, padx=(10, 0), sticky="e")
        slider_box.grid_propagate(False)
        slider_box.pack_propagate(False)
        current = float(self.cfg.get("mouse", {}).get("sensitivity", 1.0) or 1.0)
        value = tk.Label(slider_box, text=f"{current:.1f}×", bg=COLORS["panel"],
                         fg=COLORS["accent"], font=FONT_MONO_NUM, width=4, anchor="e")
        value.pack(side="right")
        self.sensitivity_scale = TokenScale(
            slider_box, from_=0.2, to=3.0, value=current, step=0.1,
            command=self._on_sensitivity_changed)
        self.sensitivity_scale.pack(side="left", fill="x", expand=True, padx=(0, 8), pady=2)
        self.sensitivity_scale.bind("<ButtonRelease-1>", self._commit_sensitivity, add="+")
        self.sensitivity_scale.bind("<KeyRelease>", self._commit_sensitivity, add="+")
        return value

    def _on_sensitivity_changed(self, _value: str) -> None:
        if not hasattr(self, "sensitivity_label"):
            return
        try:
            value = round(float(self.sensitivity_scale.get()), 1)
        except (TypeError, ValueError):
            return
        self.sensitivity_label.configure(text=f"{value:.1f}×")

    def _commit_sensitivity(self, _event: Any = None) -> None:
        try:
            value = round(float(self.sensitivity_scale.get()), 1)
        except (TypeError, ValueError):
            return
        self.cfg.setdefault("mouse", {})["sensitivity"] = value
        try:
            config.save_config(self.cfg)
        except Exception as exc:
            self.append_log("log.sensitivity.save_failed", detail=str(exc))

    def _hotkey_setting(self, parent: tk.Frame) -> tk.Button:
        holder = self._setting_row(parent)
        info, _sub = self._setting_info(holder, i18n.t("config.hotkey.title"), i18n.t("config.hotkey.desc"))
        self._hotkey_info = info
        value = self._button(holder, i18n.t("config.hotkey.disabled"), "ghost", command=self.open_hotkey_dialog,
                             bg=COLORS["panel"], padx=10, pady=4, font=FONT_BODY)
        value.grid(row=0, column=1, padx=(10, 0), sticky="e")
        for widget in (holder, info, *info.winfo_children()):
            widget.configure(cursor="hand2")
            widget.bind("<Button-1>", lambda _e: self.open_hotkey_dialog())
        return value

    def _save_setting(self, parent: tk.Frame) -> dict[str, tk.Frame]:
        holder = self._setting_row(parent)
        info, _sub = self._setting_info(holder, i18n.t("config.save.title"),
                                        i18n.t("config.save.desc.default"))
        self.save_hint = _sub
        action = tk.Frame(holder, bg=COLORS["panel"])
        action.grid(row=0, column=1, padx=(10, 0), sticky="e")
        enabled = bool(self.cfg.get("audio", {}).get("save_enabled", False))
        self.save_switch = self._make_switch(action, enabled, self.toggle_save)
        self.save_switch["frame"].pack(side="right")
        self.clear_save_btn = self._button(action, i18n.t("config.save.clear"), "danger",
                                           command=self.clear_recordings, bg=COLORS["panel"],
                                           padx=8, pady=3, font=FONT_CAPTION)
        if enabled:
            self.clear_save_btn.pack(side="right", padx=(0, 10))
        return self.save_switch

    def _mic_setting(self, parent: tk.Frame) -> dict[str, tk.Frame]:
        holder = self._setting_row(parent)
        self._setting_info(holder, i18n.t("config.mic.title"), i18n.t("config.mic.desc"))
        enabled = bool(self.cfg.get("audio", {}).get("auto_switch_input", False))
        switch = self._make_switch(holder, enabled, self.toggle_default_mic)
        switch["frame"].grid(row=0, column=1, padx=(10, 0), sticky="e")
        return switch

    def toggle_default_mic(self) -> None:
        """切换默认麦克风自动切换；同步服务端内存状态并写回配置。"""
        audio_cfg = self.cfg.setdefault("audio", {})
        target = not bool(audio_cfg.get("auto_switch_input", False))
        audio_cfg["auto_switch_input"] = target
        try:
            config.save_config(self.cfg)
            if self._server is not None and hasattr(self._server, "set_default_input_enabled"):
                self._server.set_default_input_enabled(target)
        except Exception as exc:
            self.append_log("log.mic.auto_save_failed", detail=str(exc))
            return
        self._apply_switch(self.device_switch, target)
        self.append_log("log.mic.auto_on" if target else "log.mic.auto_off")

    @staticmethod
    def _format_audio_routing(routing: dict[str, Any] | None,
                              audio_cfg: dict[str, Any] | None) -> dict[str, Any]:
        """把 /api/local/status 的 audio_routing 转成结构化路由结果（不依赖显示文案判断状态）。"""
        routing = routing or {}
        audio_cfg = audio_cfg or {}
        out_kw = str(routing.get("output_keyword")
                     or audio_cfg.get("output_device_keyword") or "").strip()
        out_dev = str(routing.get("output_device") or "").strip()
        enabled = routing.get("output_enabled", audio_cfg.get("rt_output_enabled", True))
        err = str(routing.get("output_error") or "").strip()
        if err:
            out_code = "error"
            out_base = out_dev or out_kw or i18n.t("route.unconfigured")
            out_display = out_base + i18n.t("route.out.suffix.error")
        elif enabled is False:
            out_code = "disabled"
            out_base = out_kw or out_dev or i18n.t("route.unconfigured")
            out_display = out_base + i18n.t("route.out.suffix.disabled")
        else:
            out_code = "ready"
            out_base = out_dev or out_kw or i18n.t("route.unconfigured")
            out_display = out_base

        in_kw = str(routing.get("input_keyword")
                    or audio_cfg.get("input_device_keyword") or "").strip()
        current_in = str(routing.get("current_input") or "").strip()
        if current_in:
            in_code, in_name = "current", current_in
            in_display = current_in
        elif in_kw:
            in_code, in_name = "configured", in_kw
            in_display = in_kw + i18n.t("route.in.suffix.configured")
        else:
            in_code, in_name = "missing", ""
            in_display = i18n.t("route.in.unknown")
        return {
            "out_code": out_code,
            "out_name": out_base,
            "out_display": out_display,
            "out_keyword": out_kw,
            "out_device": out_dev,
            "out_error": err,
            "in_code": in_code,
            "in_name": in_name,
            "in_display": in_display,
            "in_keyword": in_kw,
        }

    @staticmethod
    def _shorten_device_name(text: str, limit: int = 34) -> str:
        return text if len(text) <= limit else text[:limit - 1] + "…"

    def _apply_save_enabled_ui(self, enabled: bool) -> None:
        """同步“音频本地落盘”设置行的开关、提示与清空按钮可见性。"""
        self._apply_switch(self.save_switch, enabled)
        if enabled:
            save_path = self.cfg.get("audio", {}).get("save_path", "recordings")
            self.save_hint.configure(text=i18n.t("config.save.desc.debug", path=save_path))
            if not self.clear_save_btn.winfo_manager():
                self.clear_save_btn.pack(side="right", padx=(0, 10))
        else:
            self.save_hint.configure(text=i18n.t("config.save.desc.default"))
            self.clear_save_btn.pack_forget()

    def toggle_save(self) -> None:
        """调试开关：热切换音频本地落盘并写入 config.json，不重启服务。"""
        current = bool(self.cfg.get("audio", {}).get("save_enabled", False))
        target = not current
        try:
            if self._server is not None:
                enabled = self._server.set_save_enabled(target)
            else:
                audio_cfg = self.cfg.setdefault("audio", {})
                audio_cfg["save_enabled"] = target
                config.save_config(self.cfg)
                enabled = target
        except Exception as exc:
            self.append_log("log.save.toggle_failed", detail=str(exc))
            return
        self.cfg.setdefault("audio", {})["save_enabled"] = enabled
        self._save_enabled_override = enabled
        if isinstance(self.status, dict):
            audio_status = self.status.setdefault("audio", {})
            if isinstance(audio_status, dict):
                audio_status["save_enabled"] = enabled
        self._apply_save_enabled_ui(enabled)
        if enabled:
            save_path = self.cfg.get("audio", {}).get("save_path", "recordings")
            self.append_log("log.save.debug_on", path=save_path)
        else:
            self.append_log("log.save.disabled")

    @staticmethod
    def _fmt_bytes(size: int) -> str:
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size / 1024 / 1024:.2f} MB"

    def _confirm_dialog(self, title: str, body: str, confirm_text: str | None = None,
                        danger: bool = False, show_cancel: bool = True) -> bool:
        """设计系统 5.9 模态弹窗（320px）：panel 底、strong 描边、正文 text、危险按钮 error 描边。"""
        if confirm_text is None:
            confirm_text = i18n.t("modal.confirm")
        win = tk.Toplevel(self.root)
        win.title(title)
        win.configure(bg=COLORS["panel"], highlightthickness=0, bd=0)
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()
        self._modal_windows.append(win)
        wrap = tk.Frame(win, bg=COLORS["panel"], padx=20, pady=20)
        wrap.pack(fill="both", expand=True)
        tk.Label(wrap, text=title, bg=COLORS["panel"], fg=COLORS["text"],
                 font=FONT_SECTION, anchor="w").pack(anchor="w")
        tk.Label(wrap, text=body, bg=COLORS["panel"], fg=COLORS["text"],
                 font=FONT_BODY, anchor="w", justify="left", wraplength=280).pack(
                     anchor="w", pady=(8, 16))
        result = {"ok": False}

        def accept() -> None:
            result["ok"] = True
            win.destroy()

        self._button(wrap, confirm_text, "danger" if danger else "primary", command=accept,
                     padx=12, pady=5).pack(side="right")
        if show_cancel:
            self._button(wrap, i18n.t("modal.cancel"), "ghost", command=win.destroy, bg=COLORS["panel"],
                         padx=12, pady=5).pack(side="right", padx=(0, 8))
        win.bind("<Escape>", lambda _e: win.destroy())
        win.update_idletasks()
        width = 320
        height = max(win.winfo_reqheight(), 160 if show_cancel else 128)
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - width) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - height) // 2)
        win.geometry(f"{width}x{height}+{x}+{y}")
        try:
            self.root.wait_window(win)
        finally:
            if win in self._modal_windows:
                self._modal_windows.remove(win)
            try:
                win.grab_release()
            except Exception:
                pass
        return result["ok"]

    def _notice_dialog(self, title: str, body: str) -> None:
        """设计系统风格的信息/告警提示弹窗，替代系统原生 messagebox，保持双主题一致。"""
        self._confirm_dialog(title, body, confirm_text=i18n.t("modal.notice.confirm"),
                             danger=False, show_cancel=False)

    def clear_recordings(self) -> None:
        """清空本地落盘目录中的音频文件（二次确认，保留正在写入的当前文件）。"""
        save_path = str(self.cfg.get("audio", {}).get("save_path", "recordings") or "recordings")
        save_dir = Path(config.BASE_DIR) / save_path
        active = ""
        if self._server is not None:
            active = str(getattr(getattr(self._server, "audio", None), "current_file", "") or "")
        pending = list_recording_files(save_dir, keep={active} if active else None)
        total_files = len(pending)
        if active and (save_dir / active).is_file():
            total_files += 1
        if total_files == 0:
            self.append_log("log.save.empty_dir", path=save_path)
            self._notice_dialog(i18n.t("modal.clear.empty_title"),
                                i18n.t("modal.clear.empty_body", path=save_dir))
            return
        total_bytes = 0
        for path in pending:
            try:
                total_bytes += path.stat().st_size
            except OSError:
                pass
        body = i18n.t("modal.clear.body", path=save_path, files=total_files,
                      size=self._fmt_bytes(total_bytes))
        if active:
            body += "\n" + i18n.t("modal.clear.active_note", file=active)
        if not self._confirm_dialog(i18n.t("modal.clear.title"), body,
                                    confirm_text=i18n.t("modal.clear.confirm"), danger=True):
            return
        try:
            if self._server is not None:
                result = self._server.clear_recordings()
            else:
                result = clear_recording_files(save_dir, keep={active} if active else None)
        except Exception as exc:
            self.append_log("log.save.clear_failed", detail=str(exc))
            self._notice_dialog(i18n.t("modal.clear.failed_title"),
                                i18n.t("modal.clear.failed_body", detail=str(exc)))
            return
        deleted = int(result.get("deleted", 0))
        freed = int(result.get("freed", 0))
        failed = list(result.get("failed", []))
        kept = list(result.get("kept", []))
        self.append_log("log.save.cleared", deleted=deleted, freed=self._fmt_bytes(freed),
                        failed=len(failed))
        lines = [i18n.t("modal.clear.done_body", files=deleted,
                        size=self._fmt_bytes(freed), path=save_dir)]
        if kept:
            lines.append(i18n.t("modal.clear.kept", file=kept[0]))
        if failed:
            lines.append(i18n.t("modal.clear.failed_line", files=len(failed),
                                names=", ".join(failed[:3])))
            self._notice_dialog(i18n.t("modal.clear.partial_title"), "\n".join(lines))
        else:
            self._notice_dialog(i18n.t("modal.clear.done_title"), "\n".join(lines))

    _PLATFORM_TAGS = {"windows": "Windows", "macos": "macOS", "linux": "Linux"}

    def _short_platform_text(self) -> str:
        raw = str(self.status.get("platform") or "").strip().lower()
        alias = {"win32": "windows", "darwin": "macos"}
        key = alias.get(raw, raw)
        if key in self._PLATFORM_TAGS:
            return self._PLATFORM_TAGS[key]
        return str(self.status.get("platform_display") or self.status.get("platform") or "unknown")
    _DIAG_PLATFORM_TAGS = {"windows": "Win", "macos": "mac", "linux": "Linux"}

    def _driver_palette(self, state: str) -> tuple[str, str]:
        """驱动状态 → (状态色 Token, 状态标签)；缺失按设计系统归入 warn 告警色。"""
        palette = {
            "ready": (COLORS["ok"], i18n.t("driver.state.ready")),
            "partial": (COLORS["warn"], i18n.t("driver.state.partial")),
            "missing": (COLORS["warn"], i18n.t("driver.state.missing")),
            "unsupported": (COLORS["idle"], i18n.t("driver.state.unsupported")),
        }
        return palette.get(state, palette["missing"])

    def _localized_message(self, payload: dict[str, Any] | None,
                           fallback: str = "") -> str:
        """优先用 message_code + params 按当前语言渲染；旧服务端仅返回 message 时回退。"""
        payload = payload or {}
        code = str(payload.get("message_code") or "")
        params = payload.get("params")
        if code and isinstance(params, dict) and i18n.has_key(code):
            return i18n.render(code, params, self._locale_for_text())
        message = str(payload.get("message") or "")
        return message or fallback

    def _locale_for_text(self) -> str:
        return getattr(self, "_locale", None) or i18n.get_locale()

    def _diag_color(self, state: str) -> str:
        return {
            "ok": COLORS["ok"],
            "warn": COLORS["warn"],
            "error": COLORS["error"],
            "off": COLORS["idle"],
            "info": COLORS["ok"],
        }.get(state, COLORS["idle"])

    def _build_driver_card(self, parent: tk.Frame) -> None:
        """本地驱动条（原型 .channel 三行）：灯条 + 名称/说明 + 右侧动作；异常时展开引导区。"""
        self._driver_data: dict[str, Any] = {}
        strip = RoundedPanel(parent, bg=COLORS["channel"], border=COLORS["line"], radius=6)
        strip.pack(fill="x")
        self._driver_strip = strip
        inner = tk.Frame(strip.content, bg=COLORS["channel"])
        inner.pack(fill="x", padx=12, pady=12)
        head = tk.Frame(inner, bg=COLORS["channel"])
        head.pack(fill="x")
        self.driver_lamp = self._make_lamp(head, COLORS["channel"])
        self.driver_lamp.pack(side="left", padx=(0, 10))
        col = tk.Frame(head, bg=COLORS["channel"])
        self.driver_name_label = tk.Label(col, text="—", bg=COLORS["channel"], fg=COLORS["text"],
                                          font=FONT_BODY_STRONG, anchor="w")
        self.driver_name_label.pack(anchor="w")
        self.driver_sub_label = tk.Label(col, text="", bg=COLORS["channel"], fg=COLORS["text_2"],
                                         font=FONT_CAPTION_SMALL, anchor="w")
        self.driver_sub_label.pack(anchor="w", pady=(2, 0))
        # 先为右侧动作按钮预留宽度，再让名称列填充剩余空间，避免长文案把按钮挤出卡片。
        self.driver_action = tk.Frame(head, bg=COLORS["channel"])
        self.driver_action.pack(side="right")
        col.pack(side="left", fill="x", expand=True)

        # 引导区默认折叠（仅 missing / partial 展开）：分隔线 + 提示 + 下载链接 + 复制命令/卸载命令。
        self.driver_guide = tk.Frame(inner, bg=COLORS["channel"])
        tk.Frame(self.driver_guide, bg=COLORS["line"], height=1).pack(fill="x", pady=(10, 10))
        self.driver_hint_label = tk.Label(self.driver_guide, text="", bg=COLORS["channel"],
                                          fg=COLORS["text_2"], font=FONT_CAPTION,
                                          anchor="w", justify="left", wraplength=280)
        self.driver_hint_label.pack(anchor="w")
        self.driver_link_label = tk.Label(self.driver_guide, text="", bg=COLORS["channel"],
                                          fg=COLORS["accent"], font=FONT_CAPTION,
                                          anchor="w", justify="left", wraplength=280, cursor="hand2")
        # 英文文案更长：按引导区实际宽度动态换行，避免固定 430px 换行后被窄栏裁切丢字。
        def _sync_guide_wrap(event) -> None:
            width = max(160, int(event.width) - 2)
            try:
                self.driver_hint_label.configure(wraplength=width)
                self.driver_link_label.configure(wraplength=width)
            except Exception:
                pass

        inner.bind("<Configure>", _sync_guide_wrap, add="+")
        self.driver_guide_actions = tk.Frame(self.driver_guide, bg=COLORS["channel"])

    # ---- 语音输入热键配置 ----
    MODES = [("hold", "modal.hotkey.mode.hold"), ("toggle", "modal.hotkey.mode.toggle")]
    HOTKEY_NAMES = {
        "ctrl": "Ctrl", "control": "Ctrl", "shift": "Shift", "alt": "Alt", "option": "Option",
        "win": "Win", "cmd": "Cmd", "command": "Cmd", "meta": "Cmd", "super": "Super",
        "enter": "Enter", "return": "Enter", "backspace": "Backspace", "back": "Backspace", "tab": "Tab",
        "escape": "Esc", "esc": "Esc", "space": "Space", "delete": "Delete", "del": "Delete",
        "home": "Home", "end": "End", "left": "Left", "up": "Up", "right": "Right", "down": "Down",
        "capslock": "CapsLock",
    }
    HOTKEY_NAMED_KEYS = {
        "ctrl", "control", "shift", "alt", "option", "win", "cmd", "command", "meta", "super",
        "enter", "return", "backspace", "back", "tab",
        "escape", "esc", "space", "delete", "del", "home", "end", "left", "up", "right", "down",
        "capslock", ";", "=", ",", "-", ".", "/", "`", "[", "\\", "]", "'",
    }
    HOTKEY_NAMED_KEYS.update({f"f{i}" for i in range(1, 13)})

    def _valid_hotkey(self, code: str) -> bool:
        tokens = parse_combo(code)
        if not tokens:
            return False
        for is_right, key in tokens:
            if is_right and key not in (
                "ctrl", "control", "shift", "alt", "option", "win", "cmd", "command", "meta",
            ):
                return False
            if key in self.HOTKEY_NAMED_KEYS:
                continue
            if len(key) == 1 and key.isalnum():
                continue
            return False
        return True

    def _pretty_hotkey(self, code: str) -> str:
        out = []
        for is_right, low in parse_combo(code):
            name = self.HOTKEY_NAMES.get(low)
            if name is None:
                if len(low) == 1:
                    name = low.upper()
                elif low.startswith("f") and low[1:].isdigit():
                    name = "F" + low[1:]
                else:
                    name = low.capitalize()
            if is_right:
                out.append(i18n.t("config.hotkey.right", name=name))
            else:
                out.append(name)
        return "+".join(out) if out else i18n.t("config.hotkey.unbound")

    def _effective_hotkey(self, ime: dict) -> str:
        trigger = str(ime.get("voice_trigger", "off")).lower()
        if trigger in ("off", "none", ""):
            return ""
        hotkey = str(ime.get("voice_hotkey", "") or "").strip()
        if trigger == "wechat" and not hotkey:
            hotkey = default_wechat_hotkey()
        return hotkey

    def _hotkey_log_label(self, code: str) -> str:
        """与界面语言无关的组合键文本（用于结构化日志参数，避免切换语言后残留旧语言词）。"""
        out: list[str] = []
        for is_right, low in parse_combo(code):
            name = self.HOTKEY_NAMES.get(low)
            if name is None:
                if len(low) == 1:
                    name = low.upper()
                elif low.startswith("f") and low[1:].isdigit():
                    name = "F" + low[1:]
                else:
                    name = low.capitalize()
            out.append(("Right " if is_right else "") + name)
        return "+".join(out) if out else str(code)

    def _describe_hotkey(self, ime: dict) -> str:
        hotkey = self._effective_hotkey(ime)
        if not hotkey:
            return i18n.t("config.hotkey.disabled")
        key = ("config.hotkey.toggle"
               if str(ime.get("voice_mode", "hold")).lower() == "toggle"
               else "config.hotkey.hold")
        return i18n.t(key, hotkey=self._pretty_hotkey(hotkey))

    def _style_hotkey_button(self, text: str, enabled: bool) -> None:
        """热键入口按钮四态映射：未启用为禁用观感，已配置为强调描边；逻辑只看结构化 enabled。"""
        button = self.hotkey_label
        disabled = not bool(enabled)
        try:
            text_changed = str(button.cget("text")) != str(text)
        except Exception:
            text_changed = True
        if disabled:
            button.configure(
                text=text,
                fg=COLORS["text_disabled"],
                highlightbackground=COLORS["line"],
                hover_border=COLORS["line_strong"],
                activebackground=COLORS["panel"],
                activeforeground=COLORS["text_2"],
            )
        else:
            button.configure(
                text=text,
                fg=COLORS["accent"],
                highlightbackground=COLORS["accent"],
                hover_border=COLORS["accent_hover"],
                activebackground=COLORS["accent_soft"],
                activeforeground=COLORS["accent"],
            )
        if text_changed:
            self._schedule_restack_setting_rows()

    def open_hotkey_dialog(self) -> None:
        """热键弹窗（原型 modal）：360px、panel 底、分段交互模式、按键捕获组合键。"""
        existing = getattr(self, "_hotkey_dialog", None)
        if existing is not None:
            try:
                if existing.winfo_exists():
                    existing.deiconify()
                    existing.lift()
                    existing.focus_set()
                    return
            except Exception:
                pass
        # 弹窗出现前先清掉触发按钮的按压/悬停/焦点高亮，避免主窗口按钮一直亮着。
        try:
            self.hotkey_label.clear_interaction_state()
        except Exception:
            pass
        ime = self.cfg.setdefault("ime", {"voice_trigger": "off", "voice_mode": "hold", "voice_hotkey": ""})
        win = tk.Toplevel(self.root)
        self._hotkey_dialog = win
        win.title(i18n.t("modal.hotkey.title"))
        win.configure(bg=COLORS["panel"], highlightthickness=0, bd=0)
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()

        wrap = tk.Frame(win, bg=COLORS["panel"], padx=20, pady=20)
        wrap.pack(fill="both", expand=True)
        tk.Label(wrap, text=i18n.t("modal.hotkey.title"), bg=COLORS["panel"], fg=COLORS["text"],
                 font=FONT_SECTION).pack(anchor="w")

        valid_modes = {code for code, _key in self.MODES}
        mode_var = tk.StringVar(value=(
            str(ime.get("voice_mode", "hold")).lower()
            if str(ime.get("voice_mode", "hold")).lower() in valid_modes else "hold"
        ))

        tk.Label(wrap, text=i18n.t("modal.hotkey.mode.title"), bg=COLORS["panel"], fg=COLORS["text_2"],
                 font=FONT_CAPTION).pack(anchor="w", pady=(14, 6))
        seg = tk.Frame(wrap, bg=COLORS["panel"])
        seg.pack(fill="x")
        seg.columnconfigure((0, 1), weight=1, uniform="mode")
        mode_buttons: dict[str, tk.Button] = {}

        def paint_mode() -> None:
            for code, _key in self.MODES:
                btn = mode_buttons[code]
                active = mode_var.get() == code
                if active:
                    # 选中态在悬停/聚焦/按压时也保持 accent_soft 底 + accent 文字，避免被 ghost 默认悬停配色覆盖成白字。
                    btn.configure(
                        bg=COLORS["accent_soft"], fg=COLORS["accent"],
                        highlightbackground=COLORS["accent"],
                        hover_border=COLORS["accent_hover"],
                        activebackground=COLORS["accent_soft"],
                        activeforeground=COLORS["accent"],
                    )
                else:
                    btn.configure(
                        bg=COLORS["channel"], fg=COLORS["text_2"],
                        highlightbackground=COLORS["line"],
                        hover_border=COLORS["accent"],
                        activebackground=COLORS["channel"],
                        activeforeground=COLORS["text"],
                    )

        def pick_mode(code: str) -> None:
            mode_var.set(code)
            paint_mode()

        for idx, (code, key) in enumerate(self.MODES):
            btn = self._button(seg, i18n.t(key), "ghost", command=lambda c=code: pick_mode(c),
                               bg=COLORS["channel"], padx=10, pady=6, font=FONT_CAPTION)
            btn.grid(row=0, column=idx, sticky="ew", padx=(0, 8) if idx == 0 else 0)
            mode_buttons[code] = btn
        paint_mode()

        tk.Label(wrap, text=i18n.t("modal.hotkey.combo.title"), bg=COLORS["panel"], fg=COLORS["text_2"],
                 font=FONT_CAPTION).pack(anchor="w", pady=(12, 6))
        initial_code = str(ime.get("voice_hotkey", "") or "").strip().lower()
        if not initial_code:
            initial_code = self._effective_hotkey(ime)
        code_state = {"code": initial_code}

        def pretty_display(code: str) -> str:
            if not code:
                return ""
            return " + ".join(self._pretty_hotkey(code).split("+"))

        hotkey_input = CanvasHotkeyInput(
            wrap, text=pretty_display(code_state["code"]),
            placeholder=i18n.t("modal.hotkey.placeholder"))
        hotkey_input.pack(fill="x")

        tk.Label(wrap, text=i18n.t("modal.hotkey.note"),
                 bg=COLORS["panel"], fg=COLORS["text_2"], font=FONT_CAPTION_SMALL,
                 wraplength=320, justify="left").pack(anchor="w", pady=(8, 0))
        error_label = tk.Label(wrap, text="", bg=COLORS["panel"], fg=COLORS["error"],
                               font=FONT_CAPTION_SMALL, anchor="w")
        error_label.pack(anchor="w", pady=(4, 0))

        # ---- 组合键按键捕获（事件 token → 平台组合键写法）----
        pressed_mods: list[str] = []
        modifier_tokens = {
            "control_l": "ctrl", "control_r": "right+ctrl",
            "shift_l": "shift", "shift_r": "right+shift",
            "alt_l": "alt", "alt_r": "right+alt",
            "option_l": "option", "option_r": "right+option",
            "win_l": "win", "win_r": "right+win",
            "super_l": "super", "super_r": "right+super",
            "meta_l": "cmd", "meta_r": "right+cmd",
        }
        keysym_tokens = {
            "return": "enter", "enter": "enter", "escape": "esc", "backspace": "backspace",
            "tab": "tab", "space": "space", "delete": "delete", "home": "home", "end": "end",
            "left": "left", "up": "up", "right": "right", "down": "down", "capslock": "capslock",
            "exclam": "1", "at": "2", "numbersign": "3", "dollar": "4", "percent": "5",
            "asciicircum": "6", "ampersand": "7", "asterisk": "8", "parenleft": "9",
            "parenright": "0", "underscore": "-", "plus": "=", "braceleft": "[",
            "braceright": "]", "bar": "\\", "colon": ";", "quotedbl": "'",
            "less": ",", "greater": ".", "question": "/", "asciitilde": "`",
            "semicolon": ";", "comma": ",", "period": ".", "minus": "-", "slash": "/",
            "equal": "=", "bracketleft": "[", "bracketright": "]", "backslash": "\\",
            "quote": "'", "grave": "`",
        }

        def on_press(event: Any) -> str:
            ks = str(event.keysym).lower()
            if ks in modifier_tokens:
                token = modifier_tokens[ks]
                if token not in pressed_mods:
                    pressed_mods.append(token)
                return "break"
            if len(ks) > 1 and ks.startswith("f") and ks[1:].isdigit():
                key = ks
            elif ks in keysym_tokens:
                key = keysym_tokens[ks]
            elif len(ks) == 1 and ks.isalnum():
                key = ks
            else:
                return "break"
            combo = "+".join([*pressed_mods, key])
            if self._valid_hotkey(combo):
                code_state["code"] = combo
                hotkey_input.set_text(pretty_display(combo))
                error_label.configure(text="")
            else:
                error_label.configure(text=i18n.t("modal.hotkey.error.invalid"))
            return "break"

        def on_release(event: Any) -> str:
            ks = str(event.keysym).lower()
            token = modifier_tokens.get(ks)
            if token and token in pressed_mods:
                pressed_mods.remove(token)
            return "break"

        hotkey_input.bind("<KeyPress>", on_press)
        hotkey_input.bind("<KeyRelease>", on_release)
        hotkey_input.bind("<FocusIn>", lambda _e: error_label.configure(
            text="" if code_state["code"] else i18n.t("modal.hotkey.focus_hint")), add="+")

        btns = tk.Frame(wrap, bg=COLORS["panel"])
        btns.pack(fill="x", pady=(16, 0))

        def save():
            mode = mode_var.get() if mode_var.get() in valid_modes else "hold"
            raw = code_state["code"].strip().lower().replace(" ", "")
            if raw and not self._valid_hotkey(raw):
                error_label.configure(text=i18n.t("modal.hotkey.error.syntax"))
                return
            ime["voice_trigger"] = "custom" if raw else "off"
            ime["voice_mode"] = mode
            ime["voice_hotkey"] = raw
            try:
                config.save_config(self.cfg)
            except Exception as exc:
                self.append_log("log.config.save_failed", detail=str(exc))
            display = self._describe_hotkey(ime)
            if not raw:
                log_code, log_params = "log.hotkey.cleared", {}
            else:
                log_code = ("log.hotkey.updated.toggle" if mode == "toggle"
                            else "log.hotkey.updated.hold")
                log_params = {"hotkey": self._hotkey_log_label(raw)}
            # 日志参数使用与语言无关的 ASCII 键名，切换语言后历史日志可无残留地重绘。
            self.append_log(log_code, **log_params)
            i18n.log_event(self.logger, "info", log_code, log_params)
            self._style_hotkey_button(display, bool(raw))
            close_dialog()

        def cancel():
            close_dialog()

        def close_dialog() -> None:
            if getattr(self, "_hotkey_dialog", None) is win:
                self._hotkey_dialog = None
            try:
                win.grab_release()
            except Exception:
                pass
            try:
                win.destroy()
            except Exception:
                return
            # 焦点归还主窗口时不要把触发按钮重新置为焦点/悬停高亮。
            try:
                self.hotkey_label.clear_interaction_state()
                self.root.focus_set()
            except Exception:
                pass

        self._button(btns, i18n.t("modal.hotkey.save"), "primary", command=save, bg=COLORS["channel"],
                     padx=14, pady=5, font=FONT_BODY_STRONG).pack(side="right")
        self._button(btns, i18n.t("modal.cancel"), "ghost", command=cancel, bg=COLORS["panel"],
                     padx=12, pady=5, font=FONT_BODY).pack(side="right", padx=(0, 8))
        win.bind("<Escape>", lambda _e: cancel())
        win.protocol("WM_DELETE_WINDOW", cancel)

        win.update_idletasks()
        width = 360
        height = max(win.winfo_reqheight(), 300)
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - width) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - height) // 2)
        win.geometry(f"{width}x{height}+{x}+{y}")
        # 模态弹窗必须主动接管键盘焦点：触发按钮退出聚焦态，Esc/Tab/Enter 才能作用于弹窗。
        win.deiconify()
        win.lift()
        win.focus_set()
        win.after_idle(lambda w=win: w.focus_set() if w.winfo_exists() else None)

    def _build_log_bar(self) -> None:
        """底部双抽屉：诊断日志与链路自检两张 panel 卡片，各自独立向下展开。"""
        dash = self.cfg.get("dashboard", {}) or {}
        self._log_collapsed = bool(dash.get("log_collapsed", True))
        self._strip_collapsed = bool(dash.get("selfcheck_collapsed", True))
        self._pill_cache: dict[str, dict[str, Any]] = {}
        self._tooltip: tk.Toplevel | None = None

        footer = tk.Frame(self.root, bg=COLORS["canvas"])
        footer.pack(side="bottom", fill="x", padx=16, pady=(0, 12))
        self._footer = footer

        # ---- 诊断日志卡片 ----
        log_card = RoundedPanel(footer, bg=COLORS["panel"], border=COLORS["line"], radius=6)
        log_card.pack(fill="x")
        self._log_toggle = self._make_drawer_toggle(
            log_card.content, "scroll-text", i18n.t("drawer.log.title"), self._log_collapsed,
            self._toggle_log_drawer, show_counts=False, kind="log")
        self._log_body = tk.Frame(log_card.content, bg=COLORS["panel"])
        tk.Frame(self._log_body, bg=COLORS["line"], height=1).pack(fill="x")
        log_content = tk.Frame(self._log_body, bg=COLORS["panel"])
        log_content.pack(fill="x", padx=16, pady=(12, 12))
        console = RoundedPanel(log_content, bg=COLORS["log_bg"], border="", radius=4)
        console.pack(fill="x")
        self.log_text = tk.Text(console.content, bg=COLORS["log_bg"], fg=COLORS["text_2"],
                                font=(MONO_FONT, -12), relief="flat", bd=0, wrap="word",
                                height=7, padx=12, pady=10, highlightthickness=0,
                                insertbackground=COLORS["text"])
        self.log_text.pack(fill="x")
        self.log_text.configure(state="disabled")
        # 提示信息固定在展开页左下角（原右侧重复提示已移除）。
        self._log_hint = tk.Label(
            log_content, text=i18n.t("drawer.log.filter_hint"), bg=COLORS["panel"],
            fg=COLORS["text_2"], font=FONT_CAPTION_SMALL, anchor="w")
        self._log_hint.pack(fill="x", pady=(8, 0))

        # ---- 链路自检卡片 ----
        strip_card = RoundedPanel(footer, bg=COLORS["panel"], border=COLORS["line"], radius=6)
        strip_card.pack(fill="x", pady=(8, 0))
        self._strip_toggle = self._make_drawer_toggle(
            strip_card.content, "list-checks", i18n.t("drawer.strip.title"), self._strip_collapsed,
            self._toggle_selfcheck_drawer, kind="selfcheck")
        self._sum_error = self._strip_toggle["sum_error"]
        self._sum_warn = self._strip_toggle["sum_warn"]
        self._sum_ok = self._strip_toggle["sum_ok"]
        self._strip_body = tk.Frame(strip_card.content, bg=COLORS["panel"])
        tk.Frame(self._strip_body, bg=COLORS["line"], height=1).pack(fill="x")
        self._strip_grid = tk.Frame(self._strip_body, bg=COLORS["panel"])
        self._strip_grid.pack(fill="x", padx=16, pady=12)

    def _make_drawer_toggle(self, card: tk.Frame, icon_key: str, title: str,
                            collapsed: bool, command: Any,
                            show_counts: bool = True, kind: str = "selfcheck") -> dict[str, Any]:
        """抽屉标题栏（原型 .drawer-bar）：高 38px，图标 + 标题 + 展开提示 + 可选右侧三色计数。"""
        bar = tk.Frame(card, bg=COLORS["panel"], height=38, cursor="hand2")
        bar.pack(fill="x")
        bar.pack_propagate(False)
        left = tk.Frame(bar, bg=COLORS["panel"])
        left.pack(side="left", padx=12)
        icon = self._icon(left, icon_key, 14, COLORS["text_2"], COLORS["panel"])
        icon.pack(side="left")
        label = tk.Label(left, text=title, bg=COLORS["panel"], fg=COLORS["text"],
                         font=FONT_BODY)
        label.pack(side="left", padx=(8, 0))
        if kind == "log":
            hint_text = i18n.t("drawer.log.collapsed") if collapsed else i18n.t("drawer.log.active")
        else:
            hint_text = i18n.t("drawer.strip.hint")
        hint = tk.Label(left, text=hint_text,
                        bg=COLORS["panel"], fg=COLORS["text_2"], font=FONT_CAPTION)
        hint.pack(side="left", padx=(10, 0))
        clickables = [bar, left, icon, label, hint]
        sum_error = sum_warn = sum_ok = None
        if show_counts:
            counts = tk.Frame(bar, bg=COLORS["panel"])
            counts.pack(side="right", padx=12)
            sum_error = tk.Label(counts, text=i18n.t("drawer.count.error", count=0),
                                 bg=COLORS["panel"], fg=COLORS["error"], font=FONT_MONO_SMALL)
            sum_error.pack(side="right", padx=(12, 0))
            sum_warn = tk.Label(counts, text=i18n.t("drawer.count.warn", count=0),
                                bg=COLORS["panel"], fg=COLORS["warn"], font=FONT_MONO_SMALL)
            sum_warn.pack(side="right", padx=(12, 0))
            sum_ok = tk.Label(counts, text=i18n.t("drawer.count.ok", count=0),
                              bg=COLORS["panel"], fg=COLORS["ok"], font=FONT_MONO_SMALL)
            sum_ok.pack(side="right")
            clickables.extend([counts, sum_error, sum_warn, sum_ok])
        for widget in clickables:
            try:
                widget.configure(cursor="hand2")
            except Exception:
                pass
            widget.bind("<Button-1>", lambda _e, cmd=command: cmd())
        return {"frame": bar, "icon": icon, "title": label, "hint": hint, "kind": kind,
                "sum_ok": sum_ok, "sum_warn": sum_warn, "sum_error": sum_error}

    def _update_toggle_arrow(self, toggle: dict[str, Any], collapsed: bool) -> None:
        """更新抽屉标题栏的展开提示文案（原型以文案替代箭头暗示展开状态）。"""
        hint = toggle.get("hint")
        if hint is not None:
            if toggle.get("kind") == "log":
                text = i18n.t("drawer.log.collapsed") if collapsed else i18n.t("drawer.log.active")
            else:
                text = i18n.t("drawer.strip.hint")
            hint.configure(text=text)

    def _pack_drawer_body(self, body: tk.Frame) -> None:
        """按固定顺序放置抽屉主体：诊断日志始终在链路自检上方。"""
        if body is self._log_body and self._strip_body.winfo_manager():
            body.pack(fill="x", expand=False, before=self._strip_body)
        else:
            body.pack(fill="x", expand=False)

    def _on_root_configure(self, event: Any) -> None:
        """记录窗口实际高度；宽度低于 1000 时进入紧凑布局（侧栏 264、隐藏次要说明）。"""
        try:
            if event.widget is self.root:
                if self.root.state() == "normal":
                    self._window_target_height = int(event.height)
                if int(event.width) > 200:
                    self._apply_compact(int(event.width))
        except Exception:
            pass

    def _schedule_restack_setting_rows(self) -> None:
        root = getattr(self, "root", None)
        if root is None or getattr(self, "_restack_pending", False):
            return
        self._restack_pending = True

        def run() -> None:
            self._restack_pending = False
            self._restack_setting_rows()

        try:
            root.after_idle(run)
        except Exception:
            self._restack_pending = False

    def _restack_setting_rows(self) -> None:
        """紧凑宽度下把超宽的“标签 + 控件”设置行改为上下两行，避免文本被裁切。"""
        rows = getattr(self, "_compact_setting_rows", None) or []
        compact = bool(getattr(self, "_compact", False))
        # 紧凑侧栏固定 264px，卡片内边距 16px×2 → 设置行可用宽度 232px。
        # 不依赖尚未稳定的 winfo_width，避免首帧布局回调过早执行导致误判。
        available = 232
        for holder, info, control in rows:
            try:
                if not holder.winfo_exists() or not info.winfo_exists() or not control.winfo_exists():
                    continue
                stack = False
                if compact:
                    required = info.winfo_reqwidth() + control.winfo_reqwidth() + 10
                    stack = required > available
                if stack:
                    control.grid_configure(row=1, column=0, sticky="e", padx=0, pady=(6, 0))
                else:
                    control.grid_configure(row=0, column=1, sticky="e", padx=(10, 0), pady=0)
            except Exception:
                continue

    def _apply_compact(self, width: int) -> None:
        """响应式紧凑布局：940–999px 时左右栏收窄到 264，次要说明文字隐藏。"""
        compact = width < 1000
        if compact == getattr(self, "_compact", None):
            if compact:
                self._schedule_restack_setting_rows()
            return
        self._compact = compact
        side = 264 if compact else 300
        for card, col in ((getattr(self, "_left_card", None), 0),
                          (getattr(self, "_config_card", None), 2)):
            if card is None:
                continue
            card.configure(width=side)
            if hasattr(self, "_body"):
                self._body.columnconfigure(col, minsize=side)
        # 紧凑时滑块收窄到 150px，中文标题仍可与控件同行；英文标题过长则改由堆叠处理。
        slider_box = getattr(self, "_sensitivity_box", None)
        if slider_box is not None:
            try:
                slider_box.configure(width=150 if compact else 160)
            except Exception:
                pass
        for label in list(getattr(self, "_secondary_labels", []) or []):
            if label is getattr(self, "save_hint", None):
                continue
            if compact:
                label.pack_forget()
            elif not label.winfo_manager():
                label.pack(anchor="w", pady=(2, 0))
        middle_subs = [getattr(self, "_out_sub", None), getattr(self, "_in_sub", None),
                       getattr(self, "driver_sub_label", None)]
        for label in middle_subs:
            if label is None:
                continue
            if compact:
                label.pack_forget()
            elif not label.winfo_manager():
                label.pack(anchor="w", pady=(2, 0))
        if hasattr(self, "_strip_grid") and getattr(self, "_pill_cache", None):
            self._strip_signature = None
            try:
                self._render_strip(self._build_diagnostics())
            except Exception:
                pass
        self._schedule_restack_setting_rows()

    def _current_window_height(self) -> int:
        """返回当前（含尚未被事件循环处理的几何调整）的窗口高度。"""
        target = getattr(self, "_window_target_height", None)
        if target and int(target) > 0:
            return int(target)
        return int(self.root.winfo_height())

    def _resize_window_height(self, new_height: int) -> None:
        """一次设置窗口尺寸（保持宽度与位置，底部超出屏幕时上移），避免多次调整引起闪烁。"""
        try:
            if self.root.state() != "normal":
                return
        except Exception:
            pass
        try:
            min_h = int(self.root.minsize()[1])
            new_height = max(int(new_height), min_h)
            w = self.root.winfo_width()
            x = self.root.winfo_x()
            y = self.root.winfo_y()
            screen_h = self.root.winfo_screenheight()
            bottom_margin = 48  # 给任务栏留出空间
            if y + new_height > screen_h - bottom_margin:
                y = max(0, screen_h - bottom_margin - new_height)
            self._window_target_height = new_height
            if new_height == self.root.winfo_height() and y == self.root.winfo_y():
                return
            self.root.geometry(f"{w}x{new_height}+{x}+{y}")
        except Exception as exc:
            self.append_log("log.window.resize_failed", detail=str(exc))

    def _open_drawer(self, body: tk.Frame) -> None:
        """向下展开一个抽屉：先算好所需高度并一次性调整窗口，中间不强制刷新布局，避免两帧闪烁。"""
        if body.winfo_manager():
            return
        extra = int(body.winfo_reqheight())
        target_h = self._current_window_height() + max(extra, 1)
        # 先把窗口增高到目标值，再挂入主体；两者在同一个事件回调内完成，Tk 只在空闲时绘制一次最终画面。
        self._resize_window_height(target_h)
        self._pack_drawer_body(body)

    def _close_drawer(self, body: tk.Frame) -> None:
        """收起一个抽屉：窗口同步缩回同等高度，中间不强制刷新布局。"""
        if not body.winfo_manager():
            return
        delta = int(body.winfo_height()) or int(body.winfo_reqheight())
        body.pack_forget()
        self._resize_window_height(self._current_window_height() - delta)

    def _save_drawer_state(self, key: str, collapsed: bool) -> None:
        try:
            self.cfg.setdefault("dashboard", {})[key] = collapsed
            config.save_config(self.cfg)
        except Exception as exc:
            self.append_log("log.drawer.save_failed", detail=str(exc))

    def _toggle_log_drawer(self) -> None:
        """展开 / 收起诊断日志抽屉（窗口向下伸缩，上部面板不变）。"""
        self._log_collapsed = not self._log_collapsed
        if self._log_collapsed:
            self._close_drawer(self._log_body)
        else:
            self._open_drawer(self._log_body)
        self._update_toggle_arrow(self._log_toggle, self._log_collapsed)
        self._save_drawer_state("log_collapsed", self._log_collapsed)

    def _toggle_selfcheck_drawer(self) -> None:
        """展开 / 收起链路自检抽屉（窗口向下伸缩，上部面板不变）。"""
        self._strip_collapsed = not self._strip_collapsed
        if self._strip_collapsed:
            self._close_drawer(self._strip_body)
        else:
            self._open_drawer(self._strip_body)
        self._update_toggle_arrow(self._strip_toggle, self._strip_collapsed)
        self._save_drawer_state("selfcheck_collapsed", self._strip_collapsed)

    def start_server(self) -> None:
        self.append_log("log.dashboard.debug", detail=f"start_server id={id(self)} loop={self._loop}")
        self._server_thread = threading.Thread(target=self._server_thread, daemon=True, name="vobe-server")
        self._server_thread.start()
        self.append_log("log.dashboard.debug",
                        detail=f"server thread alive={self._server_thread.is_alive()}")

    def _server_thread(self) -> None:
        import traceback

        app = None
        try:
            self.append_log("log.dashboard.debug", detail="_server_thread enter")
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            app = self._bootstrap_app if self._bootstrap_app is not None else create_app(self.cfg, self.logger)
            server = server_of(app)
            if server is not None:
                server.log_startup(f"_server_thread dashboard={id(self)} app={id(app)} server={id(server)}")
            self.append_log("log.dashboard.debug", detail=f"create_app server={server is not None}")
            if server is not None:
                self.append_log("log.config.cert_dir", path=str(config.CERT_DIR))
                self.append_log("log.dashboard.debug", detail=f"server={id(server)}")
                pre = server.ensure_cert_pair()
                self.append_log("log.dashboard.debug", detail=f"cert pre={pre[0] if pre else None}")
                self.append_log("log.dashboard.debug", detail=f"cert debug={server._cert_debug}")
            server_ref = server_of(app)
            if server_ref is not None:
                server_ref.log_startup("_server_thread ready")
            self._loop.run_until_complete(self._start_app(app))
            self._loop.run_until_complete(self._collect_status_loop())
        except Exception as exc:
            detail = traceback.format_exc()
            server = server_of(app) if app is not None else None
            if server is not None:
                server.set_startup_error(detail)
            self.append_log("log.server.thread_error", detail=str(exc))
            i18n.log_event(self.logger, "error", "log.server.thread_error",
                           {"detail": str(exc)}, exc_info=True)

    async def _start_app(self, app: Any) -> None:
        from aiohttp import web

        server = server_of(app)
        if server is not None:
            server.log_startup(f"_start_app dashboard={id(self)} app={id(app)} server={id(server)}")
            server.log_startup("_start_app enter")
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        if server is not None:
            server.expose_runtime(self._runner, None)
            server.log_startup("runner.setup done")
        ssl_ctx = None
        if server is not None:
            ssl_ctx = bind_tls(server)
            cert_path = str(config.cert_paths()[0])
            self.append_log("log.server.cert_path", path=cert_path)
            if ssl_ctx is not None:
                self.append_log("log.server.cert_ready", path=cert_path)
                self.append_log("log.server.tls_bound", path=cert_path)
            else:
                server.log_startup("cert empty, fallback HTTP")
                self.append_log("log.server.cert_missing",
                                detail=str(server._cert_error or i18n.t("common.unknown_reason")))
        scheme = "https" if ssl_ctx is not None else "http"
        if server is not None:
            server.log_startup(f"TCPSite started scheme={scheme}")
        self._site = web.TCPSite(
            self._runner, self.cfg["host"], self.cfg["port"], ssl_context=ssl_ctx
        )
        await self._site.start()
        if server is not None:
            server.expose_runtime(self._runner, self._site)
            server.log_startup("TCPSite started")
        self.append_log("log.server.ready", url=f"{scheme}://127.0.0.1:{self.cfg['port']}")

    async def _collect_status_loop(self) -> None:
        last_error: Exception | None = None
        async with ClientSession() as session:
            while not self._stop_event.is_set():
                data: dict[str, Any] = {}
                last_error = None
                for scheme in ("http", "https"):
                    url = f"{scheme}://127.0.0.1:{self.cfg['port']}/api/local/status"
                    try:
                        async with session.get(url, timeout=3, ssl=False) as resp:
                            data = await resp.json()
                        break
                    except Exception as exc:
                        last_error = exc
                if data:
                    if not self._status_queue.full():
                        self._status_queue.put_nowait(data)
                    cert_error = data.get("cert_error")
                    if cert_error:
                        self.append_log("log.cert.failed", detail=str(cert_error))
                elif last_error is not None:
                    self.append_log("log.status.collect_failed", detail=str(last_error))
                    i18n.log_event(self.logger, "warning", "log.status.collect_failed",
                                   {"detail": str(last_error)})
                await asyncio.sleep(1.2)

    def poll_status(self) -> None:
        try:
            while True:
                self.status = self._status_queue.get_nowait()
        except queue.Empty:
            pass
        try:
            self.render_status()
        except Exception as exc:
            # 渲染异常不能中断轮询，否则配对码轮换后二维码/界面会停在旧快照。
            i18n.log_event(self.logger, "error", "log.status.render_failed",
                           {"detail": str(exc)}, exc_info=True)
            err_text = str(exc)
            if getattr(self, "_last_render_error", "") != err_text:
                self._last_render_error = err_text
                self.append_log("log.status.render_failed", detail=str(exc))
        else:
            self._last_render_error = ""
        finally:
            self.root.after(1200, self.poll_status)

    def render_status(self) -> None:
        if not self.status:
            self.append_log("log.status.waiting")
            return
        # 外部（手机端）切换语言后，桌面端跟随并重建；写回配置已在服务端完成。
        remote_locale = str(self.status.get("locale") or "").strip()
        if (remote_locale and remote_locale in i18n.available_locales()
                and remote_locale != self._locale):
            self._apply_locale(remote_locale, persist=False)
            return
        ip = self.status.get("lan_ip", "127.0.0.1")
        port = self.status.get("port", self.cfg["port"])
        scheme = "https" if self.status.get("https_enabled", True) else "http"
        url = f"{scheme}://{ip}:{port}"
        self._current_url = url
        self.url_label.configure(text=self._shorten_device_name(url, 25))
        pair_code = str(self.status.get("pair_code", "------"))
        override = getattr(self, "_pair_code_override", None)
        if override:
            # 刚点击“更换配对码”时，避免队列里迟到的旧状态快照把看板短暂刷回旧码。
            if pair_code == override:
                self._pair_code_override = None
            else:
                pair_code = override
        self.pair_label.configure(text=self._format_pair_code(pair_code))
        self.platform_label.configure(text=self._short_platform_text())
        self.nic_label.configure(text=ip)
        qr_url = f"{url}?code={pair_code}" if pair_code and pair_code != "------" else url
        self._render_qrcode(qr_url)

        connected = int(self.status.get("connected", 0)) > 0
        stats = self.status.get("audio", {}).get("stats", {}) or {}
        frames = int(stats.get("frames", 0))
        uplink = self.status.get("audio_uplink", {}) or {}
        audio = self.status.get("audio", {}) or {}
        rt = audio.get("rt_output", {}) or {}
        routing = self.status.get("audio_routing", {}) or {}
        level = audio.get("level", {}) or {}
        peak = float(level.get("peak", 0) or 0)
        audio_active = bool(uplink.get("active", stats.get("active", False)))
        driver = self.status.get("audio_driver") or {}
        driver_state = str(driver.get("state") or "missing")

        # 顶栏状态点/文案：状态色只用于圆点，文案保持 text-2。
        startup_error = str(self.status.get("startup_error") or "")
        if startup_error:
            self._set_dot(self._svc_dot, COLORS["error"])
            self.service_label.configure(text=i18n.t("top.status.startup_error"))
        elif driver_state == "missing":
            self._set_dot(self._svc_dot, COLORS["warn"])
            self.service_label.configure(text=i18n.t("top.status.driver_missing"))
        elif driver_state == "partial":
            self._set_dot(self._svc_dot, COLORS["warn"])
            self.service_label.configure(text=i18n.t("top.status.driver_partial"))
        elif audio_active:
            self._set_dot(self._svc_dot, COLORS["ok"])
            self.service_label.configure(text=i18n.t("top.status.recording"))
        elif connected:
            self._set_dot(self._svc_dot, COLORS["ok"])
            self.service_label.configure(text=i18n.t("top.status.idle"))
        else:
            self._set_dot(self._svc_dot, COLORS["idle"])
            self.service_label.configure(text=i18n.t("top.status.waiting"))

        if audio_active:
            self.task_head.configure(text=i18n.t("route.task.recording", frames=frames),
                                     fg=COLORS["text"])
        else:
            self.task_head.configure(text=i18n.t("route.task.idle" if connected else "route.task.waiting"),
                                     fg=COLORS["text"])
        if hasattr(self, "seg_count_label"):
            self.seg_count_label.configure(text=i18n.t("left.frames", frames=frames))
        self._meter_active = audio_active
        self._meter_level = min(1.0, max(0.0, peak))
        self._draw_meter_segments()

        # 两段路由：灯条在左、设备名 + 说明在右；异常段显示错误码并用 error 描边。
        route = self._format_audio_routing(routing, audio or {})
        out_disabled = route["out_code"] == "disabled"
        rt_error = str(rt.get("error") or routing.get("output_error") or "")
        rt_error_code = str(rt.get("error_code") or ("RT_OUTPUT_ERROR" if rt_error else ""))
        out_name = route["out_name"]
        if rt_error:
            out_lamp_color = COLORS["error"]
            out_name_color = COLORS["error"]
            out_sub_text = i18n.t("route.out.sub.error")
            self._route_strip.configure(highlightbackground=COLORS["error"])
        elif out_disabled:
            out_lamp_color = COLORS["idle"]
            out_name_color = COLORS["text_2"]
            out_sub_text = i18n.t("route.out.sub.disabled")
            self._route_strip.configure(highlightbackground=COLORS["line"])
        elif driver_state == "partial":
            # 原型 driver-partial：输出路由灯条切 warn，输入段右侧显示 PARTIAL_MATCH。
            out_lamp_color = COLORS["warn"]
            out_name_color = COLORS["text"]
            out_sub_text = i18n.t("route.out.sub.normal")
            self._route_strip.configure(highlightbackground=COLORS["line"])
        else:
            out_lamp_color = COLORS["ok"] if (connected or audio_active) else COLORS["idle"]
            out_name_color = COLORS["text"]
            out_sub_text = i18n.t("route.out.sub.normal")
            self._route_strip.configure(highlightbackground=COLORS["line"])
        self._set_lamp(self._out_lamp, out_lamp_color)
        self.output_device_label.configure(
            text=self._shorten_device_name(out_name, 24), fg=out_name_color)
        self._out_sub.configure(text=out_sub_text)
        if rt_error:
            self._out_err.configure(text=rt_error_code[:18])
            if not self._out_err.winfo_manager():
                self._out_err.pack(side="right", padx=(8, 0))
        else:
            self._out_err.pack_forget()

        in_missing = route["in_code"] == "missing"
        in_name = route["in_name"]
        if not connected and not audio_active:
            in_lamp_color = COLORS["idle"]
            in_name_color = COLORS["text"]
        elif in_missing:
            in_lamp_color = COLORS["warn"]
            in_name_color = COLORS["warn"]
        else:
            in_lamp_color = COLORS["ok"]
            in_name_color = COLORS["text"]
        self._set_lamp(self._in_lamp, in_lamp_color)
        self.input_mic_label.configure(
            text=self._shorten_device_name(in_name or i18n.t("route.in.unknown"), 24), fg=in_name_color)
        self._in_sub.configure(
            text=i18n.t("route.in.sub.waiting" if (connected or audio_active) and in_missing
                        else "route.in.sub.normal"))
        if not rt_error and driver_state == "partial":
            self._in_err.configure(text="PARTIAL_MATCH")
            if not self._in_err.winfo_manager():
                self._in_err.pack(side="right", padx=(8, 0))
        else:
            self._in_err.pack_forget()

        cert_error = self.status.get("cert_error")
        if cert_error:
            self.append_log("log.cert.failed", detail=str(cert_error))

        last_instruction = self.status.get("last_instruction")
        if last_instruction:
            self.last_value.configure(
                text=self._shorten_device_name(str(last_instruction), 22), fg=COLORS["text_2"])
        else:
            self.last_value.configure(text=i18n.t("route.last.empty"), fg=COLORS["text_2"])

        mouse = self.status.get("mouse", {})
        sensitivity = float(mouse.get("sensitivity", 1.0) or 1.0)
        try:
            focus_widget = self.root.focus_get()
        except Exception:
            focus_widget = None
        if focus_widget is not self.sensitivity_scale:
            self.sensitivity_scale.set(sensitivity)
        self.sensitivity_label.configure(text=f"{round(sensitivity, 1):.1f}×")
        ime = self.status.get("ime", {})
        self._style_hotkey_button(self._describe_hotkey(ime), bool(self._effective_hotkey(ime)))

        save_enabled = bool(self.status.get("audio", {}).get("save_enabled"))
        override = getattr(self, "_save_enabled_override", None)
        if override is not None:
            if save_enabled == override:
                self._save_enabled_override = None
            else:
                save_enabled = override
        self._apply_save_enabled_ui(save_enabled)
        default_input = self.status.get("default_input", {})
        self._apply_switch(self.device_switch, bool(default_input.get("enabled", False)))

        self.render_driver(driver)
        self._render_strip(self._build_diagnostics())

    def _render_qrcode(self, url: str) -> None:
        # 地址未变化时不重复重建矩阵与清空画布，避免状态轮询时二维码/窗口闪动。
        if self._qr_matrix and url == self._qr_last_url:
            return
        try:
            qr = qrcode.QRCode(border=2)
            qr.add_data(url)
            qr.make(fit=True)
            self._qr_last_url = url
            self._qr_matrix = [list(line) for line in qr.modules]
            self._draw_qrcode()
            self.append_log("log.qr.generated", url=url)
        except Exception as exc:
            self.append_log("log.qr.failed", detail=str(exc))

    def _on_qr_configure(self, event: Any) -> None:
        """画布尺寸变化（窗口缩放/首次布局）时防抖重绘二维码。"""
        if not self._qr_matrix:
            return
        size = (int(event.width), int(event.height))
        if size == self._qr_last_size:
            return
        if self._qr_redraw_job is not None:
            try:
                self.root.after_cancel(self._qr_redraw_job)
            except Exception:
                pass
        self._qr_redraw_job = self.root.after(60, self._draw_qrcode)

    def _draw_qrcode(self) -> None:
        """按画布实际可用空间自适应绘制二维码。

        - 取 min(宽, 高) 作为正方形边长上限，四周保留 6px 安全边距；
        - 每个模块用整数像素（cell = 可用边长 // 总模块数），避免半像素模糊；
        总模块数包含 qrcode 的 2 模块静区（border=2），保证扫码枪/相机可识别。
        """
        self._qr_redraw_job = None
        matrix = self._qr_matrix
        if not matrix:
            return
        self.qr_canvas.delete("all")
        width = self.qr_canvas.winfo_width()
        height = self.qr_canvas.winfo_height()
        if width <= 1 or height <= 1:
            width = height = 200
        self._qr_last_size = (width, height)
        n = len(matrix)
        total = n + 4  # 含上下左右各 2 模块静区
        margin = 6
        avail = max(total, min(width, height) - margin * 2)
        cell = max(1, int(avail) // total)
        qr_px = cell * total
        origin_x = (width - qr_px) // 2
        origin_y = (height - qr_px) // 2
        dark = COLORS["qr_ink"]
        offset = origin_x + 2 * cell
        top = origin_y + 2 * cell
        for row, line in enumerate(matrix):
            y0 = top + row * cell
            for col, on in enumerate(line):
                if on:
                    x0 = offset + col * cell
                    self.qr_canvas.create_rectangle(
                        x0, y0, x0 + cell, y0 + cell, fill=dark, outline=dark)

    @staticmethod
    def _format_pair_code(code: str) -> str:
        """6 位配对码按位留白（原型 .pair .code letter-spacing:6px 的 Tk 等价写法）。"""
        text = str(code or "")
        return " ".join(text) if len(text) == 6 and text.isalnum() else text

    def copy_url(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(getattr(self, "_current_url", "") or self.url_label.cget("text"))
        self.copy_btn.configure(text=i18n.t("left.copied"))
        self.root.after(1200, lambda: self.copy_btn.configure(text=""))

    def change_pair_code(self) -> None:
        """热更新 6 位配对码：立即写回配置并对新连接生效，无需重启服务或看板。"""
        old = str(self.cfg.get("pair_code", "") or "")
        try:
            if self._server is not None:
                new_code = self._server.rotate_pair_code()
            else:
                new_code = config.generate_pair_code(exclude=old)
                self.cfg["pair_code"] = new_code
                config.save_config(self.cfg)
        except Exception as exc:
            self.append_log("log.pair.rotate_failed", detail=str(exc))
            return
        self.cfg["pair_code"] = new_code
        self._pair_code_override = new_code
        if isinstance(self.status, dict):
            self.status["pair_code"] = new_code
        self.pair_label.configure(text=self._format_pair_code(new_code))
        self.append_log("log.pair.rotated_code", code=new_code)

    def open_url(self) -> None:
        webbrowser.open(getattr(self, "_current_url", "") or self.url_label.cget("text"))

    # ---- 本地驱动卡片 ----
    def render_driver(self, driver: dict[str, Any]) -> None:
        """驱动条渲染：灯条颜色 + 名称/端点/说明 + 主动作按钮 + 异常时展开下载引导。"""
        if not driver:
            return
        self._driver_data = driver
        name = str(driver.get("name") or "—")
        platform = str(driver.get("platform") or "")
        tag = self._PLATFORM_TAGS.get(platform, platform)
        matched_raw = [str(x) for x in (driver.get("matched") or []) if str(x).strip()]
        matched = self._compact_names(matched_raw)
        endpoints = self._compact_names(driver.get("endpoints") or [])

        state = str(driver.get("state") or "missing")
        message = self._localized_message(driver)
        if state == "missing":
            self.driver_name_label.configure(text=i18n.t("driver.card.missing_name"))
            self.driver_sub_label.configure(text=i18n.t("driver.card.platform", platform=tag))
        elif state == "partial":
            self.driver_name_label.configure(text=i18n.t("driver.card.partial_name", name=name))
            matched_list = [str(x) for x in (driver.get("matched") or []) if str(x).strip()]
            endpoint_list = [str(x) for x in (driver.get("endpoints") or []) if str(x).strip()]
            missing_list = [x for x in endpoint_list if x not in matched_list]
            if matched_list:
                matched_text = " · ".join(matched_list[:2])
                if missing_list:
                    short = i18n.t("driver.card.partial_missing",
                                   matched=matched_text,
                                   missing=" · ".join(missing_list[:2]))
                else:
                    short = i18n.t("driver.card.partial_short", matched=matched_text)
                self.driver_sub_label.configure(text=short)
            else:
                self.driver_sub_label.configure(
                    text=message or i18n.t("driver.card.partial_fallback"))
        elif state == "ready":
            self.driver_name_label.configure(text=f"{name} · {tag}")
            count = len(matched_raw) or len((driver.get("matched") or []))
            self.driver_sub_label.configure(text=i18n.t("driver.card.ready_desc", count=count))
        else:
            display_name = i18n.t("driver.card.unsupported_name") if state == "unsupported" else name
            self.driver_name_label.configure(text=f"{display_name} · {tag}" if tag else display_name)
            self.driver_sub_label.configure(
                text=message or i18n.t("driver.card.expected", endpoints=endpoints))

        color, _text = self._driver_palette(state)
        self._set_lamp(self.driver_lamp, color)
        for widget in self.driver_action.winfo_children():
            widget.destroy()
        uninstall = driver.get("uninstall") or {}
        guide_url = driver.get("guide_url")
        guide_cmd = driver.get("guide_cmd")

        def uninstall_text(field: str, fallback_key: str) -> str:
            code = str(uninstall.get(f"{field}_code") or "")
            params = uninstall.get(f"{field}_params") or {}
            if code and isinstance(params, dict) and i18n.has_key(code):
                return i18n.render(code, params, self._locale_for_text())
            return str(uninstall.get(field) or i18n.t(fallback_key))

        def add_action(parent: tk.Frame, label: str, command: Any,
                       style: str = "primary", pack_kw: dict[str, Any] | None = None) -> None:
            # 驱动条动作按钮与原型一致为纯文字按钮（无图标），避免窄中栏下挤压副标题。
            btn = self._button(parent, label, style, command=command, bg=COLORS["channel"],
                               padx=8, pady=3, font=FONT_CAPTION)
            btn.pack(side="right", **(pack_kw or {}))

        if state == "ready" and uninstall.get("supported"):
            if uninstall.get("kind") == "command":
                add_action(self.driver_action,
                           uninstall_text("label", "driver.card.uninstall_copy"),
                           lambda: self.copy_uninstall_cmd(driver))
            else:
                add_action(self.driver_action, uninstall_text("label", "driver.card.uninstall"),
                           self.confirm_uninstall_driver)
        elif state == "partial" and uninstall.get("supported") and uninstall.get("kind") == "command":
            add_action(self.driver_action, uninstall_text("label", "driver.card.uninstall_copy"),
                       lambda: self.copy_uninstall_cmd(driver))

        if state in ("missing", "partial"):
            if state == "missing":
                hint_text = message or i18n.t("driver.card.hint_missing")
            else:
                hint_text = message or i18n.t("driver.card.partial_fallback")
            self.driver_hint_label.configure(text=hint_text)
            link_text = str(driver.get("guide_label") or "")
            if not link_text and guide_url:
                vendor_key = {"VB-Cable": "driver.vendor.vbcable",
                              "BlackHole 2ch": "driver.vendor.blackhole"}.get(name)
                vendor = i18n.t(vendor_key) if vendor_key else tag
                link_text = i18n.t("driver.card.download", name=name, vendor=vendor)
            self.driver_link_label.configure(text=link_text)
            if guide_url and not self.driver_link_label.winfo_manager():
                self.driver_link_label.pack(anchor="w", pady=(6, 0))
            elif not guide_url:
                self.driver_link_label.pack_forget()
            for widget in self.driver_guide_actions.winfo_children():
                widget.destroy()
            if guide_cmd:
                add_action(self.driver_guide_actions, i18n.t("driver.card.copy_guide_cmd"), "copy",
                           lambda: self.copy_guide_cmd(driver))
            if self.driver_guide_actions.winfo_children():
                if not self.driver_guide_actions.winfo_manager():
                    self.driver_guide_actions.pack(anchor="w", pady=(10, 0))
            else:
                self.driver_guide_actions.pack_forget()
            if not self.driver_guide.winfo_manager():
                self.driver_guide.pack(fill="x")
        else:
            self.driver_guide.pack_forget()

    @staticmethod
    def _compact_names(items: list[Any], limit: int = 2) -> str:
        """去重并压缩端点列表，最多展示 limit 个，避免设备枚举重复项撑高卡片。"""
        seen: list[str] = []
        for item in items:
            text = str(item)
            if text and text not in seen:
                seen.append(text)
        head = " · ".join(seen[:limit])
        if len(seen) > limit:
            head += i18n.t("driver.compact.more", count=len(seen))
        return head

    def open_guide_url(self, driver: dict[str, Any]) -> None:
        url = driver.get("guide_url")
        if url:
            webbrowser.open(url)

    def copy_guide_cmd(self, driver: dict[str, Any]) -> None:
        cmd = str(driver.get("guide_cmd") or "")
        if cmd:
            self.root.clipboard_clear()
            self.root.clipboard_append(cmd)
            self.append_log("log.driver.guide_copied")

    def copy_uninstall_cmd(self, driver: dict[str, Any]) -> None:
        cmd = str((driver.get("uninstall") or {}).get("command") or "")
        if cmd:
            self.root.clipboard_clear()
            self.root.clipboard_append(cmd)
            self.append_log("log.driver.uninstall_cmd_copied", command=cmd)

    def confirm_uninstall_driver(self) -> None:
        desc = self.status.get("audio_driver") or {}
        uninstall = desc.get("uninstall") or {}
        label_code = str(uninstall.get("label_code") or "")
        hint_code = str(uninstall.get("hint_code") or "")
        label = (i18n.t(label_code) if label_code and i18n.has_key(label_code)
                 else str(uninstall.get("label") or i18n.t("driver.card.uninstall_driver")))
        hint = (i18n.t(hint_code) if hint_code and i18n.has_key(hint_code)
                else str(uninstall.get("hint") or ""))
        body = (i18n.t("driver.uninstall.confirm_body", label=label, hint=hint)
                if hint else i18n.t("driver.uninstall.confirm_body_plain", label=label))
        if not self._confirm_dialog(i18n.t("driver.uninstall.confirm_title"), body,
                                    confirm_text=i18n.t("driver.uninstall.confirm_btn"), danger=True):
            return
        if self._server is None:
            self._notice_dialog(i18n.t("driver.uninstall.unavailable_title"),
                                i18n.t("driver.uninstall.unavailable_body"))
            return
        ok, message = self._server.uninstall_driver()
        localized_msg = (message.localized(self._locale_for_text())
                         if hasattr(message, "localized") else str(message))
        self.append_log("log.driver.uninstall_done", message=localized_msg)
        if ok:
            self._notice_dialog(i18n.t("driver.uninstall.done_title"), localized_msg)
        else:
            self._notice_dialog(i18n.t("driver.uninstall.failed_title"), localized_msg)

    # ---- 链路自检状态栏 ----
    def _build_diagnostics(self) -> list[dict[str, Any]]:
        """按现有 status 字段本地聚合自检项，不新增后端协议字段。"""
        st = self.status or {}
        platform = str(st.get("platform") or "").lower()
        audio = st.get("audio", {}) or {}
        stats = audio.get("stats", {}) or {}
        uplink = st.get("audio_uplink", {}) or {}
        audio_active = bool(uplink.get("active", stats.get("active", False)))
        level = audio.get("level", {}) or {}
        rt = audio.get("rt_output", {}) or {}
        default_input = st.get("default_input", {}) or {}
        permission = st.get("platform_permission", {}) or {}
        driver = st.get("audio_driver", {}) or {}
        discovery = st.get("discovery", {}) or {}
        https = bool(st.get("https_enabled", False))
        frames = int(stats.get("frames", 0) or 0)
        peak = float(level.get("peak", 0) or 0)

        items: list[dict[str, Any]] = []

        def add(item_id: str, label: str, state: str, value: str, detail: str,
                platforms: list[str], icon: str, action: str = "none") -> None:
            items.append({"id": item_id, "label": label, "state": state, "value": value,
                          "detail": detail, "platforms": platforms, "icon": icon, "action": action})

        startup_error = str(st.get("startup_error") or "").strip()
        add("startup", i18n.t("diag.service.label"), "error" if startup_error else "ok",
            i18n.t("diag.service.value.error" if startup_error else "diag.service.value.ok"),
            startup_error or i18n.t("diag.service.detail"),
            ["windows", "macos", "linux"], "gear")

        add("single_instance", i18n.t("diag.single.label"), "ok", i18n.t("diag.single.value.ok"),
            i18n.t("diag.single.detail"),
            ["windows", "macos", "linux"], "lock")

        frozen = bool(getattr(sys, "frozen", False))
        add("runtime", i18n.t("diag.runtime.label"), "ok",
            i18n.t("diag.runtime.value.frozen" if frozen else "diag.runtime.value.source"),
            i18n.t("diag.runtime.detail"),
            ["windows", "macos", "linux"], "box")

        host = str(st.get("host") or "0.0.0.0")
        port = st.get("port", self.cfg["port"])
        add("listen", i18n.t("diag.listen.label"), "ok" if st else "warn", f"{host}:{port}",
            i18n.t("diag.listen.detail"),
            ["windows", "macos", "linux"], "plug")

        connected = int(st.get("connected", 0) or 0)
        add("ws", i18n.t("diag.ws.label"), "ok" if connected > 0 else "off",
            i18n.t("diag.ws.value.connected", count=connected) if connected > 0
            else i18n.t("diag.ws.value.idle"),
            i18n.t("diag.ws.detail"),
            ["windows", "macos", "linux"], "link")

        add("pair", i18n.t("diag.pair.label"), "ok", str(st.get("pair_code", "------")),
            i18n.t("diag.pair.detail"),
            ["windows", "macos", "linux"], "key")

        if not discovery.get("enabled"):
            disc_state, disc_value = "off", i18n.t("diag.discovery.value.off")
        elif discovery.get("running"):
            disc_state, disc_value = "ok", i18n.t("diag.discovery.value.on")
        else:
            disc_state, disc_value = "warn", i18n.t("diag.discovery.value.warn")
        add("discovery", i18n.t("diag.discovery.label"), disc_state, disc_value,
            i18n.t("diag.discovery.detail"),
            ["windows", "macos", "linux"], "broadcast")

        cert_error = str(st.get("cert_error") or "").strip()
        has_cert = bool(st.get("has_cert"))
        if cert_error:
            cert_state, cert_value = "error", i18n.t("diag.cert.value.error")
        elif has_cert:
            cert_state, cert_value = "ok", i18n.t("diag.cert.value.ok")
        elif https:
            cert_state, cert_value = "warn", i18n.t("diag.cert.value.warn")
        else:
            cert_state, cert_value = "off", i18n.t("diag.cert.value.off")
        add("cert", i18n.t("diag.cert.label"), cert_state, cert_value,
            cert_error or i18n.t("diag.cert.detail"),
            ["windows", "macos", "linux"], "certificate")

        if has_cert and not st.get("tls_bound"):
            tls_state, tls_value = "error", i18n.t("diag.tls.value.error")
        elif st.get("tls_bound"):
            tls_state, tls_value = "ok", i18n.t("diag.tls.value.ok")
        elif has_cert:
            tls_state, tls_value = "warn", i18n.t("diag.tls.value.warn")
        else:
            tls_state, tls_value = "off", i18n.t("diag.tls.value.off")
        add("tls", i18n.t("diag.tls.label"), tls_state, tls_value,
            i18n.t("diag.tls.detail"),
            ["windows", "macos", "linux"], "lock-keyhole")

        scheme = "https" if https else "http"
        add("scheme", i18n.t("diag.scheme.label"), "ok" if st.get("https_enabled") == https else "warn",
            i18n.t("diag.scheme.value", scheme=scheme.upper()),
            i18n.t("diag.scheme.detail"),
            ["windows", "macos", "linux"], "compass")

        if not audio_active:
            au_state, au_value = "off", i18n.t("diag.audio_up.value.off")
        elif peak > 0:
            au_state, au_value = "ok", i18n.t("diag.audio_up.value.ok", frames=frames)
        else:
            au_state, au_value = "warn", i18n.t("diag.audio_up.value.warn", frames=frames)
        add("audio_up", i18n.t("diag.audio_up.label"), au_state, au_value,
            i18n.t("diag.audio_up.detail"),
            ["windows", "macos", "linux"], "mic")

        if not rt.get("enabled"):
            rt_state, rt_value = "off", i18n.t("diag.rt_output.value.off")
        elif rt.get("error"):
            rt_state, rt_value = "error", i18n.t("diag.rt_output.value.error")
        elif rt.get("device"):
            rt_state, rt_value = "ok", str(rt.get("device"))
        else:
            rt_state, rt_value = "warn", i18n.t("diag.rt_output.value.warn")
        rt_error = str(rt.get("error") or "").strip()
        rt_code = str(rt.get("error_code") or "").strip()
        rt_phase = str(rt.get("state") or "unknown")
        rt_queued_ms = int(rt.get("queued_ms") or 0)
        if rt_error:
            if rt_code:
                rt_detail = i18n.t("diag.rt_output.detail_error_code",
                                   code=rt_code, detail=rt_error)
            else:
                rt_detail = i18n.t("diag.rt_output.detail_error", detail=rt_error)
        else:
            rt_detail = i18n.t("diag.rt_output.detail", phase=rt_phase, queued=rt_queued_ms)
        add("rt_output", i18n.t("diag.rt_output.label"), rt_state, rt_value, rt_detail,
            ["windows", "macos", "linux"], "speaker")

        save_enabled = bool(audio.get("save_enabled"))
        add("record", i18n.t("diag.record.label"), "ok" if save_enabled else "off",
            i18n.t("diag.record.value.ok" if save_enabled else "diag.record.value.off"),
            i18n.t("diag.record.detail"),
            ["windows", "macos", "linux"], "save")

        if not default_input.get("enabled"):
            mic_state, mic_value = "off", i18n.t("diag.mic.value.off")
        elif default_input.get("switched"):
            mic_state, mic_value = "ok", i18n.t("diag.mic.value.ok")
        else:
            mic_state, mic_value = "warn", i18n.t("diag.mic.value.warn")
        mic_detail = self._localized_message(default_input, i18n.t("diag.mic.detail"))
        add("mic_switch", i18n.t("diag.mic.label"), mic_state, mic_value, mic_detail,
            ["windows", "macos", "linux"], "slider")

        if platform == "windows":
            perm_state, perm_value = "off", i18n.t("diag.permission.value.off")
            perm_detail = i18n.t("diag.permission.detail.windows")
        elif permission.get("ok"):
            perm_state, perm_value = "ok", i18n.t("diag.permission.value.ok")
            perm_detail = self._localized_message(permission, i18n.t("diag.permission.detail.ok"))
        else:
            perm_state, perm_value = "error", i18n.t("diag.permission.value.error")
            perm_detail = self._localized_message(permission, i18n.t("diag.permission.detail.error"))
        add("permission", i18n.t("diag.permission.label"), perm_state, perm_value, perm_detail,
            ["windows", "macos", "linux"], "shield")

        dstate = str(driver.get("state") or "missing")
        dmap = {"ready": "ok", "partial": "warn", "missing": "error", "unsupported": "off"}
        dlabel = (i18n.t(f"diag.driver.state.{dstate}") if i18n.has_key(f"diag.driver.state.{dstate}")
                  else dstate)
        add("driver", i18n.t("diag.driver.label"), dmap.get(dstate, "missing"),
            i18n.t("diag.driver.value", name=driver.get("name") or "—", state=dlabel),
            self._localized_message(driver, i18n.t("diag.driver.detail")),
            ["windows", "macos", "linux"], "headphones", action="focus:driver")

        last = str(st.get("last_instruction") or "—")
        add("last_cmd", i18n.t("diag.last_cmd.label"), "ok" if st.get("last_instruction") else "off", last,
            i18n.t("diag.last_cmd.detail"),
            ["windows", "macos", "linux"], "keyboard")

        items.extend(self._platform_extra_diagnostics(platform, permission, default_input, driver))
        return items

    def _platform_extra_diagnostics(self, platform: str, permission: dict[str, Any],
                                    default_input: dict[str, Any],
                                    driver: dict[str, Any]) -> list[dict[str, Any]]:
        """平台专属补充项：只按结构化字段判断，不匹配中文文案子串。"""
        extra: list[dict[str, Any]] = []
        msg = self._localized_message(permission)
        mic_msg = self._localized_message(default_input)
        perm_code = str(permission.get("message_code") or permission.get("code") or "")
        mic_code = str(default_input.get("message_code") or "")
        cli_missing = (
            bool(default_input.get("cli_missing"))
            or str(default_input.get("code") or "") == "cli_missing"
            or mic_code == "msg.di.cli_missing"
        )

        if platform == "macos":
            framework_failed = perm_code == "msg.perm.macos.error"
            if framework_failed:
                extra.append({"id": "macos_framework", "label": i18n.t("diag.macos.framework.label"),
                              "state": "error", "value": i18n.t("diag.macos.framework.value"),
                              "detail": msg, "platforms": ["macos"],
                              "icon": "puzzle", "action": "none"})
            extra.append({"id": "macos_cli", "label": i18n.t("diag.macos.cli.label"),
                          "state": "warn" if cli_missing else ("off" if not default_input.get("enabled") else "ok"),
                          "value": i18n.t("diag.macos.cli.value.missing" if cli_missing
                                          else "diag.macos.cli.value.ok"),
                          "detail": mic_msg or i18n.t("diag.macos.cli.detail"),
                          "platforms": ["macos"], "icon": "slider", "action": "none"})
        elif platform == "linux":
            wayland = perm_code == "msg.perm.linux.wayland"
            perm_ok = bool(permission.get("ok")) or perm_code == "msg.perm.linux.ready"
            if wayland:
                inject_state, inject_value = "error", i18n.t("diag.linux.inject.value.wayland")
                inject_detail = msg
            elif not perm_ok:
                inject_state, inject_value = "error", i18n.t("diag.linux.inject.value.error")
                inject_detail = msg
            else:
                inject_state, inject_value = "ok", i18n.t("diag.linux.inject.value.ok")
                inject_detail = msg or i18n.t("diag.linux.inject.detail.ok")
            extra.append({"id": "linux_inject", "label": i18n.t("diag.linux.inject.label"),
                          "state": inject_state, "value": inject_value,
                          "detail": inject_detail, "platforms": ["linux"],
                          "icon": "mouse", "action": "none"})
            extra.append({"id": "linux_pactl", "label": i18n.t("diag.linux.pactl.label"),
                          "state": "warn" if cli_missing else ("off" if not default_input.get("enabled") else "ok"),
                          "value": i18n.t("diag.linux.pactl.value.missing" if cli_missing
                                          else "diag.linux.pactl.value.ok"),
                          "detail": mic_msg or i18n.t("diag.linux.pactl.detail"),
                          "platforms": ["linux"], "icon": "slider", "action": "none"})
        return extra

    def _render_strip(self, items: list[dict[str, Any]]) -> None:
        ok = sum(1 for i in items if i["state"] == "ok")
        warn = sum(1 for i in items if i["state"] == "warn")
        error = sum(1 for i in items if i["state"] == "error")
        off_info = sum(1 for i in items if i["state"] in ("off", "info"))
        self._sum_ok.configure(text=i18n.t("drawer.count.ok", count=ok + off_info))
        self._sum_warn.configure(text=i18n.t("drawer.count.warn", count=warn))
        self._sum_error.configure(text=i18n.t("drawer.count.error", count=error))

        current = str(self.status.get("platform") or "").lower()
        cols = 5 if getattr(self, "_compact", False) else 6
        # 指标无变化时跳过重排/重绘，避免状态轮询期间自检区反复刷新导致视觉闪烁。
        signature = (current, cols, tuple(
            (i.get("id"), i.get("label"), i.get("state"), i.get("value"),
             i.get("detail"), tuple(i.get("platforms") or ()), i.get("icon"), i.get("action"))
            for i in items))
        if getattr(self, "_strip_signature", None) == signature and self._pill_cache:
            return
        self._strip_signature = signature

        order = {"error": 0, "warn": 1, "off": 2, "info": 3, "ok": 4}
        items_sorted = sorted(items, key=lambda i: order.get(i["state"], 9))

        existing = dict(self._pill_cache)
        self._pill_cache.clear()
        rows = (len(items_sorted) + cols - 1) // cols
        for idx, item in enumerate(items_sorted):
            pill = existing.pop(item["id"], None)
            if pill is None:
                pill = self._create_pill(item)
            self._pill_cache[item["id"]] = pill
            self._update_pill(pill, item, current)
            pill["frame"].grid(
                row=idx // cols, column=idx % cols, sticky="nsew",
                padx=(0, 8 if idx % cols < cols - 1 else 0),
                pady=(0, 8 if idx // cols < rows - 1 else 0))
        for old in existing.values():
            old["frame"].destroy()
        for c in range(cols):
            self._strip_grid.columnconfigure(c, weight=1, uniform="strip")

    # ---- Lucide 图标 / 状态点 / 按钮渲染辅助 ----
    def _render_icon_photo(self, key: str, size: int, color: str,
                           stroke: float = ICON_STROKE) -> ImageTk.PhotoImage:
        """把 Lucide 图标栅格化为 Tkinter 可用的位图（按 图标/尺寸/颜色 缓存复用）。"""
        if not hasattr(self, "_icon_photo_cache"):
            self._icon_photo_cache: dict[tuple[str, int, str, float], ImageTk.PhotoImage] = {}
        cache_key = (key, int(size), str(color), float(stroke))
        photo = self._icon_photo_cache.get(cache_key)
        if photo is None:
            image = icon_set.render_pillow(key, size=size, color=color, stroke=stroke)
            photo = ImageTk.PhotoImage(image)
            self._icon_photo_cache[cache_key] = photo
        return photo

    def _brand_photo(self, size: int, bg: str) -> ImageTk.PhotoImage:
        """绘制 VOBE 双槽 V 形通道品牌标记，保持与 H5 / SVG 资产同一几何。"""
        if not hasattr(self, "_brand_photo_cache"):
            self._brand_photo_cache: dict[tuple[int, str], ImageTk.PhotoImage] = {}
        cache_key = (int(size), bg)
        photo = self._brand_photo_cache.get(cache_key)
        if photo is not None:
            return photo
        from PIL import Image, ImageDraw

        def hex_rgb(value: str) -> tuple[int, int, int]:
            text = value.lstrip("#")
            return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]

        ss = 4
        canvas = size * ss
        scale = canvas / 32.0
        img = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        accent = hex_rgb(COLORS["accent"])
        recess = hex_rgb(bg)
        left = [(7, 6.5), (12, 6.5), (14.5, 21), (9.5, 21)]
        right = [(25, 6.5), (20, 6.5), (17.5, 21), (22.5, 21)]
        d.polygon([(x * scale, y * scale) for x, y in left], fill=accent + (255,))
        d.polygon([(x * scale, y * scale) for x, y in right], fill=accent + (255,))
        d.line([(9.6, 8.2), (12, 19.3)], fill=recess + (255,), width=max(1, int(1.5 * scale)))
        d.line([(22.4, 8.2), (20, 19.3)], fill=recess + (255,), width=max(1, int(1.5 * scale)))
        cx, cy, outer_r, inner_r = 16 * scale, 25 * scale, 2.7 * scale, 1.1 * scale
        d.ellipse([cx - outer_r, cy - outer_r, cx + outer_r, cy + outer_r], fill=accent + (255,))
        d.ellipse([cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r], fill=recess + (255,))
        photo = ImageTk.PhotoImage(img.resize((size, size), Image.LANCZOS))
        self._brand_photo_cache[cache_key] = photo
        return photo

    def _icon(self, parent: tk.Widget, key: str, size: int, color: str, bg: str,
              stroke: float = ICON_STROKE) -> tk.Label:
        """创建带 Lucide 图标的 Label，并把位图引用挂在控件上防回收。"""
        photo = self._render_icon_photo(key, size, color, stroke)
        lbl = tk.Label(parent, bg=bg, image=photo, bd=0, highlightthickness=0)
        lbl.image = photo  # type: ignore[attr-defined]
        return lbl

    def _button(self, parent: tk.Widget, text: str = "", style: str = "secondary",
                icon: str | None = None, icon_color: str | None = None, command: Any = None,
                bg: str | None = None, padx: int = 10, pady: int = 5,
                font: tuple | None = None, **kwargs: Any) -> OutlineButton:
        """设计系统 5.7 按钮四态：primary / secondary / ghost / danger（另有 disabled 配色）。

        颜色、6px 圆角、描边、悬停与 1px 按压反馈统一由 CanvasButton 按 Token 绘制。
        """
        if style == "primary":
            # 主按钮规范：accent 文字 + channel 底 + accent 描边；主按钮文字 body-strong（借用 600 字重家族名）。
            surface = COLORS["channel"]
            font = font or FONT_BODY_STRONG
        else:
            surface = bg or COLORS["panel"]
        fg_override = kwargs.pop("fg", None)
        options: dict[str, Any] = dict(
            text=text, command=command, style=style, bg=surface, fg=fg_override,
            padx=padx, pady=pady, font=font or FONT_CAPTION, cursor="hand2",
        )
        photo = None
        if icon:
            palette_fg = OutlineButton._style_palette(style, surface)["fg"]
            photo = self._render_icon_photo(icon, 14, icon_color or fg_override or palette_fg)
            options["image"] = photo
        options.update(kwargs)
        btn = OutlineButton(parent, **options)
        if photo is not None:
            btn.image = photo  # type: ignore[attr-defined]
        return btn

    def _ghost_button(self, parent: tk.Widget, text: str, icon_key: str | None, command: Any,
                      fg: str, size: int = 14, bg: str | None = None) -> OutlineButton:
        """顶栏幽灵按钮：透明底（canvas/panel）、1px 描边、可选线性图标（图标/文字间距由组件统一按 6px 绘制）。"""
        surface = bg or COLORS["panel"]
        photo = None
        options: dict[str, Any] = dict(
            text=text, command=command, style="ghost", bg=surface, fg=fg,
            padx=8 if (icon_key and not text) else 10, pady=4, font=FONT_CAPTION, cursor="hand2",
        )
        if icon_key:
            photo = self._render_icon_photo(icon_key, size, fg)
            options["image"] = photo
        btn = OutlineButton(parent, **options)
        if photo is not None:
            btn.image = photo  # type: ignore[attr-defined]
        return btn

    def _shape_photo(self, key: tuple, width: int, height: int, bg: str, painter: Any) -> Any:
        """通用 Canvas 图形抗锯齿渲染：Pillow 4× 超采样 → LANCZOS 下采样 → PhotoImage，按 key 缓存。"""
        cached = self._shape_photo_cache.get(key)
        if cached is not None:
            return cached
        scale = 4
        img = Image.new("RGB", (max(1, width * scale), max(1, height * scale)), bg)
        painter(ImageDraw.Draw(img), scale)
        down = img.resize((max(1, width), max(1, height)), Image.Resampling.LANCZOS)
        photo = ImageTk.PhotoImage(down, master=self.root)
        if len(self._shape_photo_cache) >= 128:
            self._shape_photo_cache.clear()
        self._shape_photo_cache[key] = photo
        return photo

    def _dot_photo(self, size: int, color: str, bg: str) -> Any:
        def paint(draw: Any, scale: int) -> None:
            draw.ellipse((0, 0, size * scale - 1, size * scale - 1), fill=color)
        return self._shape_photo(("dot", size, color, bg), size, size, bg, paint)

    def _make_dot(self, parent: tk.Widget, bg: str, size: int = 8) -> tk.Canvas:
        """Canvas 状态圆点：Pillow 超采样抗锯齿，颜色可随状态热更新。"""
        canvas = tk.Canvas(parent, width=size, height=size, bg=bg, bd=0,
                           highlightthickness=0)
        canvas._dot_size = size  # type: ignore[attr-defined]
        canvas._dot_bg = bg  # type: ignore[attr-defined]
        photo = self._dot_photo(size, COLORS["idle"], bg)
        canvas.dot_id = canvas.create_image(0, 0, anchor="nw", image=photo)  # type: ignore[attr-defined]
        canvas.dot_image = photo  # type: ignore[attr-defined]
        return canvas

    def _set_dot(self, canvas: tk.Canvas, color: str) -> None:
        size = int(getattr(canvas, "_dot_size", 8))
        bg = str(getattr(canvas, "_dot_bg", COLORS["panel"]))
        photo = self._dot_photo(size, color, bg)
        canvas.itemconfigure(canvas.dot_id, image=photo)  # type: ignore[attr-defined]
        canvas.dot_image = photo  # type: ignore[attr-defined]

    def _lamp_photo(self, bg: str, color: str) -> Any:
        def paint(draw: Any, scale: int) -> None:
            draw.rounded_rectangle((0, 0, 6 * scale - 1, 14 * scale - 1),
                                   radius=2 * scale, fill=color)
        return self._shape_photo(("lamp", bg, color), 6, 14, bg, paint)

    def _make_lamp(self, parent: tk.Widget, bg: str) -> tk.Canvas:
        """通道竖条状态灯 6×14（2px 圆角，抗锯齿）：ok / warn / error / idle 四色。"""
        canvas = tk.Canvas(parent, width=6, height=14, bg=bg, bd=0, highlightthickness=0)
        canvas._lamp_bg = bg  # type: ignore[attr-defined]
        photo = self._lamp_photo(bg, COLORS["idle"])
        canvas.lamp_id = canvas.create_image(0, 0, anchor="nw", image=photo)  # type: ignore[attr-defined]
        canvas.lamp_image = photo  # type: ignore[attr-defined]
        return canvas

    def _set_lamp(self, canvas: tk.Canvas, color: str) -> None:
        bg = str(getattr(canvas, "_lamp_bg", COLORS["panel"]))
        photo = self._lamp_photo(bg, color)
        canvas.itemconfigure(canvas.lamp_id, image=photo)  # type: ignore[attr-defined]
        canvas.lamp_image = photo  # type: ignore[attr-defined]

    def _switch_photo(self, enabled: bool) -> Any:
        border = COLORS["accent"] if enabled else COLORS["line_strong"]
        track = COLORS["accent_soft"] if enabled else COLORS["line"]
        knob = COLORS["accent"] if enabled else COLORS["text_2"]
        bg = COLORS["panel"]
        key = ("switch", enabled, border, track, knob, bg)

        def paint(draw: Any, scale: int) -> None:
            draw.rounded_rectangle((0, 0, 38 * scale - 1, 22 * scale - 1),
                                   radius=11 * scale, fill=border)
            draw.rounded_rectangle((scale, scale, 37 * scale - 1, 21 * scale - 1),
                                   radius=10 * scale, fill=track)
            x = 19 if enabled else 3
            draw.ellipse((x * scale, 3 * scale, (x + 16) * scale - 1, 19 * scale - 1), fill=knob)
        return self._shape_photo(key, 38, 22, bg, paint)

    def _make_switch(self, parent: tk.Widget, enabled: bool, command: Any) -> dict[str, Any]:
        """自绘 38×22 胶囊滑动开关（抗锯齿）：1px 描边轨道 + 16px 圆钮，无外框矩形高亮。"""
        canvas = tk.Canvas(parent, width=38, height=22, bg=COLORS["panel"],
                           highlightthickness=0, cursor="hand2", bd=0)
        canvas.bind("<Button-1>", lambda _e: command())
        switch: dict[str, Any] = {"frame": canvas, "knob": None}
        self._apply_switch(switch, enabled)
        return switch

    def _apply_switch(self, switch: dict[str, Any], enabled: bool) -> None:
        canvas = switch["frame"]
        photo = self._switch_photo(enabled)
        if switch.get("knob") is None:
            item = canvas.create_image(0, 0, anchor="nw", image=photo)
            switch["knob"] = item  # 保持旧字典字段为 Canvas item id
        else:
            canvas.itemconfigure(switch["knob"], image=photo)
        canvas.switch_image = photo  # 保持当前 PhotoImage 引用
        switch["enabled"] = enabled

    def _create_pill(self, item: dict[str, Any]) -> dict[str, Any]:
        # 对齐原型 .tile：padding 10px，tag / 名称行 / 值 三段纵向 gap 6px，值不强制两行高度。
        frame = RoundedPanel(self._strip_grid, bg=COLORS["channel"], border=COLORS["line"],
                             radius=6, padx=10, pady=10)
        tag = tk.Label(frame.content, text="", bg=COLORS["channel"], fg=COLORS["text_2"],
                       font=(MONO_FONT, -10))
        tag.pack(anchor="w")
        top = tk.Frame(frame.content, bg=COLORS["channel"])
        top.pack(fill="x", pady=(6, 0))
        dot = self._make_dot(top, COLORS["channel"], 8)
        dot.pack(side="left", padx=(0, 6))
        name = tk.Label(top, text="", bg=COLORS["channel"], fg=COLORS["text"],
                        font=FONT_CAPTION, anchor="w")
        name.pack(side="left", fill="x", expand=True)
        value = tk.Label(frame.content, text="", bg=COLORS["channel"], fg=COLORS["text_2"],
                         font=(MONO_FONT, -11), anchor="w", justify="left",
                         wraplength=132)
        value.pack(fill="x", pady=(6, 0))

        def _sync_wrap(event: Any, lbl: tk.Label = value) -> None:
            inner = int(getattr(event, "width", 0)) - 20
            if inner >= 60:
                lbl.configure(wraplength=inner)

        frame.bind("<Configure>", _sync_wrap, add="+")
        refs: dict[str, Any] = {"frame": frame, "tag": tag, "dot": dot, "name": name,
                                "value": value, "detail": "", "action": item.get("action", "none")}
        for widget in (frame, tag, name, value, dot):
            widget.bind("<Enter>", lambda _e, r=refs: self._show_tooltip(r))
            widget.bind("<Leave>", lambda _e, r=refs: self._hide_tooltip())
        if item.get("action") == "focus:driver":
            for widget in (frame, tag, name, value, dot):
                widget.bind("<Button-1>", lambda _e: self.append_log("log.driver.focus"))
        return refs

    def _update_pill(self, pill: dict[str, Any], item: dict[str, Any], current_platform: str) -> None:
        color = self._diag_color(item["state"])
        pill["name"].configure(text=item["label"])
        pill["value"].configure(text=item["value"])
        self._set_dot(pill["dot"], color)
        platforms = list(item["platforms"] or [])
        if len(platforms) == 1 and platforms[0] in ("macos", "linux"):
            tag_text = i18n.t("drawer.pill.platform_exclusive",
                              platform=self._PLATFORM_TAGS.get(platforms[0], platforms[0]))
        else:
            tag_text = "·".join(self._DIAG_PLATFORM_TAGS.get(p, p) for p in platforms)
        pill["tag"].configure(text=tag_text, fg=COLORS["text_2"])
        pill["detail"] = item["detail"]
        pill["action"] = item.get("action", "none")

    def _show_tooltip(self, refs: dict[str, Any]) -> None:
        self._hide_tooltip()
        tip = tk.Toplevel(self.root)
        tip.overrideredirect(True)
        tip.configure(bg=COLORS["line_strong"])
        lbl = tk.Label(tip, text=refs["detail"], bg=COLORS["panel"], fg=COLORS["text"],
                       font=FONT_CAPTION_SMALL, justify="left", wraplength=280, padx=10, pady=8)
        lbl.pack()
        x = refs["frame"].winfo_rootx()
        y = refs["frame"].winfo_rooty() + refs["frame"].winfo_height() + 4
        tip.geometry(f"+{x}+{y}")
        self._tooltip = tip

    def _hide_tooltip(self) -> None:
        if self._tooltip is not None:
            try:
                self._tooltip.destroy()
            except Exception:
                pass
            self._tooltip = None

    LOG_MAX_LINES = 400
    LOG_HISTORY_MAX = 400

    def append_log(self, code: str, /, **params: Any) -> None:
        """写入一条事件代码日志；非主线程只入队，由 _drain_ui_events 在主线程消费。"""
        entry = {"code": str(code), "params": dict(params)}
        if threading.current_thread() is not threading.main_thread():
            try:
                self._log_queue.put_nowait(entry)
            except queue.Full:
                pass
            return
        self._append_log_main(entry)

    def append_log_raw(self, message: str) -> None:
        """兼容旧调用：直接写入已本地化/原始文本日志。"""
        entry = {"code": "", "params": {}, "raw": str(message)}
        if threading.current_thread() is not threading.main_thread():
            try:
                self._log_queue.put_nowait(entry)
            except queue.Full:
                pass
            return
        self._append_log_main(entry)

    def _format_log_entry(self, record: dict[str, Any]) -> str:
        code = str(record.get("code") or "")
        params = record.get("params") or {}
        if code:
            text = i18n.render(code, params, self._locale_for_text())
        else:
            text = str(record.get("raw") or "")
        return f"[{record.get('ts', '')}] {text}"

    def _append_log_main(self, entry: Any) -> None:
        if isinstance(entry, str):
            entry = {"code": "", "params": {}, "raw": entry}
        if not isinstance(entry, dict):
            entry = {"code": "", "params": {}, "raw": str(entry)}
        record = {
            "ts": time.strftime("%H:%M:%S"),
            "code": str(entry.get("code") or ""),
            "params": dict(entry.get("params") or {}),
            "raw": str(entry.get("raw") or ""),
        }
        self._log_entries.append(record)
        if len(self._log_entries) > self.LOG_HISTORY_MAX:
            del self._log_entries[:-self.LOG_HISTORY_MAX]
        if getattr(self, "log_text", None) is None:
            return
        self.log_text.configure(state="normal")
        self.log_text.insert("end", self._format_log_entry(record) + "\n")
        try:
            line_count = int(self.log_text.index("end-1c").split(".")[0])
            if line_count > self.LOG_MAX_LINES:
                self.log_text.delete("1.0", f"{line_count - self.LOG_MAX_LINES + 1}.0")
        except Exception:
            pass
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _render_log_history(self) -> None:
        """界面重建（主题/语言切换）后按当前 locale 重绘结构化日志缓存。"""
        if getattr(self, "log_text", None) is None:
            return
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        for record in self._log_entries[-self.LOG_MAX_LINES:]:
            self.log_text.insert("end", self._format_log_entry(record) + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def on_close(self) -> None:
        # 窗口关闭按钮固定为退出程序（含托盘退出），不再最小化到托盘；
        # 仅隐藏主界面请用顶部「隐藏主界面」按钮或托盘右键菜单。
        self.quit_app()

    def quit_app(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        self._stop_event.set()
        if self._loop is not None:
            try:
                self._loop.call_soon_threadsafe(self._loop.stop)
            except Exception:
                pass
        tray = self._tray
        self._tray = None
        if tray is not None:
            try:
                tray.stop()
            except Exception:
                pass
        try:
            self.root.destroy()
        except Exception:
            pass

    def run(self) -> None:
        self.append_log("log.app.run_enter")
        self.start_server()
        self._start_tray()
        if self._tray is not None:
            self.append_log("log.tray.enabled")
        self.append_log("log.app.dashboard_started")
        self.root.after(800, self.poll_status)
        self.root.after(150, self._drain_ui_events)
        self.root.after(250, self._poll_show_event)
        self.root.mainloop()


def run_dashboard() -> None:
    import traceback

    # 单实例锁：第二实例只通知首实例调出主界面，然后退出，不再起窗口和服务。
    if single_instance.acquire() is None:
        single_instance.signal_show_window()
        return
    show_event = single_instance.create_show_event()
    config.ensure_dirs()
    cfg = config.load_config()
    logger = logging.getLogger("vobe")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(handler)
    # 冻结进程内先在主线程完成服务对象构造（含证书兜底），再交给 Tk 看板与服务线程。
    from . import i18n
    from .server import create_app
    i18n.initialize(cfg.get("locale", "auto"), logger)
    _bootstrap_app = create_app(cfg, logger)
    _server = server_of(_bootstrap_app)
    try:
        if _server is not None:
            _server.log_startup(f"run_dashboard app={id(_bootstrap_app)} server={id(_server)}")
            _server.mark_entry("dashboard.run_dashboard entry")
        VobeDashboard(cfg, logger, _bootstrap_app, show_event).run()
    except Exception as exc:
        detail = traceback.format_exc()
        if _server is not None:
            _server.set_startup_error(detail)
        i18n.log_event(logger, "error", "log.app.start_failed",
                       {"detail": str(exc)}, exc_info=True)
        raise


if __name__ == "__main__":
    run_dashboard()

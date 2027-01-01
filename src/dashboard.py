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
import sys
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk
from typing import Any

import qrcode
from aiohttp import ClientSession
from . import config
from . import single_instance
from .core.platform.base import parse_combo
from .core.platform.factory import default_wechat_hotkey
from .server import bind_tls, create_app, server_of


COLORS = {
    "canvas": "#0A0B0E",
    "base": "#121417",
    "surface": "#1C1F24",
    "hover": "#252930",
    "border": "#2A2F36",
    "topbar": "#16191D",
    "cyan": "#00E5FF",
    "green": "#10B981",
    "amber": "#F59E0B",
    "red": "#EF4444",
    "text": "#F3F4F6",
    "text_secondary": "#9CA3AF",
    "text_disabled": "#4B5563",
    "log": "#0D0F12",
}

FONT_SANS = "Segoe UI"
FONT_MONO = "Consolas"


class Card(tk.Frame):
    """看板卡片容器：深色表面 + 细描边。"""

    def __init__(self, parent: tk.Widget, title: str, **kwargs: Any) -> None:
        super().__init__(parent, bg=COLORS["surface"], highlightbackground=COLORS["border"],
                         highlightthickness=1, **kwargs)
        self.title = tk.Label(self, text=title, bg=COLORS["surface"], fg=COLORS["text_secondary"],
                              font=(FONT_SANS, 10, "bold"), anchor="w")
        self.title.pack(anchor="w", padx=16, pady=(14, 12))
        self.body = tk.Frame(self, bg=COLORS["surface"], **kwargs)
        self.body.pack(fill="both", expand=True, padx=16, pady=(0, 14))


class VobeDashboard:
    """Tkinter 桌面看板，异步线程内运行 aiohttp 服务。"""

    def __init__(self, cfg: dict, logger: logging.Logger, bootstrap_app: Any = None,
                 show_event: Any = None) -> None:
        self.cfg = cfg
        self.logger = logger
        self._bootstrap_app = bootstrap_app
        self._show_event = show_event
        self._ui_events: queue.Queue[str] = queue.Queue()
        self._tray: Any = None
        self._tray_thread: threading.Thread | None = None
        self._quitting = False
        self._icon_photo: Any = None
        _server = server_of(bootstrap_app)
        if _server is not None:
            _server.log_startup(f"dashboard __init__ dashboard={id(self)} app={id(bootstrap_app)} server={id(_server)}")
        self._server = _server
        self.root = tk.Tk()
        self.root.title("VOBE 状态看板")
        self.root.configure(bg=COLORS["canvas"])
        self.root.geometry("1060x660")
        self.root.minsize(940, 600)

        self.status: dict[str, Any] = {}
        self._status_queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=4)
        self._runner: Any = None
        self._site: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event = threading.Event()
        self._qr_matrix: list[list[bool]] = []

        self._build_styles()
        self._build_layout()
        self._apply_window_icon()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.update_idletasks()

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
            self.append_log(f"窗口图标加载失败: {exc}")

    def _start_tray(self) -> None:
        """启动系统托盘图标：左键/双击显示主界面，右键菜单显示主界面/退出程序。"""
        if sys.platform == "darwin":
            # pystray 的 macOS 后端要求在主线程运行事件循环，与 Tk mainloop 冲突，
            # 暂不启用托盘：关闭窗口即退出程序，功能不受影响。
            self.append_log("macOS 暂不启用系统托盘，关闭窗口即退出程序")
            return
        try:
            import pystray
            from PIL import Image
        except Exception as exc:
            self.append_log(f"系统托盘不可用: {exc}")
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
            image = Image.new("RGBA", (64, 64), (0, 229, 255, 255))
        try:
            menu = pystray.Menu(
                pystray.MenuItem(
                    "显示主界面",
                    lambda icon, item: self._ui_events.put("show"),
                    default=True,
                ),
                pystray.MenuItem("退出程序", lambda icon, item: self._ui_events.put("quit")),
            )
            icon = pystray.Icon("VOBE", image, "VOBE · 手机遥控器", menu)
            self._tray = icon
            self._tray_thread = threading.Thread(target=self._run_tray, name="vobe-tray", daemon=True)
            self._tray_thread.start()
        except Exception as exc:
            self._tray = None
            self.append_log(f"系统托盘初始化失败: {exc}")

    def _run_tray(self) -> None:
        try:
            if self._tray is not None:
                self._tray.run()
        except Exception:
            pass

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

    def hide_to_tray(self) -> None:
        """关闭窗口时最小化到系统托盘而不是退出服务。"""
        if self._tray is None:
            self.quit_app()
            return
        try:
            self.root.withdraw()
        except Exception:
            pass
        try:
            self._tray.notify("VOBE 仍在后台运行，可从系统托盘重新打开主界面。", "VOBE")
        except Exception:
            pass

    def _drain_ui_events(self) -> None:
        """主线程消费托盘菜单事件（pystray 回调运行在托盘线程，不能直接操作 Tk）。"""
        if self._quitting:
            return
        try:
            while True:
                action = self._ui_events.get_nowait()
                if action == "show":
                    self.show_window()
                elif action == "quit":
                    self.quit_app()
                    return
        except queue.Empty:
            pass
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
        self.style.configure("TFrame", background=COLORS["base"])

    def _build_layout(self) -> None:
        self._build_topbar()

        body = tk.Frame(self.root, bg=COLORS["base"], padx=20, pady=20)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=0, minsize=280)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        self._build_left_card(body)
        self._build_right_panel(body)
        self._build_log_bar()

    def _build_topbar(self) -> None:
        topbar = tk.Frame(self.root, bg=COLORS["topbar"], height=54)
        topbar.pack(side="top", fill="x")
        topbar.pack_propagate(False)

        brand = tk.Frame(topbar, bg=COLORS["topbar"])
        brand.pack(side="left", padx=24)
        self.service_dot = tk.Label(brand, text="●", bg=COLORS["topbar"], fg=COLORS["green"],
                                     font=(FONT_SANS, 14))
        self.service_dot.pack(side="left", padx=(0, 8))
        tk.Label(brand, text="VOBE", bg=COLORS["topbar"], fg=COLORS["text"],
                 font=(FONT_SANS, 17, "bold")).pack(side="left")
        self.service_label = tk.Label(brand, text="● 服务运行中", bg=COLORS["topbar"],
                                      fg=COLORS["green"], font=(FONT_SANS, 10))
        self.service_label.pack(side="left", padx=16)

        meta = tk.Frame(topbar, bg=COLORS["topbar"])
        meta.pack(side="right", padx=24)
        self.platform_label = tk.Label(meta, text="--", bg=COLORS["topbar"], fg=COLORS["text_secondary"],
                                       font=(FONT_MONO, 10))
        self.platform_label.pack(side="right", padx=12)
        tk.Label(meta, text="v1.0.0-mvp", bg=COLORS["topbar"], fg=COLORS["text_secondary"],
                 font=(FONT_MONO, 10)).pack(side="right", padx=12)

    def _build_left_card(self, body: tk.Frame) -> None:
        left = Card(body, "扫码连接入口")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 16))

        self.qr_canvas = tk.Canvas(left.body, width=200, height=200, bg="#FFFFFF",
                                   highlightthickness=0)
        self.qr_canvas.pack(pady=(0, 14), anchor="n")

        url_row = tk.Frame(left.body, bg=COLORS["base"], highlightbackground=COLORS["border"],
                           highlightthickness=1)
        url_row.pack(fill="x", pady=(0, 12))
        self.url_label = tk.Label(url_row, text="--", bg=COLORS["base"], fg=COLORS["text"],
                                  font=(FONT_MONO, 10))
        self.url_label.pack(side="left", padx=10, pady=10)
        self.open_btn = tk.Button(url_row, text="打开", bg=COLORS["hover"], fg=COLORS["cyan"],
                                  relief="flat", padx=8, command=self.open_url)
        self.open_btn.pack(side="right", padx=(0, 8))
        self.copy_btn = tk.Button(url_row, text="复制", bg=COLORS["hover"], fg=COLORS["cyan"],
                                  relief="flat", padx=8, command=self.copy_url)
        self.copy_btn.pack(side="right", padx=8)

        pair_box = tk.Frame(left.body, bg="#171E22", highlightbackground=COLORS["cyan"],
                            highlightthickness=1)
        pair_box.pack(fill="x", pady=(0, 12))
        tk.Label(pair_box, text="6 位配对码（鉴权用）", bg="#171E22", fg=COLORS["text_secondary"],
                 font=(FONT_SANS, 10)).pack(pady=(10, 4))
        self.pair_label = tk.Label(pair_box, text="------", bg="#171E22", fg=COLORS["cyan"],
                                   font=(FONT_MONO, 24, "bold"))
        self.pair_label.pack(pady=(0, 10))

        self.nic_label = tk.Label(left.body, text="当前网卡：--", bg=COLORS["surface"],
                                  fg=COLORS["text_secondary"], font=(FONT_MONO, 10), anchor="w")
        self.nic_label.pack(anchor="w")

    def _build_right_panel(self, body: tk.Frame) -> None:
        right = tk.Frame(body, bg=COLORS["base"])
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(1, weight=1)

        monitor = Card(right, "实时链路监控")
        monitor.pack(fill="x", pady=(0, 16))
        metrics = tk.Frame(monitor.body, bg=COLORS["surface"])
        metrics.pack(fill="x")
        metrics.columnconfigure((0, 1, 2), weight=1, uniform="metric")

        self.conn_value, self.conn_sub = self._metric_card(metrics, 0, "手机端连接状态")
        self.audio_value, self.audio_sub = self._metric_card(metrics, 1, "音频上行状态")
        self.last_value, self.last_sub = self._metric_card(metrics, 2, "最近键鼠指令")

        self._build_driver_card(right)

        config_card = Card(right, "快捷配置（config.json）")
        config_card.pack(fill="x")
        grid = tk.Frame(config_card.body, bg=COLORS["surface"])
        grid.pack(fill="x")
        grid.columnconfigure((0, 1), weight=1)
        self.sensitivity_label = self._config_row(grid, 0, 0, "鼠标灵敏度", "范围 0.2 - 3.0")
        self.hotkey_label = self._hotkey_row(grid, 0, 1)
        self.save_label = self._config_row(grid, 1, 0, "音频本地落盘", "./recordings/")
        self.device_label = self._config_row(grid, 1, 1, "默认麦克风切换", "一期默认关闭")

    def _metric_card(self, parent: tk.Frame, col: int, title: str) -> tuple[tk.Label, tk.Label]:
        card = tk.Frame(parent, bg=COLORS["base"], highlightbackground=COLORS["border"],
                        highlightthickness=1, padx=12, pady=12)
        card.grid(row=0, column=col, sticky="nsew", padx=(0, 10) if col < 2 else 0)
        tk.Label(card, text=title, bg=COLORS["base"], fg=COLORS["text_secondary"],
                 font=(FONT_SANS, 10)).pack(anchor="w")
        value = tk.Label(card, text="—", bg=COLORS["base"], fg=COLORS["text"],
                         font=(FONT_SANS, 13, "bold"))
        value.pack(anchor="w", pady=(6, 0))
        sub = tk.Label(card, text="", bg=COLORS["base"], fg=COLORS["text_secondary"],
                       font=(FONT_MONO, 9))
        sub.pack(anchor="w", pady=(6, 0))
        return value, sub

    def _config_row(self, parent: tk.Frame, row: int, col: int, label: str, sub: str) -> tk.Label:
        card = tk.Frame(parent, bg=COLORS["base"], highlightbackground=COLORS["border"],
                        highlightthickness=1, padx=12, pady=10)
        card.grid(row=row, column=col, sticky="nsew",
                  pady=(0, 10) if row == 0 else 0, padx=(0, 10) if col == 0 else 0)
        tk.Label(card, text=label, bg=COLORS["base"], fg=COLORS["text"],
                 font=(FONT_SANS, 11)).pack(anchor="w")
        tk.Label(card, text=sub, bg=COLORS["base"], fg=COLORS["text_secondary"],
                 font=(FONT_SANS, 9)).pack(anchor="w", pady=(2, 0))
        value = tk.Label(card, text="--", bg=COLORS["base"], fg=COLORS["cyan"],
                         font=(FONT_MONO, 11, "bold"))
        value.pack(anchor="e")
        return value

    _DRIVER_STATES = {
        "ready": (COLORS["green"], "● 已就绪"),
        "partial": (COLORS["amber"], "● 部分匹配"),
        "missing": (COLORS["red"], "● 未安装"),
        "unsupported": (COLORS["text_disabled"], "● 平台不支持"),
    }
    _PLATFORM_TAGS = {"windows": "Windows", "macos": "macOS", "linux": "Linux"}

    def _build_driver_card(self, parent: tk.Frame) -> None:
        """本地驱动卡片：只展示当前平台的声卡桥接组件状态。"""
        card = Card(parent, "本地驱动 · 声卡桥接")
        card.pack(fill="x", pady=(0, 16))
        row = tk.Frame(card.body, bg=COLORS["base"], highlightbackground=COLORS["border"],
                       highlightthickness=1)
        row.pack(fill="x")
        left = tk.Frame(row, bg=COLORS["base"])
        left.pack(side="left", fill="x", expand=True, padx=12, pady=12)
        self.driver_icon = tk.Label(left, text="🎧", bg=COLORS["base"], fg=COLORS["text_secondary"],
                                    font=(FONT_SANS, 16))
        self.driver_icon.pack(side="left", padx=(0, 12))
        col = tk.Frame(left, bg=COLORS["base"])
        col.pack(side="left", fill="x")
        self.driver_name_label = tk.Label(col, text="—", bg=COLORS["base"], fg=COLORS["text"],
                                          font=(FONT_SANS, 12, "bold"), anchor="w")
        self.driver_name_label.pack(anchor="w")
        self.driver_sub_label = tk.Label(col, text="", bg=COLORS["base"], fg=COLORS["text_secondary"],
                                         font=(FONT_MONO, 9), anchor="w", wraplength=320)
        self.driver_sub_label.pack(anchor="w", pady=(2, 0))
        right_col = tk.Frame(row, bg=COLORS["base"])
        right_col.pack(side="right", padx=(0, 12))
        self.driver_badge = tk.Label(right_col, text="", bg=COLORS["base"],
                                     font=(FONT_SANS, 11, "bold"))
        self.driver_badge.pack(anchor="e")
        self.driver_action = tk.Frame(right_col, bg=COLORS["base"])
        self.driver_action.pack(anchor="e", pady=(8, 0))
        self.driver_hint_label = tk.Label(card.body, text="", bg=COLORS["surface"],
                                          fg=COLORS["text_secondary"], font=(FONT_SANS, 9),
                                          anchor="w", wraplength=560, justify="left")
        self.driver_hint_label.pack(anchor="w", pady=(10, 0))

    def _hotkey_row(self, parent: tk.Frame, row: int, col: int) -> tk.Label:
        """快捷配置区：语音输入法热键选项，点击卡片弹出编辑框热修改。"""
        card = tk.Frame(parent, bg=COLORS["base"], highlightbackground=COLORS["cyan"],
                        highlightthickness=1, padx=12, pady=10)
        card.grid(row=row, column=col, sticky="nsew",
                  pady=(0, 10) if row == 0 else 0, padx=(0, 10) if col == 0 else 0)
        title = tk.Label(card, text="语音输入法热键", bg=COLORS["base"], fg=COLORS["text"],
                         font=(FONT_SANS, 11))
        title.pack(anchor="w")
        hint = tk.Label(card, text="点击修改 · 保存即生效", bg=COLORS["base"],
                        fg=COLORS["text_secondary"], font=(FONT_SANS, 9))
        hint.pack(anchor="w", pady=(2, 0))
        value = tk.Label(card, text="--", bg=COLORS["base"], fg=COLORS["cyan"],
                         font=(FONT_MONO, 11, "bold"))
        value.pack(anchor="e")
        for widget in (card, title, hint, value):
            widget.configure(cursor="hand2")
            widget.bind("<Button-1>", lambda _e: self.open_hotkey_dialog())
        return value

    # ---- 语音输入法热键配置 ----
    TRIGGERS = [("不启用", "off"), ("微信输入法", "wechat"), ("豆包输入法", "doubao"), ("自定义", "custom")]
    MODES = [("按住说话", "hold"), ("单击切换", "toggle")]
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
                out.append("右" + name)
            else:
                out.append(name)
        return "+".join(out) if out else "未绑定"

    def _effective_hotkey(self, ime: dict) -> str:
        trigger = str(ime.get("voice_trigger", "off")).lower()
        if trigger in ("off", "none", ""):
            return ""
        hotkey = str(ime.get("voice_hotkey", "") or "").strip()
        if trigger == "wechat" and not hotkey:
            hotkey = default_wechat_hotkey()
        return hotkey

    def _describe_hotkey(self, ime: dict) -> str:
        hotkey = self._effective_hotkey(ime)
        if not hotkey:
            return "未启用"
        mode = "单击" if str(ime.get("voice_mode", "hold")).lower() == "toggle" else "按住"
        return f"{self._pretty_hotkey(hotkey)} · {mode}"

    def open_hotkey_dialog(self) -> None:
        ime = self.cfg.setdefault("ime", {"voice_trigger": "off", "voice_mode": "hold", "voice_hotkey": ""})
        win = tk.Toplevel(self.root)
        win.title("语音输入法热键")
        win.configure(bg=COLORS["base"])
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()
        win.geometry("420x300+%d+%d" % (self.root.winfo_rootx() + 300, self.root.winfo_rooty() + 160))

        wrap = tk.Frame(win, bg=COLORS["base"], padx=20, pady=16)
        wrap.pack(fill="both", expand=True)
        tk.Label(wrap, text="输入法语音热键", bg=COLORS["base"], fg=COLORS["text"],
                 font=(FONT_SANS, 12, "bold")).pack(anchor="w")
        tk.Label(wrap, text="手机按住说话时，电脑端据此用 SendInput 触发输入法语音热键；保存后立即生效并写入 config.json。",
                 bg=COLORS["base"], fg=COLORS["text_secondary"], font=(FONT_SANS, 9),
                 wraplength=380, justify="left").pack(anchor="w", pady=(4, 12))

        trigger_map = dict(self.TRIGGERS)
        mode_map = dict(self.MODES)
        trigger_names = [name for name, _ in self.TRIGGERS]
        mode_names = [name for name, _ in self.MODES]

        row1 = tk.Frame(wrap, bg=COLORS["base"])
        row1.pack(fill="x", pady=(0, 10))
        tk.Label(row1, text="触发类型", bg=COLORS["base"], fg=COLORS["text_secondary"],
                 font=(FONT_SANS, 10), width=10, anchor="w").pack(side="left")
        trigger_var = tk.StringVar(value=trigger_map.get(str(ime.get("voice_trigger", "off")), "不启用"))
        trigger_box = ttk.Combobox(row1, textvariable=trigger_var, values=trigger_names,
                                   state="readonly", width=20)
        trigger_box.pack(side="left")

        row2 = tk.Frame(wrap, bg=COLORS["base"])
        row2.pack(fill="x", pady=(0, 10))
        tk.Label(row2, text="交互模式", bg=COLORS["base"], fg=COLORS["text_secondary"],
                 font=(FONT_SANS, 10), width=10, anchor="w").pack(side="left")
        mode_var = tk.StringVar(value=mode_map.get(str(ime.get("voice_mode", "hold")), "按住说话"))
        mode_box = ttk.Combobox(row2, textvariable=mode_var, values=mode_names,
                                state="readonly", width=20)
        mode_box.pack(side="left")

        row3 = tk.Frame(wrap, bg=COLORS["base"])
        row3.pack(fill="x", pady=(0, 6))
        tk.Label(row3, text="组合键", bg=COLORS["base"], fg=COLORS["text_secondary"],
                 font=(FONT_SANS, 10), width=10, anchor="w").pack(side="left")
        hotkey_var = tk.StringVar(value=str(ime.get("voice_hotkey", "") or ""))
        hotkey_entry = tk.Entry(row3, textvariable=hotkey_var, bg=COLORS["surface"],
                                fg=COLORS["text"], insertbackground=COLORS["text"],
                                relief="flat", font=(FONT_MONO, 11), width=22)
        hotkey_entry.pack(side="left", ipady=4)
        default_hotkey = default_wechat_hotkey()
        tk.Label(wrap, text=f"写法：ctrl+win、cmd+c（macOS）、right+alt、ctrl+shift+f；微信输入法留空默认 {default_hotkey}。",
                 bg=COLORS["base"], fg=COLORS["text_secondary"], font=(FONT_SANS, 9),
                 wraplength=380, justify="left").pack(anchor="w", pady=(0, 4))
        error_label = tk.Label(wrap, text="", bg=COLORS["base"], fg=COLORS["red"],
                               font=(FONT_SANS, 9))
        error_label.pack(anchor="w")

        def on_trigger_change(_event=None):
            if trigger_map.get(trigger_var.get()) == "wechat" and not hotkey_var.get().strip():
                hotkey_var.set(default_wechat_hotkey())

        trigger_box.bind("<<ComboboxSelected>>", on_trigger_change)

        btns = tk.Frame(wrap, bg=COLORS["base"])
        btns.pack(fill="x", pady=(10, 0))

        def save():
            trigger = trigger_map.get(trigger_var.get(), "off")
            mode = mode_map.get(mode_var.get(), "hold")
            raw = hotkey_var.get().strip().lower().replace(" ", "")
            if trigger != "off" and raw and not self._valid_hotkey(raw):
                error_label.configure(text="组合键写法无效，请检查按键名称（如 ctrl+win）")
                return
            ime["voice_trigger"] = trigger
            ime["voice_mode"] = mode
            ime["voice_hotkey"] = "" if trigger == "off" else raw
            try:
                config.save_config(self.cfg)
            except Exception as exc:
                self.logger.warning("保存 config.json 失败: %s", exc)
            self.append_log(f"语音热键已更新: {self._describe_hotkey(ime)}")
            self.logger.info("语音热键配置已更新: %s", ime)
            self.hotkey_label.configure(text=self._describe_hotkey(ime))
            win.destroy()

        tk.Button(btns, text="取消", bg=COLORS["hover"], fg=COLORS["text_secondary"], relief="flat",
                  padx=14, pady=5, command=win.destroy).pack(side="right")
        tk.Button(btns, text="保存", bg=COLORS["cyan"], fg="#0A0B0E", relief="flat",
                  padx=16, pady=5, command=save).pack(side="right", padx=(0, 10))
        win.bind("<Escape>", lambda _e: win.destroy())

    def _build_log_bar(self) -> None:
        log_box = tk.Frame(self.root, bg=COLORS["log"], height=110)
        log_box.pack(side="bottom", fill="x")
        log_box.pack_propagate(False)
        self.log_header = tk.Label(log_box, text="▸ 诊断日志（已过滤高频 mouse_move 坐标）",
                                   bg=COLORS["log"], fg=COLORS["text"], font=(FONT_SANS, 10),
                                   anchor="w")
        self.log_header.pack(fill="x", padx=24, pady=(10, 0))
        self.log_text = tk.Text(log_box, bg=COLORS["log"], fg=COLORS["text_secondary"],
                                font=(FONT_MONO, 10), relief="flat", wrap="word", height=4)
        self.log_text.pack(fill="both", padx=24, pady=8)
        self.log_text.configure(state="disabled")

    def start_server(self) -> None:
        self.append_log(f"start_server 调用: id={id(self)} loop={self._loop}")
        self._server_thread = threading.Thread(target=self._server_thread, daemon=True, name="vobe-server")
        self._server_thread.start()
        self.append_log(f"服务线程已启动: {self._server_thread.is_alive()}")

    def _server_thread(self) -> None:
        import traceback

        self.append_log("_server_thread 进入")
        try:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            app = self._bootstrap_app if self._bootstrap_app is not None else create_app(self.cfg, self.logger)
            server = server_of(app)
            if server is not None:
                server.log_startup(f"_server_thread dashboard={id(self)} app={id(app)} server={id(server)}")
            self.append_log(f"_server_thread create_app 完成: server={server is not None}")
            if server is not None:
                self.append_log(f"服务对象: {id(server)} 证书目录: {config.CERT_DIR}")
                self.append_log(f"启动前证书存在: {config.cert_paths()[0].exists()}")
                pre = server.ensure_cert_pair()
                self.append_log(f"启动前证书调用结果: {pre[0] if pre else None}")
                self.append_log(f"证书调试: {server._cert_debug}")
            server_ref = server_of(app)
            if server_ref is not None:
                server_ref.log_startup("进入 _server_thread，准备 _start_app")
            self._loop.run_until_complete(self._start_app(app))
            self._loop.run_until_complete(self._collect_status_loop())
        except Exception as exc:
            detail = traceback.format_exc()
            server = server_of(app) if 'app' in locals() else None
            if server is not None:
                server.set_startup_error(detail)
            self.append_log(f"服务线程异常: {exc}")
            self.logger.exception("服务线程异常")

    async def _start_app(self, app: Any) -> None:
        from aiohttp import web

        server = server_of(app)
        if server is not None:
            server.log_startup(f"_start_app dashboard={id(self)} app={id(app)} server={id(server)}")
            server.log_startup("_start_app 进入")
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        if server is not None:
            server.expose_runtime(self._runner, None)
            server.log_startup("runner.setup 完成")
        ssl_ctx = None
        if server is not None:
            ssl_ctx = bind_tls(server)
            self.append_log(f"证书路径: {config.cert_paths()[0]}")
            if ssl_ctx is not None:
                self.append_log(f"证书已生成: {config.cert_paths()[0]}")
                self.append_log(f"TLS context 已绑定: {config.cert_paths()[0]}")
            else:
                server.log_startup("证书为空，回退 HTTP")
                self.append_log(f"证书未生成: {server._cert_error or '未知原因'}")
        scheme = "https" if ssl_ctx is not None else "http"
        if server is not None:
            server.log_startup(f"TCPSite 启动 scheme={scheme}")
        self._site = web.TCPSite(
            self._runner, self.cfg["host"], self.cfg["port"], ssl_context=ssl_ctx
        )
        await self._site.start()
        if server is not None:
            server.expose_runtime(self._runner, self._site)
            server.log_startup("TCPSite 已启动")
        self.append_log(f"本地服务已就绪：{scheme}://127.0.0.1:{self.cfg['port']}")

    async def _collect_status_loop(self) -> None:
        last_error: Exception | None = None
        async with ClientSession() as session:
            while not self._stop_event.is_set():
                data: dict[str, Any] = {}
                last_error = None
                for scheme in ("http", "https"):
                    url = f"{scheme}://127.0.0.1:{self.cfg['port']}/api/status"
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
                        self.append_log(f"证书生成失败: {cert_error}")
                elif last_error is not None:
                    self.append_log(f"状态采集失败: {last_error}")
                    self.logger.warning("状态采集失败: %s", last_error)
                await asyncio.sleep(1.2)

    def poll_status(self) -> None:
        try:
            while True:
                self.status = self._status_queue.get_nowait()
        except queue.Empty:
            pass
        self.render_status()
        self.root.after(1200, self.poll_status)

    def render_status(self) -> None:
        if not self.status:
            self.append_log("等待服务状态接口返回…")
            return
        ip = self.status.get("lan_ip", "127.0.0.1")
        port = self.status.get("port", self.cfg["port"])
        scheme = "https" if self.status.get("https_enabled", True) else "http"
        url = f"{scheme}://{ip}:{port}"
        self.url_label.configure(text=url)
        self.pair_label.configure(text=str(self.status.get("pair_code", "------")))
        self.platform_label.configure(
            text=str(self.status.get("platform_display") or self.status.get("platform", "unknown"))
        )
        self.nic_label.configure(text=f"当前网卡：{ip}")
        self._render_qrcode(url)
        self.root.update_idletasks()

        connected = int(self.status.get("connected", 0)) > 0
        if connected:
            self.conn_value.configure(text="● 已连接", fg=COLORS["green"])
            self.conn_sub.configure(text=f"{ip} · {self.status.get('session_uptime', '本次会话')}")
        else:
            self.conn_value.configure(text="● 未连接", fg=COLORS["red"])
            self.conn_sub.configure(text="等待手机接入")

        stats = self.status.get("audio", {}).get("stats", {})
        frames = int(stats.get("frames", 0))
        if frames > 0:
            self.audio_value.configure(text="● 采集中", fg=COLORS["amber"])
        else:
            self.audio_value.configure(text="● 待机", fg=COLORS["text_disabled"])
        self.audio_sub.configure(text=f"WebM/Opus · {frames} 分片")

        cert_error = self.status.get("cert_error")
        if cert_error:
            self.append_log(f"证书生成失败: {cert_error}")
        self.last_value.configure(text=str(self.status.get("last_instruction", "—")))
        self.last_sub.configure(text=self.status.get("last_instruction_time") or "暂无记录")

        mouse = self.status.get("mouse", {})
        self.sensitivity_label.configure(text=f"{float(mouse.get('sensitivity', 1.0)):.1f}x")
        ime = self.status.get("ime", {})
        hotkey_text = self._describe_hotkey(ime)
        self.hotkey_label.configure(text=hotkey_text,
                                    fg=COLORS["text_disabled"] if hotkey_text == "未启用" else COLORS["cyan"])
        self.save_label.configure(text="已开启" if self.status.get("audio", {}).get("save_enabled") else "已关闭")
        default_input = self.status.get("default_input", {})
        if default_input.get("switched"):
            self.device_label.configure(text="已切换", fg=COLORS["green"])
        elif default_input.get("enabled"):
            self.device_label.configure(text="待切换", fg=COLORS["amber"])
        else:
            self.device_label.configure(text="关闭", fg=COLORS["cyan"])

        self.render_driver(self.status.get("audio_driver") or {})

    def _render_qrcode(self, url: str) -> None:
        try:
            qr = qrcode.QRCode(border=2)
            qr.add_data(url)
            qr.make(fit=True)
            matrix = qr.modules
            self.qr_canvas.delete("all")
            self.qr_canvas.configure(width=200, height=200, bg="#FFFFFF")
            size = len(matrix)
            cell = 200 / (size + 4)
            dark = "#111827"
            for row, line in enumerate(matrix):
                for col, on in enumerate(line):
                    if on:
                        x0 = (col + 2) * cell
                        y0 = (row + 2) * cell
                        self.qr_canvas.create_rectangle(
                            x0, y0, x0 + cell, y0 + cell, fill=dark, outline=dark)
            self.append_log(f"二维码已生成: {url}")
        except Exception as exc:
            self.append_log(f"二维码生成失败: {exc}")

    def copy_url(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(self.url_label.cget("text"))
        self.copy_btn.configure(text="已复制")
        self.root.after(1200, lambda: self.copy_btn.configure(text="复制"))

    def open_url(self) -> None:
        webbrowser.open(self.url_label.cget("text"))

    # ---- 本地驱动卡片 ----
    def render_driver(self, driver: dict[str, Any]) -> None:
        if not driver:
            return
        name = str(driver.get("name") or "—")
        platform = str(driver.get("platform") or "")
        tag = self._PLATFORM_TAGS.get(platform, platform)
        self.driver_name_label.configure(text=f"{name} · {tag}")

        matched = driver.get("matched") or []
        endpoints = driver.get("endpoints") or []
        self.driver_sub_label.configure(
            text="端点：" + " · ".join(matched) if matched else "期望端点：" + " / ".join(endpoints)
        )

        state = str(driver.get("state") or "missing")
        color, text = self._DRIVER_STATES.get(state, self._DRIVER_STATES["missing"])
        self.driver_badge.configure(text=text, fg=color)

        for widget in self.driver_action.winfo_children():
            widget.destroy()

        uninstall = driver.get("uninstall") or {}
        guide_url = driver.get("guide_url")
        guide_cmd = driver.get("guide_cmd")

        if state == "ready" and uninstall.get("supported"):
            if uninstall.get("kind") == "command":
                tk.Button(
                    self.driver_action, text=uninstall.get("label") or "复制卸载命令",
                    bg=COLORS["hover"], fg=COLORS["cyan"], relief="flat", padx=10,
                    command=lambda: self.copy_uninstall_cmd(driver),
                ).pack(side="right")
            else:
                tk.Button(
                    self.driver_action, text=uninstall.get("label") or "卸载",
                    bg=COLORS["hover"], fg=COLORS["red"], relief="flat", padx=10,
                    command=self.confirm_uninstall_driver,
                ).pack(side="right")
        elif state in ("missing", "partial"):
            if guide_cmd:
                tk.Button(
                    self.driver_action, text="复制命令", bg=COLORS["hover"], fg=COLORS["cyan"],
                    relief="flat", padx=10,
                    command=lambda: self.copy_guide_cmd(driver),
                ).pack(side="right", padx=(0, 8))
            if guide_url:
                tk.Button(
                    self.driver_action, text="前往下载 ↗", bg=COLORS["hover"], fg=COLORS["cyan"],
                    relief="flat", padx=10,
                    command=lambda: self.open_guide_url(driver),
                ).pack(side="right")

        self.driver_hint_label.configure(text=str(driver.get("message") or ""))

    def open_guide_url(self, driver: dict[str, Any]) -> None:
        url = driver.get("guide_url")
        if url:
            webbrowser.open(url)

    def copy_guide_cmd(self, driver: dict[str, Any]) -> None:
        cmd = str(driver.get("guide_cmd") or "")
        if cmd:
            self.root.clipboard_clear()
            self.root.clipboard_append(cmd)
            self.append_log("虚拟 sink 创建命令已复制到剪贴板")

    def copy_uninstall_cmd(self, driver: dict[str, Any]) -> None:
        cmd = str((driver.get("uninstall") or {}).get("command") or "")
        if cmd:
            self.root.clipboard_clear()
            self.root.clipboard_append(cmd)
            self.append_log(f"卸载命令已复制: {cmd}")

    def confirm_uninstall_driver(self) -> None:
        desc = self.status.get("audio_driver") or {}
        uninstall = desc.get("uninstall") or {}
        label = uninstall.get("label") or "卸载驱动"
        hint = uninstall.get("hint") or ""
        if not messagebox.askyesno("卸载本地驱动", f"确定要{label}吗？\n{hint}", parent=self.root):
            return
        if self._server is None:
            messagebox.showwarning("卸载不可用", "服务对象尚未就绪，无法执行卸载。", parent=self.root)
            return
        ok, message = self._server.uninstall_driver()
        self.append_log(f"驱动卸载: {message}")
        if ok:
            messagebox.showinfo("卸载已执行", message, parent=self.root)
        else:
            messagebox.showwarning("卸载未完成", message, parent=self.root)

    def append_log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"[{time.strftime('%H:%M:%S')}] {message}\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def on_close(self) -> None:
        # 点击窗口关闭按钮：最小化到系统托盘，服务保持运行；退出请用托盘菜单「退出程序」。
        self.hide_to_tray()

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
        self.append_log("run 进入，准备启动服务线程")
        self.start_server()
        self._start_tray()
        if self._tray is not None:
            self.append_log("系统托盘图标已启用，关闭窗口将最小化到托盘")
        self.append_log("VOBE 服务与看板已启动，等待手机扫码连接。")
        self.root.after(800, self.poll_status)
        self.root.after(800, self._debug_queue)
        self.root.after(150, self._drain_ui_events)
        self.root.after(250, self._poll_show_event)
        self.root.mainloop()

    def _debug_queue(self) -> None:
        self.append_log(f"状态队列长度={self._status_queue.qsize()} 状态键={list(self.status.keys())[:3]}")
        self.root.after(1500, self._debug_queue)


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
    from .server import create_app
    _bootstrap_app = create_app(cfg, logger)
    _server = server_of(_bootstrap_app)
    try:
        if _server is not None:
            _server.log_startup(f"run_dashboard app={id(_bootstrap_app)} server={id(_server)}")
            _server.mark_entry("dashboard.run_dashboard 看板入口")
        VobeDashboard(cfg, logger, _bootstrap_app, show_event).run()
    except Exception as exc:
        detail = traceback.format_exc()
        if _server is not None:
            _server.set_startup_error(detail)
        logger.exception("看板启动失败: %s", exc)
        raise


if __name__ == "__main__":
    run_dashboard()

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
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

import qrcode
from aiohttp import ClientSession
from PIL import ImageTk
from . import config
from . import icons as icon_set
from . import single_instance
from .core.audio_bridge import clear_recordings as clear_recording_files, list_recording_files
from .core.platform.base import parse_combo
from .core.platform.factory import default_wechat_hotkey
from .server import bind_tls, create_app, server_of
from .version import APP_VERSION as _APP_VERSION


COLORS = {
    "canvas": "#0A0B0E",
    "base": "#121417",
    "surface": "#1C1F24",
    "panel": "#15181D",
    "hover": "#252930",
    "border": "#2A2F36",
    "border_strong": "#343B45",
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
APP_VERSION = f"v{_APP_VERSION}"


class Card(tk.Frame):
    """看板卡片容器：深色表面 + 细描边 + Lucide 标题图标。"""

    def __init__(self, parent: tk.Widget, title: str, icon: str = "circle",
                 **kwargs: Any) -> None:
        super().__init__(parent, bg=COLORS["surface"], highlightbackground=COLORS["border"],
                         highlightthickness=1, **kwargs)
        head = tk.Frame(self, bg=COLORS["surface"])
        head.pack(fill="x", padx=16, pady=(12, 8))
        photo = ImageTk.PhotoImage(icon_set.render_pillow(icon, size=15, color=COLORS["text_secondary"]))
        self._title_icon = tk.Label(head, bg=COLORS["surface"], image=photo)
        self._title_icon.image = photo  # type: ignore[attr-defined]
        self._title_icon.pack(side="left", padx=(0, 8))
        self.title = tk.Label(head, text=title, bg=COLORS["surface"], fg=COLORS["text"],
                              font=(FONT_SANS, 10, "bold"), anchor="w")
        self.title.pack(side="left")
        self.body = tk.Frame(self, bg=COLORS["surface"], **kwargs)
        self.body.pack(fill="both", expand=True, padx=16, pady=(0, 10))


class VobeDashboard:
    """Tkinter 桌面看板，异步线程内运行 aiohttp 服务。"""

    def __init__(self, cfg: dict, logger: logging.Logger, bootstrap_app: Any = None,
                 show_event: Any = None) -> None:
        self.cfg = cfg
        self.logger = logger
        self._bootstrap_app = bootstrap_app
        self._show_event = show_event
        self._ui_events: queue.Queue[str] = queue.Queue()
        self._log_queue: queue.Queue[str] = queue.Queue(maxsize=1000)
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
        self.root.title("VOBE 状态看板")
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

    def _tray_toggle_text(self, item: Any = None) -> str:
        """托盘菜单文本随主界面显隐状态动态变化（右键打开前由 update_menu 刷新）。"""
        return "隐藏主界面" if self._main_window_visible else "显示主界面"

    def _tray_toggle_action(self, icon: Any = None, item: Any = None) -> None:
        # 托盘线程只投递事件，真正的 Tk 显示/隐藏动作在主线程执行。
        self._ui_events.put("toggle")

    def _start_tray(self) -> None:
        """启动系统托盘图标：左键/双击切换主界面显隐，右键菜单按状态显示“隐藏/显示主界面”。"""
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
                    self._tray_toggle_text,
                    self._tray_toggle_action,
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
            self.append_log("主界面已隐藏至系统托盘，服务保持运行")
            try:
                self._tray.notify("VOBE 仍在后台运行，可从系统托盘重新打开主界面。", "VOBE")
            except Exception:
                pass
            return
        try:
            self.root.iconify()
        except Exception:
            pass
        self._set_main_window_visible(False)
        self.append_log("当前环境未启用系统托盘，主界面已最小化到任务栏")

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
        self.style.configure("TFrame", background=COLORS["base"])

    def _build_layout(self) -> None:
        self._build_topbar()

        # 先占用底部日志抽屉（side=bottom），再让中间主体填充剩余空间。
        self._build_log_bar()

        body = tk.Frame(self.root, bg=COLORS["base"], padx=20, pady=14)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=0, minsize=280)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        self._body = body

        self._build_left_card(body)
        self._build_right_panel(body)

    def _build_topbar(self) -> None:
        topbar = tk.Frame(self.root, bg=COLORS["topbar"], height=56)
        topbar.pack(side="top", fill="x")
        topbar.pack_propagate(False)

        brand = tk.Frame(topbar, bg=COLORS["topbar"])
        brand.pack(side="left", padx=24)
        logo = self._icon(brand, "audio-lines", 20, COLORS["cyan"], COLORS["topbar"])
        logo.pack(side="left", padx=(0, 10))
        tk.Label(brand, text="VOBE", bg=COLORS["topbar"], fg=COLORS["text"],
                 font=(FONT_SANS, 17, "bold")).pack(side="left")
        self._svc_dot = self._icon(brand, "circle", 9, COLORS["green"], COLORS["topbar"], stroke=3.0)
        self._svc_dot.pack(side="left", padx=(18, 6))
        self.service_label = tk.Label(brand, text="服务运行中", bg=COLORS["topbar"],
                                      fg=COLORS["green"], font=(FONT_SANS, 10))
        self.service_label.pack(side="left")

        meta = tk.Frame(topbar, bg=COLORS["topbar"])
        meta.pack(side="right", padx=24)

        plat_chip = tk.Frame(meta, bg=COLORS["hover"])
        plat_chip.pack(side="right")
        self._plat_icon = self._icon(plat_chip, "monitor", 13, COLORS["text_secondary"], COLORS["hover"])
        self._plat_icon.pack(side="left", padx=(10, 6), pady=5)
        self.platform_label = tk.Label(plat_chip, text="--", bg=COLORS["hover"],
                                       fg=COLORS["text"], font=(FONT_SANS, 9))
        self.platform_label.pack(side="left", padx=(0, 10), pady=5)

        tk.Label(meta, text=APP_VERSION, bg=COLORS["topbar"], fg=COLORS["text_secondary"],
                 font=(FONT_MONO, 10)).pack(side="right", padx=14)

        self.hide_btn = self._icon_button(
            meta, "隐藏主界面", "eye-off", self.hide_main_window,
            fg=COLORS["text"], bg=COLORS["hover"], size=12,
        )
        self.hide_btn.pack(side="right", padx=(0, 12), pady=10)

    def _build_left_card(self, body: tk.Frame) -> None:
        left = Card(body, "扫码连接入口", icon="qr-code")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 16))

        # 二维码白底容器随左侧卡片剩余空间自适应伸缩，QR 在容器内居中并按整数模块栅格绘制。
        qr_frame = tk.Frame(left.body, bg="#FFFFFF", highlightthickness=0)
        qr_frame.pack(fill="both", expand=True, pady=(0, 14))
        self.qr_canvas = tk.Canvas(qr_frame, width=200, height=200, bg="#FFFFFF",
                                   highlightthickness=0, bd=0)
        self.qr_canvas.pack(fill="both", expand=True, padx=8, pady=8)
        self.qr_canvas.bind("<Configure>", self._on_qr_configure)

        url_row = tk.Frame(left.body, bg=COLORS["panel"], highlightbackground=COLORS["border"],
                           highlightthickness=1)
        url_row.pack(fill="x", pady=(0, 12))
        self._url_icon = self._icon(url_row, "link", 13, COLORS["text_secondary"], COLORS["panel"])
        self._url_icon.pack(side="left", padx=(10, 6), pady=10)
        self.url_label = tk.Label(url_row, text="--", bg=COLORS["panel"], fg=COLORS["text"],
                                  font=(FONT_MONO, 10))
        self.url_label.pack(side="left", pady=10)
        self.open_btn = self._icon_button(url_row, "打开", "external-link", self.open_url,
                                          fg=COLORS["cyan"], bg=COLORS["hover"], size=12)
        self.open_btn.pack(side="right", padx=(0, 8), pady=6)
        self.copy_btn = self._icon_button(url_row, "复制", "copy", self.copy_url,
                                          fg=COLORS["cyan"], bg=COLORS["hover"], size=12)
        self.copy_btn.pack(side="right", padx=(0, 6), pady=6)

        pair_box = tk.Frame(left.body, bg="#101B1F", highlightbackground=COLORS["cyan"],
                            highlightthickness=1)
        pair_box.pack(fill="x", pady=(0, 12))
        pair_head = tk.Frame(pair_box, bg="#101B1F")
        pair_head.pack(fill="x", padx=12, pady=(8, 2))
        pk = self._icon(pair_head, "key-round", 12, COLORS["text_secondary"], "#101B1F")
        pk.pack(side="left", padx=(0, 6))
        tk.Label(pair_head, text="6 位配对码 · 鉴权用", bg="#101B1F", fg=COLORS["text_secondary"],
                 font=(FONT_SANS, 10)).pack(side="left")
        self.rotate_pair_btn = self._icon_button(
            pair_head, "更换配对码", "refresh-cw", self.change_pair_code,
            fg=COLORS["cyan"], bg=COLORS["hover"], size=11)
        self.rotate_pair_btn.pack(side="right")
        self.pair_label = tk.Label(pair_box, text="------", bg="#101B1F", fg=COLORS["cyan"],
                                   font=(FONT_MONO, 24, "bold"))
        self.pair_label.pack(pady=(0, 10))

        nic_row = tk.Frame(left.body, bg=COLORS["surface"])
        nic_row.pack(anchor="w")
        nk = self._icon(nic_row, "wifi", 13, COLORS["text_secondary"], COLORS["surface"])
        nk.pack(side="left", padx=(0, 6))
        self.nic_label = tk.Label(nic_row, text="当前网卡：--", bg=COLORS["surface"],
                                  fg=COLORS["text_secondary"], font=(FONT_MONO, 10), anchor="w")
        self.nic_label.pack(side="left")

    def _build_right_panel(self, body: tk.Frame) -> None:
        right = tk.Frame(body, bg=COLORS["base"])
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(1, weight=1)

        monitor = Card(right, "实时链路监控", icon="activity")
        monitor.pack(fill="x", pady=(0, 16))
        metrics = tk.Frame(monitor.body, bg=COLORS["surface"])
        metrics.pack(fill="x")
        metrics.columnconfigure((0, 1, 2), weight=1, uniform="metric")

        self.conn_value, self.conn_sub, self.conn_dot = self._metric_card(
            metrics, 0, "手机端连接状态", "smartphone")
        self.audio_value, self.audio_sub, self.audio_dot = self._metric_card(
            metrics, 1, "音频上行状态", "audio-lines")
        self.last_value, self.last_sub, self.last_dot = self._metric_card(
            metrics, 2, "最近键鼠指令", "keyboard")

        route = tk.Frame(monitor.body, bg=COLORS["surface"])
        route.pack(fill="x", pady=(10, 0))
        route.columnconfigure((0, 1), weight=1, uniform="route")
        self.output_device_label = self._route_card(
            route, 0, "输出设备（送往声卡播放端）", "speaker")
        self.input_mic_label = self._route_card(
            route, 1, "输入法麦克风（系统当前默认输入）", "mic")

        self._build_driver_card(right)

        config_card = Card(right, "快捷配置（config.json）", icon="sliders-horizontal")
        config_card.pack(fill="x")
        grid = tk.Frame(config_card.body, bg=COLORS["surface"])
        grid.pack(fill="x")
        grid.columnconfigure((0, 1), weight=1)
        self.sensitivity_label = self._config_row(grid, 0, 0, "鼠标灵敏度", "范围 0.2 - 3.0", "gauge")
        self.hotkey_label = self._hotkey_row(grid, 0, 1)
        self.save_label = self._save_row(grid, 1, 0)
        self.device_label = self._config_row(grid, 1, 1, "默认麦克风切换", "一期默认关闭", "mic")

    def _metric_card(self, parent: tk.Frame, col: int, title: str,
                     icon: str) -> tuple[tk.Label, tk.Label, tk.Label]:
        card = tk.Frame(parent, bg=COLORS["panel"], highlightbackground=COLORS["border"],
                        highlightthickness=1, padx=12, pady=9)
        card.grid(row=0, column=col, sticky="nsew", padx=(0, 10) if col < 2 else 0)
        head = tk.Frame(card, bg=COLORS["panel"])
        head.pack(anchor="w", fill="x")
        ic = self._icon(head, icon, 13, COLORS["text_secondary"], COLORS["panel"])
        ic.pack(side="left", padx=(0, 6))
        tk.Label(head, text=title, bg=COLORS["panel"], fg=COLORS["text_secondary"],
                 font=(FONT_SANS, 9)).pack(side="left")
        value_row = tk.Frame(card, bg=COLORS["panel"])
        value_row.pack(anchor="w", pady=(8, 0))
        dot = tk.Label(value_row, bg=COLORS["panel"])
        dot.pack(side="left", padx=(0, 6))
        value = tk.Label(value_row, text="—", bg=COLORS["panel"], fg=COLORS["text"],
                         font=(FONT_SANS, 13, "bold"))
        value.pack(side="left")
        sub = tk.Label(card, text="", bg=COLORS["panel"], fg=COLORS["text_secondary"],
                       font=(FONT_MONO, 9))
        sub.pack(anchor="w", pady=(6, 0))
        return value, sub, dot

    def _route_card(self, parent: tk.Frame, col: int, title: str,
                    icon: str) -> tk.Label:
        """实时链路监控底部的音频去向信息条：左列输出设备，右列输入法麦克风。"""
        card = tk.Frame(parent, bg=COLORS["panel"], highlightbackground=COLORS["border"],
                        highlightthickness=1, padx=10, pady=6)
        card.grid(row=0, column=col, sticky="nsew", padx=(0, 10) if col == 0 else 0)
        head = tk.Frame(card, bg=COLORS["panel"])
        head.pack(anchor="w", fill="x")
        self._icon(head, icon, 11, COLORS["text_secondary"], COLORS["panel"]).pack(
            side="left", padx=(0, 6))
        tk.Label(head, text=title, bg=COLORS["panel"], fg=COLORS["text_secondary"],
                 font=(FONT_SANS, 8)).pack(side="left")
        value = tk.Label(card, text="—", bg=COLORS["panel"], fg=COLORS["cyan"],
                         font=(FONT_MONO, 9, "bold"), anchor="w")
        value.pack(anchor="w", fill="x", pady=(3, 0))
        return value

    @staticmethod
    def _format_audio_routing(routing: dict[str, Any] | None,
                              audio_cfg: dict[str, Any] | None) -> tuple[str, str]:
        """把 /api/local/status 的 audio_routing 转成看板两列文案。

        - 输出设备：优先实时输出已解析到的真实设备名，未启动时显示配置关键字并标注状态；
        - 输入法麦克风：优先系统当前默认输入（输入法实际取音来源），读取失败回退配置关键字。
        """
        routing = routing or {}
        audio_cfg = audio_cfg or {}
        out_kw = str(routing.get("output_keyword")
                     or audio_cfg.get("output_device_keyword") or "").strip()
        out_dev = str(routing.get("output_device") or "").strip()
        enabled = routing.get("output_enabled", audio_cfg.get("rt_output_enabled", True))
        err = str(routing.get("output_error") or "").strip()
        if err:
            out_text = f"{out_dev or out_kw or '未配置'}（不可用）"
        elif enabled is False:
            out_text = f"{out_kw or out_dev or '未配置'}（输出关闭）"
        else:
            out_text = out_dev or out_kw or "未配置"

        in_kw = str(routing.get("input_keyword")
                    or audio_cfg.get("input_device_keyword") or "").strip()
        current_in = str(routing.get("current_input") or "").strip()
        if current_in:
            in_text = current_in
        elif in_kw:
            in_text = f"{in_kw}（配置）"
        else:
            in_text = "未识别"
        return out_text, in_text

    @staticmethod
    def _shorten_device_name(text: str, limit: int = 34) -> str:
        return text if len(text) <= limit else text[:limit - 1] + "…"

    def _config_row(self, parent: tk.Frame, row: int, col: int, label: str, sub: str,
                    icon: str = "circle") -> tk.Label:
        card = tk.Frame(parent, bg=COLORS["panel"], highlightbackground=COLORS["border"],
                        highlightthickness=1, padx=12, pady=9)
        card.grid(row=row, column=col, sticky="nsew",
                  pady=(0, 8) if row == 0 else 0, padx=(0, 10) if col == 0 else 0)
        head = tk.Frame(card, bg=COLORS["panel"])
        head.pack(anchor="w", fill="x")
        ic = self._icon(head, icon, 13, COLORS["text_secondary"], COLORS["panel"])
        ic.pack(side="left", padx=(0, 6))
        tk.Label(head, text=label, bg=COLORS["panel"], fg=COLORS["text"],
                 font=(FONT_SANS, 11)).pack(side="left")
        tk.Label(card, text=sub, bg=COLORS["panel"], fg=COLORS["text_secondary"],
                 font=(FONT_SANS, 9)).pack(anchor="w", pady=(3, 0))
        value = tk.Label(card, text="--", bg=COLORS["panel"], fg=COLORS["cyan"],
                         font=(FONT_MONO, 11, "bold"))
        value.pack(anchor="e")
        return value

    def _save_row(self, parent: tk.Frame, row: int, col: int) -> tk.Label:
        """快捷配置区：音频本地落盘调试开关（默认关闭，仅调试时手动开启）。"""
        card = tk.Frame(parent, bg=COLORS["panel"], highlightbackground=COLORS["border"],
                        highlightthickness=1, padx=12, pady=9)
        card.grid(row=row, column=col, sticky="nsew",
                  pady=(0, 8) if row == 0 else 0, padx=(0, 10) if col == 0 else 0)
        head = tk.Frame(card, bg=COLORS["panel"])
        head.pack(anchor="w", fill="x")
        ic = self._icon(head, "save", 13, COLORS["text_secondary"], COLORS["panel"])
        ic.pack(side="left", padx=(0, 6))
        tk.Label(head, text="音频本地落盘", bg=COLORS["panel"], fg=COLORS["text"],
                 font=(FONT_SANS, 11)).pack(side="left")
        self.save_btn = tk.Button(
            head, text="开启落盘", command=self.toggle_save, bg=COLORS["hover"],
            fg=COLORS["cyan"], activebackground=COLORS["hover"], activeforeground=COLORS["cyan"],
            relief="flat", bd=0, padx=8, pady=1, cursor="hand2", font=(FONT_SANS, 9))
        self.save_btn.pack(side="right")
        # 第二行：左侧提示，右侧“清空落盘”按钮与上方落盘开关右对齐。
        action_row = tk.Frame(card, bg=COLORS["panel"])
        action_row.pack(fill="x", pady=(4, 0))
        self.save_hint = tk.Label(action_row, text="调试用 · 默认关闭", bg=COLORS["panel"],
                                  fg=COLORS["text_secondary"], font=(FONT_SANS, 9))
        self.save_hint.pack(side="left", anchor="w")
        self.clear_save_btn = tk.Button(
            action_row, text="清空落盘", command=self.clear_recordings, bg=COLORS["hover"],
            fg=COLORS["text_secondary"], activebackground=COLORS["hover"],
            activeforeground=COLORS["red"], relief="flat", bd=0, padx=8, pady=1,
            cursor="hand2", font=(FONT_SANS, 9))
        self.clear_save_btn.pack(side="right")
        value = tk.Label(card, text="已关闭", bg=COLORS["panel"], fg=COLORS["text_disabled"],
                         font=(FONT_MONO, 11, "bold"))
        value.pack(anchor="e", pady=(2, 0))
        return value

    def _apply_save_enabled_ui(self, enabled: bool) -> None:
        """同步“音频本地落盘”卡片的按钮、提示与状态文字。"""
        if enabled:
            self.save_label.configure(text="已开启", fg=COLORS["amber"])
            self.save_hint.configure(text=f"调试落盘 · 写入 {self.cfg.get('audio', {}).get('save_path', 'recordings')}/")
            self.save_btn.configure(text="关闭落盘", fg=COLORS["red"], activeforeground=COLORS["red"])
        else:
            self.save_label.configure(text="已关闭", fg=COLORS["text_disabled"])
            self.save_hint.configure(text="调试用 · 默认关闭")
            self.save_btn.configure(text="开启落盘", fg=COLORS["cyan"], activeforeground=COLORS["cyan"])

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
            self.append_log(f"切换音频本地落盘失败: {exc}")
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
            self.append_log(f"调试落盘已开启：下一次开始收音时写入 {save_path}/；调试结束请手动关闭")
        else:
            self.append_log("音频本地落盘已关闭（仅实时输出与上行统计）")

    @staticmethod
    def _fmt_bytes(size: int) -> str:
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size / 1024 / 1024:.2f} MB"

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
            self.append_log(f"落盘目录为空：{save_path}/")
            messagebox.showinfo("清空本地音频落盘", f"落盘目录为空，无需清空：\n{save_dir}",
                                parent=self.root)
            return
        total_bytes = 0
        for path in pending:
            try:
                total_bytes += path.stat().st_size
            except OSError:
                pass
        active_note = f"\n\n当前正在写入的文件将保留：{active}" if active else ""
        if not messagebox.askyesno(
            "清空本地音频落盘",
            f"确定要清空 {total_files} 个音频文件吗？\n"
            f"目录：{save_dir}\n"
            f"释放空间：约 {self._fmt_bytes(total_bytes)}\n"
            f"此操作不可恢复。{active_note}",
            parent=self.root,
        ):
            return
        try:
            if self._server is not None:
                result = self._server.clear_recordings()
            else:
                result = clear_recording_files(save_dir, keep={active} if active else None)
        except Exception as exc:
            self.append_log(f"清空本地落盘失败: {exc}")
            messagebox.showwarning("清空失败", f"清空本地音频落盘失败：\n{exc}", parent=self.root)
            return
        deleted = int(result.get("deleted", 0))
        freed = int(result.get("freed", 0))
        failed = list(result.get("failed", []))
        kept = list(result.get("kept", []))
        self.append_log(f"清空本地音频落盘：删除 {deleted} 个，释放 {self._fmt_bytes(freed)}"
                        + (f"，失败 {len(failed)} 个" if failed else "")
                        + (f"，保留 {kept[0]}" if kept else ""))
        lines = [f"已删除 {deleted} 个音频文件，释放 {self._fmt_bytes(freed)}。",
                 f"目录：{save_dir}"]
        if kept:
            lines.append(f"正在写入的文件已保留：{kept[0]}")
        if failed:
            lines.append(f"有 {len(failed)} 个文件未能删除：{', '.join(failed[:3])}")
            messagebox.showwarning("清空未全部完成", "\n".join(lines), parent=self.root)
        else:
            messagebox.showinfo("清空完成", "\n".join(lines), parent=self.root)

    _DRIVER_STATES = {
        "ready": (COLORS["green"], "已就绪"),
        "partial": (COLORS["amber"], "部分匹配"),
        "missing": (COLORS["red"], "未安装"),
        "unsupported": (COLORS["text_disabled"], "平台不支持"),
    }
    _PLATFORM_TAGS = {"windows": "Windows", "macos": "macOS", "linux": "Linux"}
    _DIAG_PLATFORM_TAGS = {"windows": "Win", "macos": "macOS", "linux": "Linux"}
    _DIAG_STATE_COLORS = {
        "ok": COLORS["green"],
        "warn": COLORS["amber"],
        "error": COLORS["red"],
        "off": COLORS["text_disabled"],
        "info": COLORS["cyan"],
    }

    def _build_driver_card(self, parent: tk.Frame) -> None:
        """本地驱动卡片：只展示当前平台的声卡桥接组件状态。"""
        card = Card(parent, "本地驱动 · 声卡桥接", icon="hard-drive-download")
        card.pack(fill="x", pady=(0, 16))
        row = tk.Frame(card.body, bg=COLORS["panel"], highlightbackground=COLORS["border"],
                       highlightthickness=1)
        row.pack(fill="x")
        left = tk.Frame(row, bg=COLORS["panel"])
        left.pack(side="left", fill="x", expand=True, padx=12, pady=12)
        self.driver_icon = tk.Label(left, bg=COLORS["panel"])
        self.driver_icon.pack(side="left", padx=(0, 12))
        self._driver_icon_photo = self._render_icon_photo("headphones", 22, COLORS["cyan"])
        self.driver_icon.configure(image=self._driver_icon_photo)
        col = tk.Frame(left, bg=COLORS["panel"])
        col.pack(side="left", fill="x")
        self.driver_name_label = tk.Label(col, text="—", bg=COLORS["panel"], fg=COLORS["text"],
                                          font=(FONT_SANS, 12, "bold"), anchor="w")
        self.driver_name_label.pack(anchor="w")
        self.driver_sub_label = tk.Label(col, text="", bg=COLORS["panel"], fg=COLORS["text_secondary"],
                                         font=(FONT_MONO, 9), anchor="w", wraplength=320)
        self.driver_sub_label.pack(anchor="w", pady=(2, 0))
        right_col = tk.Frame(row, bg=COLORS["panel"])
        right_col.pack(side="right", padx=(0, 12))
        badge_row = tk.Frame(right_col, bg=COLORS["panel"])
        badge_row.pack(anchor="e")
        self.driver_badge_dot = tk.Label(badge_row, bg=COLORS["panel"])
        self.driver_badge_dot.pack(side="left", padx=(0, 6))
        self.driver_badge = tk.Label(badge_row, text="", bg=COLORS["panel"],
                                     font=(FONT_SANS, 11, "bold"))
        self.driver_badge.pack(side="left")
        self.driver_action = tk.Frame(right_col, bg=COLORS["panel"])
        self.driver_action.pack(anchor="e", pady=(8, 0))
        self.driver_hint_label = tk.Label(card.body, text="", bg=COLORS["surface"],
                                          fg=COLORS["text_secondary"], font=(FONT_SANS, 9),
                                          anchor="w", wraplength=560, justify="left")
        self.driver_hint_label.pack(anchor="w", pady=(10, 0))

    def _hotkey_row(self, parent: tk.Frame, row: int, col: int) -> tk.Label:
        """快捷配置区：语音输入法热键选项，点击卡片弹出编辑框热修改。"""
        card = tk.Frame(parent, bg=COLORS["panel"], highlightbackground=COLORS["cyan"],
                        highlightthickness=1, padx=12, pady=9)
        card.grid(row=row, column=col, sticky="nsew",
                  pady=(0, 8) if row == 0 else 0, padx=(0, 10) if col == 0 else 0)
        head = tk.Frame(card, bg=COLORS["panel"])
        head.pack(anchor="w", fill="x")
        ic = self._icon(head, "audio-lines", 13, COLORS["cyan"], COLORS["panel"])
        ic.pack(side="left", padx=(0, 6))
        title = tk.Label(head, text="语音输入法热键", bg=COLORS["panel"], fg=COLORS["text"],
                         font=(FONT_SANS, 11))
        title.pack(side="left")
        hint = tk.Label(card, text="点击修改 · 保存即生效", bg=COLORS["panel"],
                        fg=COLORS["text_secondary"], font=(FONT_SANS, 9))
        hint.pack(anchor="w", pady=(3, 0))
        value = tk.Label(card, text="--", bg=COLORS["panel"], fg=COLORS["cyan"],
                         font=(FONT_MONO, 11, "bold"))
        value.pack(anchor="e")
        for widget in (card, head, ic, title, hint, value):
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
        """底部双抽屉：诊断日志与链路自检各自独立可向下展开，标题栏只保留切换按钮与摘要计数。"""
        dash = self.cfg.get("dashboard", {}) or {}
        self._log_collapsed = bool(dash.get("log_collapsed", True))
        self._strip_collapsed = bool(dash.get("selfcheck_collapsed", True))
        self._pill_cache: dict[str, dict[str, Any]] = {}
        self._tooltip: tk.Toplevel | None = None

        log_box = tk.Frame(self.root, bg=COLORS["log"])
        log_box.pack(side="bottom", fill="x")

        bar = tk.Frame(log_box, bg=COLORS["log"])
        bar.pack(fill="x", padx=24, pady=(10, 0))

        self._log_toggle = self._make_drawer_toggle(
            bar, "scroll-text", "诊断日志", self._log_collapsed, self._toggle_log_drawer)
        self._log_toggle["frame"].pack(side="left", padx=(0, 26))
        self._strip_toggle = self._make_drawer_toggle(
            bar, "list-checks", "链路自检", self._strip_collapsed, self._toggle_selfcheck_drawer)
        self._strip_toggle["frame"].pack(side="left")

        summary = tk.Frame(bar, bg=COLORS["log"])
        summary.pack(side="right")
        self._sum_error = self._sum_item(summary, "0 异常", COLORS["red"])
        self._sum_warn = self._sum_item(summary, "0 告警", COLORS["amber"])
        self._sum_ok = self._sum_item(summary, "0 正常", COLORS["green"])

        # ---- 诊断日志展开页 ----
        self._log_body = tk.Frame(log_box, bg=COLORS["log"])
        self.log_text = tk.Text(self._log_body, bg=COLORS["log"], fg=COLORS["text_secondary"],
                                font=(FONT_MONO, 10), relief="flat", wrap="word", height=2)
        self.log_text.pack(fill="x", padx=24, pady=(8, 0))
        self.log_text.configure(state="disabled")
        # 原先跟在“诊断日志”按钮右侧的提示信息，移到展开页左下角。
        self._log_hint = tk.Label(
            self._log_body, text="已过滤高频 mouse_move 坐标", bg=COLORS["log"],
            fg=COLORS["text_secondary"], font=(FONT_SANS, 9), anchor="w")
        self._log_hint.pack(fill="x", padx=24, pady=(6, 10))

        # ---- 链路自检展开页 ----
        self._strip_body = tk.Frame(log_box, bg=COLORS["log"])
        tk.Label(self._strip_body, text="悬停查看详情 · 仅观测不阻断主流程", bg=COLORS["log"],
                 fg=COLORS["text_secondary"], font=(FONT_SANS, 9),
                 anchor="w").pack(fill="x", padx=24, pady=(10, 0))
        self._strip_grid = tk.Frame(self._strip_body, bg=COLORS["log"])
        self._strip_grid.pack(fill="x", padx=24, pady=(8, 10))

        # 两个抽屉主体初始都不加入布局；展开时由 _open_drawer 向下撑高窗口，避免挤压上部面板。

    def _make_drawer_toggle(self, parent: tk.Widget, icon_key: str, title: str,
                            collapsed: bool, command: Any) -> dict[str, Any]:
        """创建一个底部抽屉切换按钮：左侧箭头 + 图标 + 标题，整块可点击。"""
        frame = tk.Frame(parent, bg=COLORS["log"])
        arrow = self._icon(
            frame, "chevron-right" if collapsed else "chevron-down",
            16, COLORS["text_secondary"], COLORS["log"])
        arrow.pack(side="left")
        icon = self._icon(frame, icon_key, 15, COLORS["text_secondary"], COLORS["log"])
        icon.pack(side="left", padx=(6, 0))
        label = tk.Label(frame, text=title, bg=COLORS["log"], fg=COLORS["text"],
                         font=(FONT_SANS, 10, "bold"))
        label.pack(side="left", padx=(6, 0))
        for widget in (frame, arrow, icon, label):
            try:
                widget.configure(cursor="hand2")
            except Exception:
                pass
            widget.bind("<Button-1>", lambda _e, cmd=command: cmd())
        return {"frame": frame, "arrow": arrow, "icon": icon, "title": label}

    def _update_toggle_arrow(self, toggle: dict[str, Any], collapsed: bool) -> None:
        photo = self._render_icon_photo(
            "chevron-right" if collapsed else "chevron-down", 16, COLORS["text_secondary"])
        toggle["arrow"].configure(image=photo)
        toggle["arrow"].image = photo  # type: ignore[attr-defined]

    def _pack_drawer_body(self, body: tk.Frame) -> None:
        """按固定顺序放置抽屉主体：诊断日志始终在链路自检上方。"""
        if body is self._log_body and self._strip_body.winfo_manager():
            body.pack(fill="x", expand=False, before=self._strip_body)
        else:
            body.pack(fill="x", expand=False)

    def _on_root_configure(self, event: Any) -> None:
        """记录窗口实际高度（用户手动缩放后同步目标高度，避免后续抽屉切换跳变）。"""
        try:
            if event.widget is self.root and self.root.state() == "normal":
                self._window_target_height = int(event.height)
        except Exception:
            pass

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
            self.append_log(f"调整窗口高度失败: {exc}")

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

    def _sum_item(self, parent: tk.Frame, text: str, color: str) -> tk.Label:
        """抽屉头部的统计项：圆点位图 + 计数文本。"""
        box = tk.Frame(parent, bg=COLORS["log"])
        box.pack(side="right", padx=(12, 0))
        dot = tk.Label(box, bg=COLORS["log"], image=self._dot_photo(color, 7))
        dot.pack(side="left", padx=(0, 5))
        lbl = tk.Label(box, text=text, bg=COLORS["log"], fg=color, font=(FONT_SANS, 9))
        lbl.pack(side="left")
        return lbl

    def _save_drawer_state(self, key: str, collapsed: bool) -> None:
        try:
            self.cfg.setdefault("dashboard", {})[key] = collapsed
            config.save_config(self.cfg)
        except Exception as exc:
            self.append_log(f"日志折叠偏好保存失败: {exc}")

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
        try:
            self.render_status()
        except Exception as exc:
            # 渲染异常不能中断轮询，否则配对码轮换后二维码/界面会停在旧快照。
            self.logger.exception("看板状态渲染异常")
            err_text = f"看板状态渲染异常: {exc}"
            if getattr(self, "_last_render_error", "") != err_text:
                self._last_render_error = err_text
                self.append_log(err_text)
        else:
            self._last_render_error = ""
        finally:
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
        pair_code = str(self.status.get("pair_code", "------"))
        override = getattr(self, "_pair_code_override", None)
        if override:
            # 刚点击“更换配对码”时，避免队列里迟到的旧状态快照把看板短暂刷回旧码。
            if pair_code == override:
                self._pair_code_override = None
            else:
                pair_code = override
        self.pair_label.configure(text=pair_code)
        self.platform_label.configure(
            text=str(self.status.get("platform_display") or self.status.get("platform", "unknown"))
        )
        self.nic_label.configure(text=f"当前网卡：{ip}")
        qr_url = f"{url}?code={pair_code}" if pair_code and pair_code != "------" else url
        self._render_qrcode(qr_url)

        connected = int(self.status.get("connected", 0)) > 0
        if connected:
            self.conn_value.configure(text="已连接", fg=COLORS["green"])
            self.conn_dot.configure(image=self._dot_photo(COLORS["green"], 9))
            self.conn_sub.configure(text=f"{ip} · {self.status.get('session_uptime', '本次会话')}")
        else:
            self.conn_value.configure(text="未连接", fg=COLORS["red"])
            self.conn_dot.configure(image=self._dot_photo(COLORS["red"], 9))
            self.conn_sub.configure(text="等待手机接入")

        stats = self.status.get("audio", {}).get("stats", {})
        frames = int(stats.get("frames", 0))
        uplink = self.status.get("audio_uplink", {}) or {}
        audio_active = bool(uplink.get("active", stats.get("active", False)))
        if audio_active:
            self.audio_value.configure(text="采集中", fg=COLORS["amber"])
            self.audio_dot.configure(image=self._dot_photo(COLORS["amber"], 9))
        else:
            self.audio_value.configure(text="待机", fg=COLORS["text_disabled"])
            self.audio_dot.configure(image=self._dot_photo(COLORS["text_disabled"], 9))
        self.audio_sub.configure(text=f"WebM/Opus · {frames} 分片")
        out_text, in_text = self._format_audio_routing(
            self.status.get("audio_routing"), self.status.get("audio") or {})
        self.output_device_label.configure(
            text=self._shorten_device_name(out_text, 30),
            fg=COLORS["text_disabled"] if "输出关闭" in out_text else COLORS["cyan"])
        self.input_mic_label.configure(
            text=self._shorten_device_name(in_text, 30),
            fg=COLORS["amber"] if "未识别" in in_text else COLORS["cyan"])

        cert_error = self.status.get("cert_error")
        if cert_error:
            self.append_log(f"证书生成失败: {cert_error}")
        self.last_value.configure(text=str(self.status.get("last_instruction", "—")))
        self.last_dot.configure(image=self._dot_photo(COLORS["cyan"], 9))
        self.last_sub.configure(text=self.status.get("last_instruction_time") or "暂无记录")

        mouse = self.status.get("mouse", {})
        self.sensitivity_label.configure(text=f"{float(mouse.get('sensitivity', 1.0)):.1f}x")
        ime = self.status.get("ime", {})
        hotkey_text = self._describe_hotkey(ime)
        self.hotkey_label.configure(text=hotkey_text,
                                    fg=COLORS["text_disabled"] if hotkey_text == "未启用" else COLORS["cyan"])
        save_enabled = bool(self.status.get("audio", {}).get("save_enabled"))
        override = getattr(self, "_save_enabled_override", None)
        if override is not None:
            if save_enabled == override:
                self._save_enabled_override = None
            else:
                save_enabled = override
        self._apply_save_enabled_ui(save_enabled)
        default_input = self.status.get("default_input", {})
        if default_input.get("switched"):
            self.device_label.configure(text="已切换", fg=COLORS["green"])
        elif default_input.get("enabled"):
            self.device_label.configure(text="待切换", fg=COLORS["amber"])
        else:
            self.device_label.configure(text="关闭", fg=COLORS["cyan"])

        self.render_driver(self.status.get("audio_driver") or {})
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
            self.append_log(f"二维码已生成: {url}")
        except Exception as exc:
            self.append_log(f"二维码生成失败: {exc}")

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
        dark = "#111827"
        offset = origin_x + 2 * cell
        top = origin_y + 2 * cell
        for row, line in enumerate(matrix):
            y0 = top + row * cell
            for col, on in enumerate(line):
                if on:
                    x0 = offset + col * cell
                    self.qr_canvas.create_rectangle(
                        x0, y0, x0 + cell, y0 + cell, fill=dark, outline=dark)

    def copy_url(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(self.url_label.cget("text"))
        self.copy_btn.configure(text="已复制")
        self.root.after(1200, lambda: self.copy_btn.configure(text="复制"))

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
            self.append_log(f"更换配对码失败: {exc}")
            return
        self.cfg["pair_code"] = new_code
        self._pair_code_override = new_code
        if isinstance(self.status, dict):
            self.status["pair_code"] = new_code
        self.pair_label.configure(text=new_code)
        self.append_log(f"配对码已更换为 {new_code}（新连接生效，已连接设备保持）")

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

        matched = self._compact_names(driver.get("matched") or [])
        endpoints = self._compact_names(driver.get("endpoints") or [])
        if matched:
            sub_text = "端点：" + matched
        else:
            sub_text = "期望端点：" + endpoints
        self.driver_sub_label.configure(text=sub_text)

        state = str(driver.get("state") or "missing")
        color, text = self._DRIVER_STATES.get(state, self._DRIVER_STATES["missing"])
        self.driver_badge.configure(text=text, fg=color)
        self.driver_badge_dot.configure(image=self._dot_photo(color, 9))

        for widget in self.driver_action.winfo_children():
            widget.destroy()

        uninstall = driver.get("uninstall") or {}
        guide_url = driver.get("guide_url")
        guide_cmd = driver.get("guide_cmd")

        if state == "ready" and uninstall.get("supported"):
            if uninstall.get("kind") == "command":
                self._icon_button(
                    self.driver_action, uninstall.get("label") or "复制卸载命令", "copy",
                    lambda: self.copy_uninstall_cmd(driver),
                    fg=COLORS["cyan"], bg=COLORS["hover"], size=12,
                ).pack(side="right")
            else:
                self._icon_button(
                    self.driver_action, uninstall.get("label") or "卸载", "trash-2",
                    self.confirm_uninstall_driver,
                    fg=COLORS["red"], bg=COLORS["hover"], size=12,
                ).pack(side="right")
        elif state in ("missing", "partial"):
            if guide_cmd:
                self._icon_button(
                    self.driver_action, "复制命令", "copy",
                    lambda: self.copy_guide_cmd(driver),
                    fg=COLORS["cyan"], bg=COLORS["hover"], size=12,
                ).pack(side="right", padx=(0, 8))
            if guide_url:
                self._icon_button(
                    self.driver_action, "前往下载", "download",
                    lambda: self.open_guide_url(driver),
                    fg=COLORS["cyan"], bg=COLORS["hover"], size=12,
                ).pack(side="right")

        hint_text = str(driver.get("message") or "")
        if len(hint_text) > 42:
            hint_text = hint_text[:41] + "…"
        self.driver_hint_label.configure(text=hint_text)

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
            head += f" 等 {len(seen)} 个"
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
        add("startup", "服务启动", "error" if startup_error else "ok",
            "启动异常" if startup_error else "运行中",
            startup_error or "服务线程已拉起，入口标记齐全；异常时展开日志查看堆栈。",
            ["windows", "macos", "linux"], "gear")

        add("single_instance", "单实例锁", "ok", "唯一实例",
            "第二实例启动时只唤醒首实例并退出，不会重复驻留进程。",
            ["windows", "macos", "linux"], "lock")

        frozen = bool(getattr(sys, "frozen", False))
        add("runtime", "运行形态", "info", "打包运行" if frozen else "源码运行",
            "打包后界面/资源异常时核对 _MEIPASS 内静态资源与隐藏导入。",
            ["windows", "macos", "linux"], "box")

        host = str(st.get("host") or "0.0.0.0")
        port = st.get("port", self.cfg["port"])
        add("listen", "端口监听", "ok" if st else "warn", f"{host}:{port}",
            "host:port 绑定成功；红态多为端口被占用或无权限绑定，可在 config.json 更换端口。",
            ["windows", "macos", "linux"], "plug")

        connected = int(st.get("connected", 0) or 0)
        add("ws", "WebSocket 连接", "ok" if connected > 0 else "off",
            f"{connected} 台已连接" if connected > 0 else "待机",
            "已鉴权并保持连接；灰态为待机，红态为鉴权失败或反复断连，核对配对码、同一 Wi-Fi 与防火墙。",
            ["windows", "macos", "linux"], "link")

        add("pair", "配对码", "info", str(st.get("pair_code", "------")),
            "扫码失败时手动输入该 6 位码完成鉴权。",
            ["windows", "macos", "linux"], "key")

        if not discovery.get("enabled"):
            disc_state, disc_value = "off", "未启用"
        elif discovery.get("running"):
            disc_state, disc_value = "ok", "广播中"
        else:
            disc_state, disc_value = "warn", "开启但广播异常"
        add("discovery", "UDP 发现", disc_state, disc_value,
            "开启后在局域网周期广播服务信息；灰态为未启用，黄态为开启但广播异常。",
            ["windows", "macos", "linux"], "broadcast")

        cert_error = str(st.get("cert_error") or "").strip()
        has_cert = bool(st.get("has_cert"))
        if cert_error:
            cert_state, cert_value = "error", "证书生成失败"
        elif has_cert:
            cert_state, cert_value = "ok", "证书已生成"
        elif https:
            cert_state, cert_value = "warn", "证书缺失"
        else:
            cert_state, cert_value = "off", "未启用 HTTPS"
        add("cert", "自签证书", cert_state, cert_value,
            cert_error or "检查 certs 目录下证书与私钥是否生成；红态多为目录不可写或 cryptography 依赖未入包。",
            ["windows", "macos", "linux"], "certificate")

        if has_cert and not st.get("tls_bound"):
            tls_state, tls_value = "error", "TLS 未绑定"
        elif st.get("tls_bound"):
            tls_state, tls_value = "ok", "TLS 已绑定"
        elif has_cert:
            tls_state, tls_value = "warn", "等待绑定"
        else:
            tls_state, tls_value = "off", "未启用 TLS"
        add("tls", "TLS 绑定", tls_state, tls_value,
            "SSL 上下文需绑定到监听站点；红态常见 WRONG_VERSION_NUMBER / 协议错配。",
            ["windows", "macos", "linux"], "lock-keyhole")

        scheme = "https" if https else "http"
        add("scheme", "协议一致", "ok" if st.get("https_enabled") == https else "warn",
            f"{scheme.upper()} 一致",
            "看板二维码、下方地址与实际服务协议一致；黄/红态为 http/https 错配，手机浏览器报 -107 时刷新重扫。",
            ["windows", "macos", "linux"], "compass")

        if not audio_active:
            au_state, au_value = "off", "待机"
        elif peak > 0:
            au_state, au_value = "ok", f"采集中 · {frames} 分片"
        else:
            au_state, au_value = "warn", f"电平为 0 · {frames} 分片"
        add("audio_up", "音频上行", au_state, au_value,
            "待机灰 / 采集中绿 / 电平长期为 0 黄 / 分片异常红；核对手机麦克风授权、MediaRecorder 编码与网络抖动。",
            ["windows", "macos", "linux"], "mic")

        if not rt.get("enabled"):
            rt_state, rt_value = "off", "已关闭"
        elif rt.get("error"):
            rt_state, rt_value = "error", "输出异常"
        elif rt.get("device"):
            rt_state, rt_value = "ok", str(rt.get("device"))
        else:
            rt_state, rt_value = "warn", "部分缺失"
        rt_error = str(rt.get("error") or "").strip()
        rt_code = str(rt.get("error_code") or "").strip()
        rt_phase = str(rt.get("state") or "unknown")
        rt_queued_ms = int(rt.get("queued_ms") or 0)
        if rt_error:
            rt_detail = f"实时输出异常{f'（{rt_code}）' if rt_code else ''}：{rt_error}；异常会结束当前语音会话并释放热键。"
        else:
            rt_detail = (
                "解码后写入虚拟声卡播放端；灰态为已关闭，黄态部分缺失，红态解码器或输出设备不可用。"
                f" 当前状态：{rt_phase}，缓冲约 {rt_queued_ms} ms；联动本地驱动卡片核对。"
            )
        add("rt_output", "实时输出", rt_state, rt_value, rt_detail,
            ["windows", "macos", "linux"], "speaker")

        save_enabled = bool(audio.get("save_enabled"))
        add("record", "录音落盘", "ok" if save_enabled else "off",
            "已开启" if save_enabled else "已关闭",
            "检查落盘开关与 recordings 目录可写；红态为目录不可写或磁盘空间不足，落盘失败不影响控制链路。",
            ["windows", "macos", "linux"], "save")

        if not default_input.get("enabled"):
            mic_state, mic_value = "off", "未启用"
        elif default_input.get("switched"):
            mic_state, mic_value = "ok", "已切换"
        else:
            mic_state, mic_value = "warn", "待切换"
        add("mic_switch", "麦克风切换", mic_state, mic_value,
            str(default_input.get("message") or "配对后切换、断开/退出恢复；macOS 依赖 SwitchAudioSource，Linux 依赖 pactl。"),
            ["windows", "macos", "linux"], "slider")

        if platform == "windows":
            perm_state, perm_value, perm_detail = "off", "不适用", "Windows 注入无需额外辅助功能授权。"
        elif permission.get("ok"):
            perm_state, perm_value = "ok", "权限就绪"
            perm_detail = str(permission.get("message") or "平台注入权限自检通过。")
        else:
            perm_state, perm_value = "error", "权限未就绪"
            perm_detail = str(permission.get("message") or "平台注入权限自检未通过。")
        add("permission", "平台权限", perm_state, perm_value, perm_detail,
            ["windows", "macos", "linux"], "shield")

        dstate = str(driver.get("state") or "missing")
        dmap = {"ready": "ok", "partial": "warn", "missing": "error", "unsupported": "off"}
        dlabel = {"ready": "就绪", "partial": "部分匹配", "missing": "未安装", "unsupported": "不支持"}
        add("driver", "本地驱动", dmap.get(dstate, "missing"),
            f"{driver.get('name') or '—'} · {dlabel.get(dstate, dstate)}",
            str(driver.get("message") or "镜像本地驱动卡片状态；点击聚焦驱动卡片查看下载或命令引导。"),
            ["windows", "macos", "linux"], "headphones", action="focus:driver")

        last = str(st.get("last_instruction") or "—")
        add("last_cmd", "最近指令", "info", last,
            "最近一条键鼠指令与注入结果；注入失败时标红，可核对键码与平台权限。",
            ["windows", "macos", "linux"], "keyboard")

        items.extend(self._platform_extra_diagnostics(platform, permission, default_input, driver))
        return items

    def _platform_extra_diagnostics(self, platform: str, permission: dict[str, Any],
                                    default_input: dict[str, Any],
                                    driver: dict[str, Any]) -> list[dict[str, Any]]:
        """平台专属补充项：只在对应平台展示，复用现有 message 文案。"""
        extra: list[dict[str, Any]] = []
        msg = str(permission.get("message") or "")
        mic_msg = str(default_input.get("message") or "")

        if platform == "macos":
            if "检测失败" in msg or "OSError" in msg or "框架" in msg:
                extra.append({"id": "macos_framework", "label": "系统框架加载", "state": "error",
                              "value": "框架加载失败", "detail": msg, "platforms": ["macos"],
                              "icon": "puzzle", "action": "none"})
            cli_missing = "SwitchAudioSource" in mic_msg
            extra.append({"id": "macos_cli", "label": "音频 CLI",
                           "state": "warn" if cli_missing else ("off" if not default_input.get("enabled") else "ok"),
                           "value": "SwitchAudioSource 缺失" if cli_missing else "SwitchAudioSource 可用",
                           "detail": mic_msg or "brew install switchaudio-osx；缺失时仅提示，不阻断服务与落盘。",
                           "platforms": ["macos"], "icon": "slider", "action": "none"})
        elif platform == "linux":
            wayland = "Wayland" in msg or "wayland" in msg
            lib_missing = any(k in msg for k in ("找不到", "not found", "OSError", "CDLL", "加载失败", "libX"))
            no_display = "DISPLAY" in msg or "X server" in msg or "无法连接" in msg
            if wayland:
                inject_state, inject_value, inject_detail = "error", "原生 Wayland 会话", msg
            elif lib_missing or no_display:
                inject_state, inject_value, inject_detail = "error", "注入库/显示异常", msg
            else:
                inject_state, inject_value, inject_detail = "ok", "X11 XTest 就绪", msg or "X11 会话内注入可用。"
            extra.append({"id": "linux_inject", "label": "X11 注入", "state": inject_state,
                           "value": inject_value, "detail": inject_detail, "platforms": ["linux"],
                           "icon": "mouse", "action": "none"})
            pactl_missing = "pactl" in mic_msg
            extra.append({"id": "linux_pactl", "label": "音频 CLI",
                          "state": "warn" if pactl_missing else ("off" if not default_input.get("enabled") else "ok"),
                          "value": "pactl 缺失" if pactl_missing else "pactl 可用",
                          "detail": mic_msg or "安装 pulseaudio-utils 或 pipewire-pulse；缺失时仅提示。",
                          "platforms": ["linux"], "icon": "slider", "action": "none"})
        return extra

    def _render_strip(self, items: list[dict[str, Any]]) -> None:
        ok = sum(1 for i in items if i["state"] == "ok")
        warn = sum(1 for i in items if i["state"] == "warn")
        error = sum(1 for i in items if i["state"] == "error")
        off_info = sum(1 for i in items if i["state"] in ("off", "info"))
        self._sum_ok.configure(text=f"{ok + off_info} 正常")
        self._sum_warn.configure(text=f"{warn} 告警")
        self._sum_error.configure(text=f"{error} 异常")

        current = str(self.status.get("platform") or "").lower()
        # 指标无变化时跳过重排/重绘，避免状态轮询期间自检区反复刷新导致视觉闪烁。
        signature = (current, tuple(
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
        cols = 6
        rows = (len(items_sorted) + cols - 1) // cols
        for idx, item in enumerate(items_sorted):
            pill = existing.pop(item["id"], None)
            if pill is None:
                pill = self._create_pill(item)
            self._pill_cache[item["id"]] = pill
            self._update_pill(pill, item, current)
            pill["frame"].grid(
                row=idx // cols, column=idx % cols, sticky="nsew",
                padx=(0, 10 if idx % cols < cols - 1 else 0),
                pady=(0, 10 if idx // cols < rows - 1 else 0))
        for old in existing.values():
            old["frame"].destroy()
        for c in range(cols):
            self._strip_grid.columnconfigure(c, weight=1)

    # ---- Lucide 图标渲染辅助 ----
    def _render_icon_photo(self, key: str, size: int, color: str,
                           stroke: float = 2.0) -> ImageTk.PhotoImage:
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

    def _icon(self, parent: tk.Widget, key: str, size: int, color: str, bg: str,
              stroke: float = 2.0) -> tk.Label:
        """创建带 Lucide 图标的 Label，并把位图引用挂在控件上防回收。"""
        photo = self._render_icon_photo(key, size, color, stroke)
        lbl = tk.Label(parent, bg=bg, image=photo, bd=0, highlightthickness=0)
        lbl.image = photo  # type: ignore[attr-defined]
        return lbl

    def _icon_button(self, parent: tk.Widget, text: str, icon_key: str, command: Any,
                     fg: str, bg: str, size: int = 12, **kwargs: Any) -> tk.Button:
        """带 Lucide 图标的扁平按钮。"""
        photo = self._render_icon_photo(icon_key, size, fg)
        btn = tk.Button(parent, text=text, image=photo, compound="left", bg=bg, fg=fg,
                        activebackground=bg, activeforeground=fg, relief="flat", bd=0,
                        padx=8, pady=4, cursor="hand2", font=(FONT_SANS, 9),
                        command=command, **kwargs)
        btn.image = photo  # type: ignore[attr-defined]
        return btn

    def _dot_photo(self, color: str, size: int = 8) -> ImageTk.PhotoImage:
        """渲染抗锯齿实心圆点（替代各平台字形不一致的 ● 字符）。"""
        if not hasattr(self, "_dot_cache"):
            self._dot_cache: dict[tuple[str, int], ImageTk.PhotoImage] = {}
        key = (color, size)
        photo = self._dot_cache.get(key)
        if photo is None:
            from PIL import Image, ImageDraw
            ss = 4
            canvas = size * ss
            img = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
            ImageDraw.Draw(img).ellipse([0, 0, canvas - 1, canvas - 1], fill=color)
            photo = ImageTk.PhotoImage(img.resize((size, size), Image.LANCZOS))
            self._dot_cache[key] = photo
        return photo

    def _create_pill(self, item: dict[str, Any]) -> dict[str, Any]:
        frame = tk.Frame(self._strip_grid, bg=COLORS["panel"],
                         highlightbackground=COLORS["border"], highlightthickness=1,
                         padx=8, pady=3)
        tag = tk.Label(frame, text="", bg=COLORS["panel"], fg=COLORS["text_disabled"],
                       font=(FONT_MONO, 8))
        tag.pack(anchor="e", pady=(3, 0))
        top = tk.Frame(frame, bg=COLORS["panel"])
        top.pack(fill="x")
        dot = tk.Label(top, bg=COLORS["panel"])
        dot.pack(side="right", padx=(6, 0))
        icon = tk.Label(top, bg=COLORS["panel"])
        icon.pack(side="left", padx=(0, 6))
        name = tk.Label(top, text="", bg=COLORS["panel"], fg=COLORS["text"],
                        font=(FONT_SANS, 10, "bold"), anchor="w")
        name.pack(side="left", fill="x", expand=True)
        value = tk.Label(frame, text="", bg=COLORS["panel"], fg=COLORS["text_secondary"],
                         font=(FONT_MONO, 9), anchor="w", justify="left", wraplength=190, height=2)
        value.pack(fill="x", pady=(4, 0))
        refs: dict[str, Any] = {"frame": frame, "tag": tag, "dot": dot, "name": name,
                                "icon": icon, "photo": None,
                                "value": value, "detail": "", "action": item.get("action", "none")}
        for widget in (frame, tag, name, value, icon):
            widget.bind("<Enter>", lambda _e, r=refs: self._show_tooltip(r))
            widget.bind("<Leave>", lambda _e, r=refs: self._hide_tooltip())
        if item.get("action") == "focus:driver":
            for widget in (frame, tag, name, value, icon):
                widget.bind("<Button-1>", lambda _e: self.append_log("聚焦本地驱动卡片"))
        return refs

    def _update_pill(self, pill: dict[str, Any], item: dict[str, Any], current_platform: str) -> None:
        color = self._DIAG_STATE_COLORS.get(item["state"], COLORS["text_disabled"])
        pill["photo"] = self._render_icon_photo(item["icon"], 13, COLORS["text_secondary"])
        pill["icon"].configure(image=pill["photo"])
        pill["name"].configure(text=item["label"])
        pill["value"].configure(text=item["value"])
        pill["dot"].configure(image=self._dot_photo(color, 8))
        tags = [self._DIAG_PLATFORM_TAGS.get(p, p) for p in item["platforms"]]
        pill["tag"].configure(text="·".join(tags))
        pill["detail"] = item["detail"]
        pill["action"] = item.get("action", "none")
        is_current = current_platform in item["platforms"]
        pill["tag"].configure(fg=COLORS["cyan"] if is_current else COLORS["text_disabled"])

    def _show_tooltip(self, refs: dict[str, Any]) -> None:
        self._hide_tooltip()
        tip = tk.Toplevel(self.root)
        tip.overrideredirect(True)
        lbl = tk.Label(tip, text=refs["detail"], bg="#1C1F24", fg=COLORS["text"],
                       font=(FONT_SANS, 9), justify="left", wraplength=280, padx=10, pady=8)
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

    def append_log(self, message: str) -> None:
        # 服务线程/托盘线程调用时只入队，由主线程定时消费，避免跨线程操作 Tk 引起卡顿。
        if threading.current_thread() is not threading.main_thread():
            try:
                self._log_queue.put_nowait(message)
            except queue.Full:
                pass
            return
        self._append_log_main(message)

    def _append_log_main(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"[{time.strftime('%H:%M:%S')}] {message}\n")
        try:
            line_count = int(self.log_text.index("end-1c").split(".")[0])
            if line_count > self.LOG_MAX_LINES:
                self.log_text.delete("1.0", f"{line_count - self.LOG_MAX_LINES + 1}.0")
        except Exception:
            pass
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
        self.append_log("run 进入，准备启动服务线程")
        self.start_server()
        self._start_tray()
        if self._tray is not None:
            self.append_log("系统托盘图标已启用，关闭窗口将退出程序；可用顶部「隐藏主界面」或托盘菜单切换显隐")
        self.append_log("VOBE 服务与看板已启动，等待手机扫码连接。")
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

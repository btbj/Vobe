# -*- coding: utf-8 -*-
"""VOBE Python 原生桌面看板。

设计规范与 /desktop 网页看板保持一致：深色极简、状态透明、拇指/鼠标热区清晰。
GUI 仅负责展示本地服务状态与扫码入口；指令执行仍由后端 HTTP/WebSocket 完成。
"""
from __future__ import annotations

import asyncio
import io
import json
import logging
import queue
import threading
import time
import tkinter as tk
from tkinter import font, ttk
from typing import Any

import qrcode
from PIL import Image, ImageTk

from . import config
from .server import create_app


COLORS = {
    "canvas": "#0A0B0E",
    "base": "#121417",
    "surface": "#1C1F24",
    "hover": "#252930",
    "border": "#2A2F36",
    "cyan": "#00E5FF",
    "green": "#10B981",
    "amber": "#F59E0B",
    "red": "#EF4444",
    "text": "#F3F4F6",
    "text_secondary": "#9CA3AF",
    "text_disabled": "#4B5563",
}


class VobeDashboard:
    """Tkinter 桌面看板，异步线程内运行 aiohttp 服务。"""

    def __init__(self, cfg: dict, logger: logging.Logger) -> None:
        self.cfg = cfg
        self.logger = logger
        self.root = tk.Tk()
        self.root.title("VOBE 状态看板")
        self.root.configure(bg=COLORS["canvas"])
        self.root.geometry("1080x720")
        self.root.minsize(960, 640)

        self.status: dict[str, Any] = {}
        self._status_queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=4)
        self._runner: Any = None
        self._site: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event = threading.Event()
        self._qr_image: ImageTk.PhotoImage | None = None

        self._build_styles()
        self._build_layout()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _build_styles(self) -> None:
        self.style = ttk.Style(self.root)
        self.style.theme_use("clam")
        self.style.configure("TFrame", background=COLORS["base"])
        self.style.configure("Card.TFrame", background=COLORS["surface"], relief="flat")
        self.style.configure("Top.TLabel", background="#16191D", foreground=COLORS["text"], font=("Segoe UI", 14, "bold"))
        self.style.configure("Meta.TLabel", background="#16191D", foreground=COLORS["text_secondary"], font=("Segoe UI", 10))
        self.style.configure("Title.TLabel", background=COLORS["surface"], foreground=COLORS["text_secondary"], font=("Segoe UI", 10, "bold"))
        self.style.configure("Card.TLabel", background=COLORS["surface"], foreground=COLORS["text"])
        self.style.configure("Sub.TLabel", background=COLORS["surface"], foreground=COLORS["text_secondary"], font=("Consolas", 9))
        self.style.configure("Metric.TFrame", background=COLORS["base"])
        self.style.configure("Metric.TLabel", background=COLORS["base"], foreground=COLORS["text"])
        self.style.configure("MetricSub.TLabel", background=COLORS["base"], foreground=COLORS["text_secondary"], font=("Consolas", 9))

    def _build_layout(self) -> None:
        topbar = tk.Frame(self.root, bg="#16191D", height=54)
        topbar.pack(side="top", fill="x")
        tk.Label(topbar, text="●", bg="#16191D", fg=COLORS["green"], font=("Segoe UI", 16)).pack(side="left", padx=(24, 8))
        tk.Label(topbar, text="VOBE", bg="#16191D", fg=COLORS["text"], font=("Segoe UI", 17, "bold")).pack(side="left")
        self.service_label = tk.Label(topbar, text="● 服务运行中", bg="#16191D", fg=COLORS["green"], font=("Segoe UI", 10))
        self.service_label.pack(side="left", padx=12)
        self.platform_label = tk.Label(topbar, text="--", bg="#16191D", fg=COLORS["text_secondary"], font=("Consolas", 10))
        self.platform_label.pack(side="right", padx=24)
        tk.Label(topbar, text="v1.0.0-mvp", bg="#16191D", fg=COLORS["text_secondary"], font=("Consolas", 10)).pack(side="right", padx=12)

        body = ttk.Frame(self.root, padding=24)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=0, minsize=360)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        left = ttk.Frame(body, style="Card.TFrame", padding=20)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 20))
        ttk.Label(left, text="扫码连接入口", style="Title.TLabel").pack(anchor="w")
        self.qr_canvas = tk.Label(left, bg="#FFFFFF", width=220, height=220)
        self.qr_canvas.pack(pady=(18, 18))

        url_row = tk.Frame(left, bg=COLORS["base"], highlightbackground=COLORS["border"], highlightthickness=1)
        url_row.pack(fill="x")
        self.url_label = tk.Label(url_row, text="--", bg=COLORS["base"], fg=COLORS["text"], font=("Consolas", 11))
        self.url_label.pack(side="left", padx=10, pady=10)
        self.copy_btn = tk.Button(url_row, text="复制", bg=COLORS["hover"], fg=COLORS["cyan"], relief="flat", padx=8, command=self.copy_url)
        self.copy_btn.pack(side="right", padx=(0, 10))
        self.open_btn = tk.Button(url_row, text="打开", bg=COLORS["hover"], fg=COLORS["cyan"], relief="flat", padx=8, command=self.open_url)
        self.open_btn.pack(side="right", padx=10)

        pair_box = tk.Frame(left, bg="#171E22", highlightbackground=COLORS["cyan"], highlightthickness=1)
        pair_box.pack(fill="x", pady=(14, 14))
        tk.Label(pair_box, text="6 位配对码（鉴权用）", bg="#171E22", fg=COLORS["text_secondary"], font=("Segoe UI", 10)).pack(pady=(12, 4))
        self.pair_label = tk.Label(pair_box, text="------", bg="#171E22", fg=COLORS["cyan"], font=("Consolas", 30, "bold"))
        self.pair_label.pack(pady=(0, 12))

        self.nic_label = tk.Label(left, text="当前网卡：--", bg=COLORS["surface"], fg=COLORS["text_secondary"], font=("Consolas", 10))
        self.nic_label.pack(anchor="w")

        right = ttk.Frame(body, style="Card.TFrame")
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(1, weight=1)

        ttk.Label(right, text="实时链路监控", style="Title.TLabel").pack(anchor="w", padx=20, pady=(20, 12))
        metrics = tk.Frame(right, bg=COLORS["surface"])
        metrics.pack(fill="x", padx=20)
        metrics.columnconfigure((0, 1, 2), weight=1, uniform="metric")

        self.conn_value = self._metric_card(metrics, 0, "手机端连接状态")
        self.audio_value = self._metric_card(metrics, 1, "音频上行状态")
        self.last_value = self._metric_card(metrics, 2, "最近键鼠指令")

        config_card = ttk.Frame(right, style="Card.TFrame", padding=20)
        config_card.pack(fill="x", padx=20, pady=20)
        ttk.Label(config_card, text="快捷配置（config.json）", style="Title.TLabel").pack(anchor="w", pady=(0, 12))
        config_grid = tk.Frame(config_card, bg=COLORS["surface"])
        config_grid.pack(fill="x")
        config_grid.columnconfigure((0, 1), weight=1)
        self.sensitivity_label = self._config_row(config_grid, 0, 0, "鼠标灵敏度", "范围 0.2 - 3.0")
        self.mode_label = self._config_row(config_grid, 0, 1, "输入法语音热键模式", "hold / toggle")
        self.save_label = self._config_row(config_grid, 1, 0, "音频本地落盘", "./recordings/")
        self.device_label = self._config_row(config_grid, 1, 1, "默认麦克风切换", "一期默认关闭")

        log_box = tk.Frame(self.root, bg="#0D0F12", height=120)
        log_box.pack(side="bottom", fill="x")
        self.log_text = tk.Text(log_box, bg="#0D0F12", fg=COLORS["text_secondary"], font=("Consolas", 10), relief="flat", wrap="word")
        self.log_text.pack(fill="both", padx=24, pady=12)
        self.log_text.configure(state="disabled")

    def _metric_card(self, parent: tk.Frame, col: int, title: str) -> tk.Label:
        card = tk.Frame(parent, bg=COLORS["base"], highlightbackground=COLORS["border"], highlightthickness=1, padx=16, pady=16)
        card.grid(row=0, column=col, sticky="nsew", padx=(0, 12) if col < 2 else 0)
        tk.Label(card, text=title, bg=COLORS["base"], fg=COLORS["text_secondary"], font=("Segoe UI", 10)).pack(anchor="w")
        value = tk.Label(card, text="—", bg=COLORS["base"], fg=COLORS["text"], font=("Segoe UI", 14, "bold"))
        value.pack(anchor="w", pady=(8, 0))
        sub = tk.Label(card, text="", bg=COLORS["base"], fg=COLORS["text_secondary"], font=("Consolas", 9))
        sub.pack(anchor="w", pady=(6, 0))
        self._set_sub(card, sub)
        return value

    @staticmethod
    def _set_sub(card: tk.Frame, sub: tk.Label) -> None:
        card.sub_label = sub  # type: ignore[attr-defined]

    def _config_row(self, parent: tk.Frame, row: int, col: int, label: str, sub: str) -> tk.Label:
        card = tk.Frame(parent, bg=COLORS["base"], highlightbackground=COLORS["border"], highlightthickness=1, padx=16, pady=14)
        card.grid(row=row, column=col, sticky="nsew", pady=(0, 12) if row == 0 else 0, padx=(0, 12) if col == 0 else 0)
        tk.Label(card, text=label, bg=COLORS["base"], fg=COLORS["text"], font=("Segoe UI", 11)).pack(anchor="w")
        tk.Label(card, text=sub, bg=COLORS["base"], fg=COLORS["text_secondary"], font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 0))
        value = tk.Label(card, text="--", bg=COLORS["base"], fg=COLORS["cyan"], font=("Consolas", 11, "bold"))
        value.pack(anchor="e")
        return value

    def start_server(self) -> None:
        threading.Thread(target=self._server_thread, daemon=True).start()

    def _server_thread(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        app = create_app(self.cfg, self.logger)
        self._loop.run_until_complete(self._start_app(app))
        self._loop.run_until_complete(self._collect_status_loop())

    async def _start_app(self, app: Any) -> None:
        from aiohttp import web

        self._runner = web.AppRunner(app)
        await self._runner.setup()
        self._site = web.TCPSite(self._runner, self.cfg["host"], self.cfg["port"])
        await self._site.start()

    async def _collect_status_loop(self) -> None:
        import urllib.request

        url = f"http://127.0.0.1:{self.cfg['port']}/api/status"
        while not self._stop_event.is_set():
            try:
                with urllib.request.urlopen(url, timeout=1) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                if not self._status_queue.full():
                    self._status_queue.put_nowait(data)
            except Exception:
                pass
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
            return
        ip = self.status.get("lan_ip", "127.0.0.1")
        port = self.status.get("port", self.cfg["port"])
        url = f"http://{ip}:{port}"
        self.url_label.configure(text=url)
        self.pair_label.configure(text=str(self.status.get("pair_code", "------")))
        self.platform_label.configure(text=str(self.status.get("platform", "unknown")))
        self.nic_label.configure(text=f"当前网卡：{ip}")

        connected = int(self.status.get("connected", 0)) > 0
        if connected:
            self.conn_value.configure(text="● 已连接", fg=COLORS["green"])
            self.conn_value.master.sub_label.configure(text=f"{ip} · {self.status.get('session_uptime', '本次会话')}")
        else:
            self.conn_value.configure(text="● 未连接", fg=COLORS["red"])
            self.conn_value.master.sub_label.configure(text="等待手机接入")

        stats = self.status.get("audio", {}).get("stats", {})
        frames = int(stats.get("frames", 0))
        if frames > 0:
            self.audio_value.configure(text="● 采集中", fg=COLORS["amber"])
        else:
            self.audio_value.configure(text="● 待机", fg=COLORS["text_disabled"])
        self.audio_value.master.sub_label.configure(text=f"WebM/Opus · {frames} 分片")

        self.last_value.configure(text=str(self.status.get("last_instruction", "—")))
        self.last_value.master.sub_label.configure(text=self.status.get("last_instruction_time") or "暂无记录")

        mouse = self.status.get("mouse", {})
        self.sensitivity_label.configure(text=f"{float(mouse.get('sensitivity', 1.0)):.1f}x")
        self.mode_label.configure(text=self.status.get("ime", {}).get("voice_mode", "hold"))
        self.save_label.configure(text="已开启" if self.status.get("audio", {}).get("save_enabled") else "已关闭")
        self.device_label.configure(text="关闭")

        self._render_qrcode(url)

    def _render_qrcode(self, url: str) -> None:
        qr = qrcode.QRCode(border=2, box_size=6)
        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#111827", back_color="#FFFFFF").convert("RGB")
        self._qr_image = ImageTk.PhotoImage(img.resize((180, 180)))
        self.qr_canvas.configure(image=self._qr_image, width=180, height=180)

    def copy_url(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(self.url_label.cget("text"))
        self.copy_btn.configure(text="已复制")
        self.root.after(1200, lambda: self.copy_btn.configure(text="复制"))

    def open_url(self) -> None:
        webbrowser.open(self.url_label.cget("text"))

    def append_log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"[{time.strftime('%H:%M:%S')}] {message}\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def on_close(self) -> None:
        self._stop_event.set()
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._loop.stop)
        self.root.destroy()

    def run(self) -> None:
        self.start_server()
        self.append_log("VOBE 服务与看板已启动，等待手机扫码连接。")
        self.root.after(800, self.poll_status)
        self.root.mainloop()


def run_dashboard() -> None:
    config.ensure_dirs()
    cfg = config.load_config()
    logger = logging.getLogger("vobe")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(handler)
    VobeDashboard(cfg, logger).run()


if __name__ == "__main__":
    run_dashboard()

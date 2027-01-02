# -*- coding: utf-8 -*-
"""局域网 UDP 广播发现（可选，二期）。

周期性向同网段广播本机 VOBE 服务信息，便于后续客户端/工具自动发现地址；
默认关闭，需在 config.json 中设置 discovery.enabled = true 开启。
广播只包含连接所需公开信息，不替代配对码鉴权。
"""
from __future__ import annotations

import json
import socket
import threading

from .. import i18n

BROADCAST_ADDR = "255.255.255.255"


class DiscoveryBroadcaster:
    """后台线程 UDP 广播；失败只记调试日志，不影响主服务。"""

    def __init__(self, cfg: dict, service_info: dict, logger):
        self._enabled = bool(cfg.get("enabled", False))
        self._port = int(cfg.get("udp_port", 28766))
        self._interval = float(cfg.get("interval_seconds", 3))
        self._info = service_info
        self._logger = logger
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._sock: socket.socket | None = None

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _payload(self) -> bytes:
        data = {"type": "vobe_hello", **self._info()}
        return json.dumps(data, ensure_ascii=False).encode("utf-8")

    def _loop(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self._sock = sock
        try:
            while not self._stop_event.is_set():
                try:
                    sock.sendto(self._payload(), (BROADCAST_ADDR, self._port))
                except OSError as exc:
                    i18n.log_event(
                        self._logger, "debug", "log.discovery.send_failed",
                        {"detail": str(exc)},
                    )
                self._stop_event.wait(self._interval)
        finally:
            try:
                sock.close()
            except OSError:
                pass
            self._sock = None

    def start(self) -> None:
        if not self._enabled:
            i18n.log_event(self._logger, "info", "log.discovery.disabled")
            return
        self._thread = threading.Thread(target=self._loop, name="vobe-discovery", daemon=True)
        self._thread.start()
        i18n.log_event(self._logger, "info", "log.discovery.enabled", {"port": self._port})

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=1)
        self._thread = None

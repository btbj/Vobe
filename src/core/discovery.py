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

BROADCAST_ADDR = "255.255.255.255"


def local_ips() -> list[str]:
    """枚举本机非回环 IPv4，用于广播载荷。"""
    ips: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return ips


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
                    self._logger.debug("UDP 广播发送失败: %s", exc)
                self._stop_event.wait(self._interval)
        finally:
            try:
                sock.close()
            except OSError:
                pass
            self._sock = None

    def start(self) -> None:
        if not self._enabled:
            self._logger.info("局域网设备发现已关闭")
            return
        self._thread = threading.Thread(target=self._loop, name="vobe-discovery", daemon=True)
        self._thread.start()
        self._logger.info("局域网设备发现已开启，UDP 广播端口 %d", self._port)

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=1)
        self._thread = None

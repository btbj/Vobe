# -*- coding: utf-8 -*-
"""VOBE 启动入口。"""
from __future__ import annotations

import asyncio
import logging
import socket
import ssl
import sys

from aiohttp import web

from . import config
from .server import bind_tls, create_app, server_of


def setup_logger(level: str) -> logging.Logger:
    logger = logging.getLogger("vobe")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    logger.addHandler(handler)
    return logger


def lan_ip() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def mark_entry(label: str) -> None:
    from .server import create_app

    if hasattr(create_app, "_last_server"):
        create_app._last_server.mark_entry(label)  # type: ignore[attr-defined]


async def run() -> None:
    config.ensure_dirs()
    cfg = config.load_config()
    logger = setup_logger(cfg.get("log_level", "INFO"))
    app = create_app(cfg, logger)
    server = server_of(app)
    if server is not None:
        server.mark_entry("main.run 命令行入口")

    ssl_ctx = None
    http_url = f"http://{lan_ip()}:{cfg['port']}/"
    https_url = f"https://{lan_ip()}:{cfg['port']}/"
    if server is not None:
        ssl_ctx = bind_tls(server)
        if ssl_ctx is not None:
            cert_pair = server.ensure_cert_pair()
            logger.info("证书文件: %s", cert_pair[0])
            logger.info("私钥文件: %s", cert_pair[1])
        else:
            logger.warning("证书未生成，服务回退为 HTTP")
    scheme = "https" if ssl_ctx is not None else "http"
    service_url = https_url if ssl_ctx is not None else http_url

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, cfg["host"], cfg["port"], ssl_context=ssl_ctx)
    await site.start()

    logger.info("VOBE 服务已启动")
    logger.info("访问地址: %s", service_url)
    logger.info("本机回环: %s://127.0.0.1:%d/", scheme, cfg["port"])
    logger.info("监听地址: %s:%d", cfg["host"], cfg["port"])
    logger.info("配对码: %s", cfg["pair_code"])
    logger.info("按 Ctrl+C 退出")

    try:
        await asyncio.Event().wait()
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await runner.cleanup()


def main() -> None:
    asyncio.run(run())


if __name__ == "__main__":
    main()

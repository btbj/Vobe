# -*- coding: utf-8 -*-
"""VOBE 启动入口。"""
from __future__ import annotations

import asyncio
import logging
import socket
import sys

from aiohttp import web

from . import config
from .server import create_app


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


async def run() -> None:
    config.ensure_dirs()
    cfg = config.load_config()
    logger = setup_logger(cfg.get("log_level", "INFO"))
    app = create_app(cfg, logger)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, cfg["host"], cfg["port"])
    await site.start()

    ip = lan_ip()
    logger.info("VOBE 服务已启动")
    logger.info("本机地址: http://%s:%d/", ip, cfg["port"])
    logger.info("本机回环: http://127.0.0.1:%d/", cfg["port"])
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

# -*- coding: utf-8 -*-
"""VOBE 启动入口。"""
from __future__ import annotations

import asyncio
import logging
import socket
import ssl
import sys

from aiohttp import web

from . import config, i18n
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
    i18n.initialize(cfg.get("locale", "auto"), logger)
    app = create_app(cfg, logger)
    server = server_of(app)
    if server is not None:
        server.mark_entry("main.run CLI entry")

    ssl_ctx = None
    http_url = f"http://{lan_ip()}:{cfg['port']}/"
    https_url = f"https://{lan_ip()}:{cfg['port']}/"
    if server is not None:
        ssl_ctx = bind_tls(server)
        if ssl_ctx is not None:
            cert_pair = server.ensure_cert_pair()
            i18n.log_event(logger, "info", "log.cert.file", {"path": cert_pair[0]})
            i18n.log_event(logger, "info", "log.cert.key_file", {"path": cert_pair[1]})
        else:
            i18n.log_event(logger, "warning", "log.cert.fallback_http")
    scheme = "https" if ssl_ctx is not None else "http"
    service_url = https_url if ssl_ctx is not None else http_url

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, cfg["host"], cfg["port"], ssl_context=ssl_ctx)
    await site.start()

    i18n.log_event(logger, "info", "log.app.started")
    i18n.log_event(logger, "info", "log.server.url", {"url": service_url})
    i18n.log_event(
        logger, "info", "log.server.local_url",
        {"url": f"{scheme}://127.0.0.1:{cfg['port']}/"},
    )
    i18n.log_event(
        logger, "info", "log.server.listen",
        {"address": f"{cfg['host']}:{cfg['port']}"},
    )
    i18n.log_event(logger, "info", "log.app.pair_code", {"code": cfg["pair_code"]})
    i18n.log_event(logger, "info", "log.app.ctrlc")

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

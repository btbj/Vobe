# -*- coding: utf-8 -*-
"""本地闭环自检：鉴权、状态接口、指令与音频分片。"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from aiohttp import ClientSession, WSMsgType, WSServerHandshakeError

from src import config, i18n
from src.server import create_app


async def main() -> None:
    config.ensure_dirs()
    cfg = config.load_config()
    # 自检不触碰真实设备：不切换默认麦克风、不打开虚拟声卡输出
    cfg["audio"]["auto_switch_input"] = False
    cfg["audio"]["rt_output_enabled"] = False
    # 调试落盘默认关闭，自检显式开启以验证音频分片保存链路。
    cfg["audio"]["save_enabled"] = True
    # 自检使用本地固定配对码反复运行，关闭“配对后轮换”避免改写仓库 config.json。
    cfg["security"]["rotate_pair_code_after_pairing"] = False
    import logging

    logger = logging.getLogger("vobe-selftest")
    logger.addHandler(logging.StreamHandler())
    i18n.initialize(cfg.get("locale", "auto"), logger)
    app = create_app(cfg, logger)

    runner = __import__("aiohttp").web.AppRunner(app)
    await runner.setup()
    site = __import__("aiohttp").web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    base = f"http://127.0.0.1:{port}"

    async with ClientSession() as session:
        async with session.get(f"{base}/api/status") as resp:
            public = await resp.json()
            assert public["version"]
            assert public["shortcuts"]
            assert public["locale"] in ("zh-CN", "en-US")
            assert public["available_locales"] == ["zh-CN", "en-US"]
            assert public["connected"] == 0
            assert "wheel_ratio" in public["mouse"]
            assert "default_input" in public and "audio_uplink" in public
            assert "level" in public["audio"] and "rt_output" in public["audio"]
            assert public["audio_uplink"]["active"] is False
            for key in (
                "pair_code", "audio_routing", "audio_driver", "platform_permission",
                "config_path", "base_dir", "startup_log", "entry_marks", "cert_debug", "clients",
            ):
                assert key not in public, f"公开状态不应包含 {key}"
            print("OK 公开状态接口:", public["platform"])

        async with session.get(f"{base}/api/local/status") as resp:
            status = await resp.json()
            assert status["pair_code"] == cfg["pair_code"]
            assert status["shortcuts"]
            assert "wheel_ratio" in status["mouse"]
            assert "default_input" in status and "discovery" in status
            assert "audio_routing" in status and "audio_driver" in status
            assert "level" in status["audio"] and "rt_output" in status["audio"]
            assert status["audio_uplink"]["active"] is False
            assert status["locale"] == public["locale"]
            assert status["available_locales"] == ["zh-CN", "en-US"]
            assert isinstance(status.get("has_cert"), bool)
            for key in ("clients", "config_path", "base_dir", "cert_pair", "startup_log", "entry_marks", "cert_debug"):
                assert key not in status, f"本机状态不应包含调试字段 {key}"
            print("OK 本机状态接口:", status["platform"])

        for locale in ("zh-CN", "en-US"):
            async with session.get(f"{base}/api/i18n/{locale}") as resp:
                assert resp.status == 200, resp.status
                assert resp.headers.get("Cache-Control") == "no-cache"
                payload = await resp.json()
                assert payload["locale"] == locale
                assert payload["messages"], "字典不能为空"
            print("OK 语言字典接口:", locale)
        async with session.get(f"{base}/api/i18n/fr-FR") as resp:
            assert resp.status == 404, resp.status
        print("OK 未知语言返回 404")

        async with session.get(f"{base}/api/debug") as resp:
            debug = await resp.json()
            assert "config_path" in debug and "base_dir" in debug
            assert "clients" in debug and "cert_debug" in debug and "entry_marks" in debug
            print("OK 本机调试接口")

        try:
            async with session.ws_connect(
                f"{base}/ws", headers={"Origin": "https://evil.example"}
            ):
                raise AssertionError("跨站 Origin 应被拒绝")
        except WSServerHandshakeError as exc:
            assert exc.status == 403, exc.status
        print("OK 跨站 Origin 被拒绝")

        async with session.ws_connect(f"{base}/ws", headers={"Origin": base}) as ws:
            await ws.send_str(json.dumps({"type": "auth", "code": "wrong"}))
            msg = json.loads((await ws.receive()).data)
            assert msg["type"] == "auth_result" and not msg["ok"]
            print("OK 错误配对码被拒绝")

            await ws.send_str(json.dumps({"type": "auth", "code": cfg["pair_code"]}))
            msg = json.loads((await ws.receive()).data)
            assert msg["ok"]
            print("OK 正确配对码通过")

            async with session.get(f"{base}/api/status") as resp:
                pub = await resp.json()
            assert pub["connected"] == 1, pub["connected"]
            print("OK 状态 connected 仅统计已鉴权连接")

            await ws.send_str(json.dumps({"type": "config_get"}))
            conf = json.loads((await ws.receive()).data)
            assert conf["type"] == "config" and "default_input" in conf
            print("OK 配置查询包含默认麦克风状态")

            await ws.send_str(json.dumps({"type": "ime_voice_start", "label": "语音热键：未启用"}))
            async with session.get(f"{base}/api/local/status") as resp:
                st = await resp.json()
            assert st["last_instruction"] == "语音热键：未启用", st["last_instruction"]
            print("OK 语音热键标签写入最近指令")
            await ws.send_str(json.dumps({"type": "ime_voice_end", "label": "语音热键：未启用"}))

            await ws.send_str(json.dumps({"type": "debug", "bytes": 128, "peak": 512}))

            await ws.send_str(json.dumps({"type": "audio_start"}))
            await ws.send_str(json.dumps({"type": "wheel", "delta": 30}))
            await ws.send_str(json.dumps({"type": "key", "code": "escape"}))
            await ws.send_bytes(b"fake-webm-chunk")
            await ws.send_str(json.dumps({"type": "audio_end"}))
            await asyncio.sleep(0.2)

    await runner.cleanup()
    recordings = Path(config.BASE_DIR) / cfg["audio"]["save_path"]
    files = list(recordings.glob("*.webm"))
    assert files, "未生成音频落盘文件"
    print("OK 音频分片已落盘:", files[-1].name)
    print("自检通过")


if __name__ == "__main__":
    asyncio.run(main())

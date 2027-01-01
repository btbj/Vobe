# -*- coding: utf-8 -*-
"""本地闭环自检：鉴权、状态接口、指令与音频分片。"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from aiohttp import ClientSession, WSMsgType

from src import config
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
    app = create_app(cfg, logger)

    runner = __import__("aiohttp").web.AppRunner(app)
    await runner.setup()
    site = __import__("aiohttp").web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    base = f"http://127.0.0.1:{port}"

    async with ClientSession() as session:
        async with session.get(f"{base}/api/status") as resp:
            status = await resp.json()
            assert status["pair_code"] == cfg["pair_code"]
            assert status["shortcuts"]
            assert "wheel_ratio" in status["mouse"]
            assert "clients" in status and "default_input" in status and "discovery" in status
            assert "level" in status["audio"]
            assert "rt_output" in status["audio"]
            assert status["audio_uplink"]["active"] is False
            print("OK 状态接口:", status["platform"])

        async with session.get(f"{base}/api/qrcode") as resp:
            assert resp.status == 200 and resp.content_type == "image/png"
            print("OK 二维码接口返回 PNG")

        async with session.ws_connect(f"{base}/ws") as ws:
            await ws.send_str(json.dumps({"type": "auth", "code": "wrong"}))
            msg = json.loads((await ws.receive()).data)
            assert msg["type"] == "auth_result" and not msg["ok"]
            print("OK 错误配对码被拒绝")

            await ws.send_str(json.dumps({"type": "auth", "code": cfg["pair_code"]}))
            msg = json.loads((await ws.receive()).data)
            assert msg["ok"]
            print("OK 正确配对码通过")

            await ws.send_str(json.dumps({"type": "config_get"}))
            conf = json.loads((await ws.receive()).data)
            assert conf["type"] == "config" and "default_input" in conf
            print("OK 配置查询包含默认麦克风状态")

            await ws.send_str(json.dumps({"type": "ime_voice_start", "label": "语音热键：未启用"}))
            async with session.get(f"{base}/api/status") as resp:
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

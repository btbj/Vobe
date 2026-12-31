# -*- coding: utf-8 -*-
"""aiohttp HTTP 与 WebSocket 服务。"""
from __future__ import annotations

import asyncio
import json
import logging
import socket
import ssl
import sys
import time
from pathlib import Path
from typing import Any
import ipaddress

from aiohttp import web, WSMsgType
import qrcode

from . import auth, config
from .core.audio_bridge import AudioRecorder
from .core.platform.factory import create_backend


class VobeServer:
    def __init__(self, cfg: dict, logger: logging.Logger):
        self.cfg = cfg
        self.logger = logger
        self.backend = create_backend()
        self.audio = AudioRecorder(
            save_enabled=bool(cfg["audio"].get("save_enabled", True)),
            save_dir=config.BASE_DIR / cfg["audio"].get("save_path", "recordings"),
            logger=logger,
        )
        self._ime_held = False
        self._ime_active_hotkey = ""
        self._ws_count = 0
        self._last_instruction = "—"
        self._last_instruction_time = ""
        self._connect_started_at: float | None = None
        self._https_enabled = bool(cfg.get("security", {}).get("https_enabled", True))

    def _base_url(self) -> str:
        scheme = "https" if self._https_enabled else "http"
        return f"{scheme}://{self._lan_ip()}:{self.cfg['port']}/"

    def _ensure_cert(self) -> tuple[Path, Path] | None:
        if not self._https_enabled:
            return None
        cert_host = str(self.cfg.get("security", {}).get("cert_host", "vobe.local"))
        crt = config.CERT_DIR / "vobe.crt"
        key = config.CERT_DIR / "vobe.key"
        if crt.exists() and key.exists():
            try:
                from cryptography import x509
                cert = x509.load_pem_x509_certificate(crt.read_bytes())
                alt = cert.extensions.get_extension_for_class(
                    x509.SubjectAlternativeName
                ).value.get_values_for_type(x509.IPAddress)
                if ipaddress.ip_address(self._lan_ip()) in alt:
                    return crt, key
            except Exception:
                pass
        try:
            self.logger.info("生成本地自签名 HTTPS 证书: %s", cert_host)
            from cryptography import x509
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.asymmetric import rsa
            from cryptography.x509.oid import NameOID
            import datetime
            import ipaddress

            private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            subject = issuer = x509.Name([
                x509.NameAttribute(NameOID.COMMON_NAME, cert_host),
            ])
            now = datetime.datetime.utcnow()
            cert = (
                x509.CertificateBuilder()
                .subject_name(subject)
                .issuer_name(issuer)
                .public_key(private_key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(days=1))
                .not_valid_after(now + datetime.timedelta(days=3650))
                .add_extension(x509.SubjectAlternativeName([
                    x509.DNSName(cert_host),
                    x509.IPAddress(ipaddress.ip_address(self._lan_ip())),
                ]), critical=False)
                .sign(private_key, hashes.SHA256())
            )
            key.write_bytes(private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            ))
            crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
            return crt, key
        except Exception as exc:
            self.logger.warning("自签名证书生成失败，回退 HTTP: %s", exc)
            self._https_enabled = False
            return None

    async def _send(self, ws: web.WebSocketResponse, payload: dict[str, Any]) -> None:
        await ws.send_str(json.dumps(payload, ensure_ascii=False))

    async def _handle_text(self, ws: web.WebSocketResponse, session: auth.AuthSession, text: str) -> None:
        try:
            msg = json.loads(text)
        except json.JSONDecodeError:
            await self._send(ws, {"type": "error", "message": "无效的 JSON"})
            return

        mtype = msg.get("type")

        if mtype == "auth":
            ok = session.authenticate(msg.get("code", ""))
            await self._send(ws, {"type": "auth_result", "ok": ok, "token": session.token if ok else ""})
            self.logger.info("配对%s", "成功" if ok else "失败")
            return

        session.require_auth()

        if mtype == "audio_start":
            self.audio.start()
            self.logger.info("音频开始")
        elif mtype == "audio_end":
            self.audio.stop()
            self.logger.info("音频结束")
        elif mtype == "ime_voice_start":
            self._ime_trigger_start()
        elif mtype == "ime_voice_end":
            self._ime_trigger_end()
        elif mtype == "key":
            self.backend.press_combo(msg.get("code", ""))
            self._record_instruction(msg.get("label") or msg.get("code", ""))
            self.logger.info("按键 %s", msg.get("code"))
        elif mtype == "mouse_move":
            sens = float(self.cfg.get("mouse", {}).get("sensitivity", 1.0))
            dx = round(msg.get("dx", 0) * sens)
            dy = round(msg.get("dy", 0) * sens)
            self.backend.move_relative(dx, dy)
        elif mtype == "click":
            button = msg.get("button", "left")
            self.backend.click(button, bool(msg.get("double", False)))
            self._record_instruction("左键单击" if button == "left" else "右键单击")
            self.logger.info("鼠标点击 %s", button)
        elif mtype == "wheel":
            self.backend.wheel(msg.get("delta", 120))
            self._record_instruction("滚轮滚动")
            self.logger.info("滚轮 %s", msg.get("delta", 120))
        elif mtype == "debug":
            self.logger.info("前端诊断: bytes=%s peak=%s", msg.get("bytes"), msg.get("peak"))
        elif mtype == "config_get":
            await self._send(ws, {
                "type": "config",
                "mouse": self.cfg["mouse"],
                "shortcuts": self.cfg["web"].get("shortcuts", []),
                "ime": self.cfg["ime"],
            })
        else:
            await self._send(ws, {"type": "error", "message": f"未知指令: {mtype}"})

    def _record_instruction(self, label: str) -> None:
        self._last_instruction = label or "—"
        self._last_instruction_time = time.strftime("%H:%M:%S")

    def _ime_hotkey(self) -> str:
        trigger = str(self.cfg["ime"].get("voice_trigger", "off")).lower()
        if trigger in ("off", "none"):
            return ""
        hotkey = str(self.cfg["ime"].get("voice_hotkey", "") or "").strip()
        if trigger == "wechat" and not hotkey:
            hotkey = "ctrl+win"
        return hotkey

    def _ime_trigger_start(self) -> None:
        hotkey = self._ime_hotkey()
        if not hotkey:
            self.logger.info("输入法语音热键未启用或热键为空")
            return
        mode = str(self.cfg["ime"].get("voice_mode", "hold")).lower()
        self._ime_active_hotkey = hotkey
        try:
            if mode == "toggle":
                self.backend.press_combo(hotkey)
                self._ime_held = False
                self.logger.info("语音热键（单击切换）: %s", hotkey)
            else:
                self.backend.hold_combo(hotkey)
                self._ime_held = True
                self.logger.info("语音热键（按住）: 按下 %s", hotkey)
        except Exception as exc:
            self._ime_held = False
            self.logger.exception("语音热键触发失败: %s", exc)

    def _ime_trigger_end(self) -> None:
        if not self._ime_held:
            return
        try:
            self.backend.release_combo(self._ime_active_hotkey)
            self.logger.info("语音热键（按住）: 松开 %s", self._ime_active_hotkey)
        except Exception as exc:
            self.logger.exception("语音热键结束失败: %s", exc)
        finally:
            self._ime_held = False

    def _ime_release_safely(self) -> None:
        if self._ime_held:
            try:
                self.backend.release_combo(self._ime_active_hotkey)
            except Exception:
                self.logger.exception("兜底释放语音热键失败")
            self._ime_held = False

    async def ws_handler(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        session = auth.AuthSession(self.cfg["pair_code"])
        self._ws_count += 1
        self._connect_started_at = time.time()
        peer = request.remote
        self.logger.info("设备连接: %s，当前连接数 %d", peer, self._ws_count)
        try:
            async for msg in ws:
                try:
                    if msg.type == WSMsgType.BINARY:
                        session.require_auth()
                        self.audio.feed(msg.data)
                    elif msg.type == WSMsgType.TEXT:
                        await self._handle_text(ws, session, msg.data)
                    elif msg.type == WSMsgType.ERROR:
                        self.logger.warning("WebSocket 错误: %s", ws.exception())
                except PermissionError as exc:
                    await self._send(ws, {"type": "error", "message": str(exc)})
                except Exception as exc:
                    self.logger.exception("消息处理异常: %s", exc)
                    await self._send(ws, {"type": "error", "message": "内部错误"})
        finally:
            self._ime_release_safely()
            self.audio.stop()
            self._ws_count -= 1
            if self._ws_count == 0:
                self._connect_started_at = None
            self.logger.info("设备断开: %s，当前连接数 %d", peer, self._ws_count)
        return ws

    async def status_handler(self, request: web.Request) -> web.Response:
        uptime = ""
        if self._connect_started_at:
            elapsed = int(time.time() - self._connect_started_at)
            uptime = f"{elapsed // 3600:02d}:{(elapsed % 3600) // 60:02d}:{elapsed % 60:02d}"
        payload = {
            "platform": self.backend.platform_name,
            "host": self.cfg["host"],
            "port": self.cfg["port"],
            "pair_code": self.cfg["pair_code"],
            "title": self.cfg["web"].get("title", "VOBE"),
            "audio": {
                **self.cfg["audio"],
                "stats": self.audio.stats(),
            },
            "mouse": self.cfg["mouse"],
            "shortcuts": self.cfg["web"].get("shortcuts", []),
            "ime": self.cfg["ime"],
            "connected": self._ws_count,
            "last_instruction": self._last_instruction,
            "last_instruction_time": self._last_instruction_time,
            "session_uptime": uptime,
            "lan_ip": self._lan_ip(),
            "https_enabled": self._https_enabled,
        }
        return web.json_response(payload)

    async def qrcode_handler(self, request: web.Request) -> web.Response:
        url = self._base_url()
        qr = qrcode.QRCode(border=2, box_size=8)
        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#333333", back_color="white")
        from io import BytesIO

        buf = BytesIO()
        img.save(buf, format="PNG")
        return web.Response(body=buf.getvalue(), content_type="image/png")

    def _lan_ip(self) -> str:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
        except OSError:
            return "127.0.0.1"
        finally:
            sock.close()

    def build_app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/", self.index_handler)
        app.router.add_get("/ws", self.ws_handler)
        app.router.add_get("/api/status", self.status_handler)
        app.router.add_get("/api/qrcode", self.qrcode_handler)
        app.router.add_static("/static", path=config.STATIC_DIR, name="static")
        return app

    async def index_handler(self, request: web.Request) -> web.Response:
        index_path = config.STATIC_DIR / "index.html"
        return web.FileResponse(index_path)


def create_app(cfg: dict, logger: logging.Logger) -> web.Application:
    server = VobeServer(cfg, logger)
    app = server.build_app()
    app["_vobe_server"] = server
    return app

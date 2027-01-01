# -*- coding: utf-8 -*-
"""aiohttp HTTP 与 WebSocket 服务。"""
from __future__ import annotations

import asyncio
import json
import logging
import os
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
from .core.audio_bridge import AudioRecorder, clear_recordings as clear_recording_files
from .core.discovery import DiscoveryBroadcaster
from .core.driver_check import inspect_driver, uninstall_driver
from .core.platform.factory import create_backend, default_wechat_hotkey
from .core.rt_output import RealtimeAudioOutput
from .version import APP_VERSION


class VobeServer:
    def __init__(self, cfg: dict, logger: logging.Logger):
        self.cfg = cfg
        self.logger = logger
        self.backend = create_backend()
        try:
            self._permission_ok, self._permission_message = self.backend.permission_status()
        except Exception as exc:
            self._permission_ok, self._permission_message = False, f"平台权限检测失败: {exc}"
        if not self._permission_ok:
            logger.warning("平台注入权限未就绪（%s）: %s", self.backend.platform_name, self._permission_message)
        self.audio = AudioRecorder(
            save_enabled=bool(cfg["audio"].get("save_enabled", False)),
            save_dir=config.BASE_DIR / cfg["audio"].get("save_path", "recordings"),
            logger=logger,
        )
        self.rt_output = RealtimeAudioOutput(cfg["audio"], logger)
        self._ime_held = False
        self._ime_active_hotkey = ""
        self._ws_count = 0
        self._clients: dict[int, dict[str, Any]] = {}
        self._default_input_enabled = bool(cfg.get("audio", {}).get("auto_switch_input", False))
        self._default_input_switched = False
        self._default_input_message = "未启用自动切换"
        self._audio_peak = 0.0
        self._audio_peak_at = 0.0
        self._last_instruction = "—"
        self._last_instruction_time = ""
        self._connect_started_at: float | None = None
        self._https_enabled = bool(cfg.get("security", {}).get("https_enabled", True))
        self._cert_error = ""
        self._cert_debug: list[str] = [
            f"server id={id(self)} cert_dir={config.CERT_DIR}",
            f"frozen={getattr(sys, 'frozen', False)} meipass={getattr(sys, '_MEIPASS', None)}",
            f"cfg_keys={list(cfg.keys())} security={cfg.get('security', {})}",
        ]
        self._cert_pair: tuple[Path, Path] | None = None
        self._tls_bound = False
        self._driver_status: dict[str, Any] | None = None
        self._driver_at = 0.0
        self._startup_log: list[str] = [
            f"server constructed self={id(self)} module={__name__} pid={os.getpid()}",
            f"dashboard_module={getattr(sys.modules.get('src.dashboard'), '__file__', 'missing')}",
        ]
        self._startup_error: str = ""
        self._entry_marks: list[str] = []
        self._discovery = DiscoveryBroadcaster(
            cfg.get("discovery", {}), self._discovery_info, logger
        )
        # 作为启动链路兜底：服务对象创建后立即初始化证书，避免看板/命令行入口遗漏调用。
        self._cert_pair = self.ensure_cert_pair()

    def mark_tls_bound(self) -> None:
        """由站点启动链路在 TLS context 真正绑定后调用。"""
        self._tls_bound = True
        self._cert_debug.append("TLS context 已绑定到站点")

    def log_startup(self, message: str) -> None:
        self._startup_log.append(message)

    def set_startup_error(self, message: str) -> None:
        self._startup_error = message
        self._startup_log.append(f"startup error: {message}")

    def mark_entry(self, message: str) -> None:
        self._entry_marks.append(f"pid={os.getpid()} {message}")

    def expose_runtime(self, runner: Any = None, site: Any = None) -> None:
        """把站点启动侧的 runner/site 对象标识回写给状态接口。"""
        self._startup_log.append(
            f"runtime runner={id(runner) if runner is not None else None} "
            f"site={id(site) if site is not None else None}"
        )

    def _base_url(self) -> str:
        scheme = "https" if self._cert_pair is not None else "http"
        return f"{scheme}://{self._lan_ip()}:{self.cfg['port']}/"

    def ensure_cert_pair(self) -> tuple[Path, Path] | None:
        """对外暴露的证书初始化入口，封装 _ensure_cert。"""
        self._cert_debug.append("ensure_cert_pair entered")
        pair = self._ensure_cert()
        self._cert_pair = pair
        return pair

    def _ensure_cert(self) -> tuple[Path, Path] | None:
        self._cert_debug.append("ensure_cert entered")
        self._cert_debug.append(f"_ensure_cert called https_enabled={self._https_enabled} cfg_security={self.cfg.get('security', {})}")
        # 冻结进程内执行入口可能绕过旧启动链路，这里补一次目录创建，避免目录缺失导致写证书静默失败。
        config.ensure_dirs()
        if not self._https_enabled:
            self._cert_debug.append("https_enabled=False")
            return None
        cert_host = str(self.cfg.get("security", {}).get("cert_host", "vobe.local"))
        crt, key = config.cert_paths()

        def cert_matches() -> bool:
            try:
                from cryptography import x509
                cert = x509.load_pem_x509_certificate(crt.read_bytes())
                alt = cert.extensions.get_extension_for_class(
                    x509.SubjectAlternativeName
                ).value
                host = self._lan_ip()
                return (
                    ipaddress.ip_address(host) in alt.get_values_for_type(x509.IPAddress)
                    and cert_host in alt.get_values_for_type(x509.DNSName)
                )
            except Exception:
                return False

        if crt.exists() and key.exists() and cert_matches():
            self.logger.info("复用现有证书: %s", crt)
            self._cert_debug.append("复用现有证书")
            return crt, key
        self._cert_debug.append(f"crt_exists={crt.exists()} key_exists={key.exists()} dir={crt.parent}")
        self.logger.info("证书文件不存在或不匹配: crt=%s key=%s", crt.exists(), key.exists())

        try:
            self._cert_error = ""
            self.logger.info("生成本地自签名 HTTPS 证书: %s", cert_host)
            import cryptography
            from cryptography import x509
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.asymmetric import rsa
            from cryptography.x509.oid import NameOID
            import datetime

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
            self._cert_debug.append(f"证书生成成功: {crt}")
            key.write_bytes(private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            ))
            crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
            # 先写文件再回传，避免上下文加载到尚未落盘的路径。
            return crt, key
        except Exception as exc:
            self._cert_error = f"{type(exc).__name__}: {exc}"
            self._cert_debug.append(self._cert_error)
            self.logger.exception("自签名证书生成失败，回退 HTTP: %s", exc)
            self._https_enabled = False
            if crt.parent.exists():
                try:
                    self.logger.warning("证书目录可写: %s", crt.parent)
                except Exception:
                    pass
            else:
                self._cert_error = f"证书目录不存在: {crt.parent}"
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
            ok = session.authenticate(msg.get("code", ""), str(self.cfg.get("pair_code", "")))
            await self._send(ws, {"type": "auth_result", "ok": ok, "token": session.token if ok else ""})
            self.logger.info("配对%s", "成功" if ok else "失败")
            if ok:
                self._maybe_switch_default_input()
            return

        session.require_auth()

        if mtype == "audio_start":
            self.audio.start()
            self.rt_output.start()
            self.logger.info("音频开始")
        elif mtype == "audio_end":
            self.audio.stop()
            self.rt_output.stop()
            self.logger.info("音频结束")
        elif mtype == "ime_voice_start":
            self._ime_trigger_start(str(msg.get("label") or "").strip())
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
            if dx or dy:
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
            self._record_debug(msg)
        elif mtype == "config_get":
            await self._send(ws, self._config_payload())
        elif mtype == "config_set":
            await self._handle_config_set(ws, msg)
        else:
            await self._send(ws, {"type": "error", "message": f"未知指令: {mtype}"})

    def _config_payload(self) -> dict[str, Any]:
        return {
            "type": "config",
            "mouse": self.cfg["mouse"],
            "shortcuts": self.cfg["web"].get("shortcuts", []),
            "ime": self.cfg["ime"],
            "default_input": self._default_input_state(),
        }

    async def _handle_config_set(self, ws: web.WebSocketResponse, msg: dict[str, Any]) -> None:
        """允许手机端在运行期调整灵敏度等配置，并写回 config.json。"""
        changed: list[str] = []
        mouse = msg.get("mouse")
        if isinstance(mouse, dict):
            if "sensitivity" in mouse:
                try:
                    value = max(0.2, min(3.0, float(mouse["sensitivity"])))
                except (TypeError, ValueError):
                    value = None
                if value is not None and abs(value - float(self.cfg["mouse"].get("sensitivity", 1.0))) > 1e-6:
                    self.cfg["mouse"]["sensitivity"] = round(value, 2)
                    changed.append(f"sensitivity={self.cfg['mouse']['sensitivity']}")
            if "wheel_ratio" in mouse:
                try:
                    value = max(0.2, min(5.0, float(mouse["wheel_ratio"])))
                except (TypeError, ValueError):
                    value = None
                if value is not None and abs(value - float(self.cfg["mouse"].get("wheel_ratio", 1.5))) > 1e-6:
                    self.cfg["mouse"]["wheel_ratio"] = round(value, 2)
                    changed.append(f"wheel_ratio={self.cfg['mouse']['wheel_ratio']}")
            if "inertia" in mouse:
                inertia = bool(mouse["inertia"])
                if inertia != bool(self.cfg["mouse"].get("inertia", True)):
                    self.cfg["mouse"]["inertia"] = inertia
                    changed.append(f"inertia={inertia}")
        ime = msg.get("ime")
        if isinstance(ime, dict) and ime.get("voice_mode") in ("hold", "toggle"):
            if ime["voice_mode"] != self.cfg["ime"].get("voice_mode"):
                self.cfg["ime"]["voice_mode"] = ime["voice_mode"]
                changed.append(f"voice_mode={ime['voice_mode']}")
        if changed:
            try:
                config.save_config(self.cfg)
            except Exception as exc:
                self.logger.warning("保存 config.json 失败: %s", exc)
            self.logger.info("配置已更新: %s", ", ".join(changed))
        await self._send(ws, {**self._config_payload(), "saved": bool(changed)})

    def _record_debug(self, msg: dict[str, Any]) -> None:
        try:
            self._audio_peak = max(0.0, float(msg.get("peak", 0.0) or 0.0))
            self._audio_peak_at = time.time()
        except (TypeError, ValueError):
            pass
        self.logger.debug("前端诊断: bytes=%s peak=%s", msg.get("bytes"), msg.get("peak"))

    # ---- 默认麦克风自动切换（二期，可配置） ----
    def _default_input_state(self) -> dict[str, Any]:
        return {
            "enabled": self._default_input_enabled,
            "switched": self._default_input_switched,
            "message": self._default_input_message,
            "keyword": self.cfg.get("audio", {}).get("input_device_keyword", ""),
        }

    def _maybe_switch_default_input(self) -> None:
        if not self._default_input_enabled:
            self._default_input_message = "未启用自动切换"
            return
        keyword = str(self.cfg.get("audio", {}).get("input_device_keyword", "") or "")
        ok, message = self.backend.switch_default_input(keyword)
        self._default_input_switched = ok
        self._default_input_message = message
        if ok:
            self.logger.info("默认麦克风切换: %s", message)
        else:
            self.logger.warning("默认麦克风切换未生效: %s", message)

    def _restore_default_input(self) -> None:
        if not self._default_input_switched:
            return
        ok, message = self.backend.restore_default_input()
        self._default_input_switched = False
        self._default_input_message = message
        self.logger.info("默认麦克风恢复: %s", message)

    # ---- 本地驱动（声卡桥接）检测与卸载 ----
    def driver_status(self) -> dict[str, Any]:
        """返回当前平台声卡驱动状态，结果带 5 秒缓存避免高频枚举。"""
        now = time.time()
        if self._driver_status is not None and now - self._driver_at < 5:
            return self._driver_status
        self._driver_status = inspect_driver(self.cfg)
        self._driver_at = now
        return self._driver_status

    def uninstall_driver(self) -> tuple[bool, str]:
        """执行当前平台驱动卸载动作，并强制刷新检测缓存。"""
        desc = self.driver_status()
        ok, message = uninstall_driver(desc)
        self._driver_status = None
        self._driver_at = 0.0
        self.logger.info("驱动卸载: ok=%s %s", ok, message)
        return ok, message

    def rotate_pair_code(self) -> str:
        """生成并保存新的 6 位配对码，立即对后续鉴权生效（已连接会话保持）。"""
        old = str(self.cfg.get("pair_code", "") or "")
        new_code = config.generate_pair_code(exclude=old)
        self.cfg["pair_code"] = new_code
        try:
            config.save_config(self.cfg)
        except Exception:
            self.cfg["pair_code"] = old
            raise
        self.logger.info("配对码已更换（已连接会话保持，新连接需使用新配对码）")
        return new_code

    def clear_recordings(self) -> dict:
        """清空本地落盘音频文件；正在写入的当前文件保留，不影响本次收音。"""
        active = str(getattr(self.audio, "current_file", "") or "")
        result = clear_recording_files(self.audio.save_dir, keep={active} if active else None)
        self.logger.info("清空本地音频落盘：删除=%s 释放=%s 失败=%s",
                         result["deleted"], result["freed"], len(result["failed"]))
        return result

    def set_save_enabled(self, enabled: bool) -> bool:
        """调试用热切换音频本地落盘，立即更新运行时并写回 config.json。"""
        enabled = bool(enabled)
        audio_cfg = self.cfg.setdefault("audio", {})
        old = bool(audio_cfg.get("save_enabled", False))
        self.audio.set_save_enabled(enabled)
        audio_cfg["save_enabled"] = enabled
        try:
            config.save_config(self.cfg)
        except Exception:
            audio_cfg["save_enabled"] = old
            self.audio.set_save_enabled(old)
            raise
        self.logger.info("音频本地落盘已%s", "开启（下一次收音写入）" if enabled else "关闭")
        return enabled

    def _discovery_info(self) -> dict[str, Any]:
        return {
            "name": "VOBE",
            "hostname": socket.gethostname(),
            "ips": [self._lan_ip()],
            "port": int(self.cfg.get("port", 8080)),
            "https": self._cert_pair is not None,
            "pair_code": str(self.cfg.get("pair_code", "")),
        }

    def _record_instruction(self, label: str) -> None:
        self._last_instruction = label or "—"
        self._last_instruction_time = time.strftime("%H:%M:%S")

    def _ime_hotkey(self) -> str:
        trigger = str(self.cfg["ime"].get("voice_trigger", "off")).lower()
        if trigger in ("off", "none"):
            return ""
        hotkey = str(self.cfg["ime"].get("voice_hotkey", "") or "").strip()
        if trigger == "wechat" and not hotkey:
            hotkey = default_wechat_hotkey()
        return hotkey

    def _ime_trigger_start(self, label: str = "") -> None:
        hotkey = self._ime_hotkey()
        if label:
            self._record_instruction(label)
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
        client_key = id(ws)
        self._clients[client_key] = {"peer": peer, "since": time.strftime("%H:%M:%S"), "authed": False}
        self.logger.info("设备连接: %s，当前连接数 %d", peer, self._ws_count)
        try:
            async for msg in ws:
                try:
                    if msg.type == WSMsgType.BINARY:
                        session.require_auth()
                        self.audio.feed(msg.data)
                        self.rt_output.feed(msg.data)
                    elif msg.type == WSMsgType.TEXT:
                        await self._handle_text(ws, session, msg.data)
                        if session.authenticated:
                            self._clients[client_key]["authed"] = True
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
            self.rt_output.stop()
            self._clients.pop(client_key, None)
            self._ws_count -= 1
            if self._ws_count == 0:
                self._connect_started_at = None
                self._restore_default_input()
            self.logger.info("设备断开: %s，当前连接数 %d", peer, self._ws_count)
        return ws

    async def status_handler(self, request: web.Request) -> web.Response:
        uptime = ""
        if self._connect_started_at:
            elapsed = int(time.time() - self._connect_started_at)
            uptime = f"{elapsed // 3600:02d}:{(elapsed % 3600) // 60:02d}:{elapsed % 60:02d}"
        payload = {
            "version": APP_VERSION,
            "platform": self.backend.platform_name,
            "platform_display": self.backend.display_name,
            "platform_permission": {
                "ok": self._permission_ok,
                "message": self._permission_message,
            },
            "host": self.cfg["host"],
            "port": self.cfg["port"],
            "pair_code": self.cfg["pair_code"],
            "title": self.cfg["web"].get("title", "VOBE"),
            "audio": {
                **self.cfg["audio"],
                "stats": self.audio.stats(),
                "rt_output": self.rt_output.status(),
                "level": {
                    "peak": round(self._audio_peak, 4),
                    "at": self._audio_peak_at,
                },
            },
            "mouse": self.cfg["mouse"],
            "shortcuts": self.cfg["web"].get("shortcuts", []),
            "ime": self.cfg["ime"],
            "connected": self._ws_count,
            "clients": list(self._clients.values()),
            "default_input": self._default_input_state(),
            "audio_driver": self.driver_status(),
            "discovery": {
                "enabled": self._discovery.enabled,
                "running": self._discovery.running,
            },
            "last_instruction": self._last_instruction,
            "last_instruction_time": self._last_instruction_time,
            "session_uptime": uptime,
            "lan_ip": self._lan_ip(),
            "https_enabled": self._cert_pair is not None,
            "cert_error": self._cert_error,
            "cert_debug": self._cert_debug,
            "server_id": id(self),
            "cert_dir": str(config.CERT_DIR),
            "cert_pair": [str(p) for p in self._cert_pair] if self._cert_pair else None,
            "tls_bound": self._tls_bound,
            "startup_log": self._startup_log,
            "startup_error": self._startup_error,
            "entry_marks": self._entry_marks,
        }
        return web.json_response(payload)

    async def debug_handler(self, request: web.Request) -> web.Response:
        return web.json_response({
            "server_id": id(self),
            "pid": os.getpid(),
            "tls_bound": self._tls_bound,
            "https_enabled": self._cert_pair is not None,
            "startup_log": self._startup_log,
            "startup_error": self._startup_error,
            "entry_marks": self._entry_marks,
            "cert_pair": [str(p) for p in self._cert_pair] if self._cert_pair else None,
            "module": __name__,
            "frozen": bool(getattr(sys, "frozen", False)),
            "meipass": getattr(sys, "_MEIPASS", None),
            "module_file": getattr(sys.modules.get("src.dashboard"), "__file__", "missing"),
        })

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
        app.router.add_get("/api/debug", self.debug_handler)
        app.router.add_get("/api/qrcode", self.qrcode_handler)
        app.router.add_static("/static", path=config.STATIC_DIR, name="static")
        app.on_startup.append(self._on_startup)
        app.on_cleanup.append(self._on_cleanup)
        return app

    async def _on_startup(self, app: web.Application) -> None:
        self._discovery.start()

    async def _on_cleanup(self, app: web.Application) -> None:
        self._discovery.stop()
        self._restore_default_input()

    async def index_handler(self, request: web.Request) -> web.Response:
        index_path = config.STATIC_DIR / "index.html"
        return web.FileResponse(index_path)


def create_app(cfg: dict, logger: logging.Logger) -> web.Application:
    server = VobeServer(cfg, logger)
    create_app._last_server = server  # type: ignore[attr-defined]
    app = server.build_app()
    # aiohttp.Application 是 MutableMapping，app["_vobe_server"] 不会变成同名属性；
    # 同时写入属性，兼容 getattr(app, "_vobe_server") 的读取方式。
    app["_vobe_server"] = server
    try:
        setattr(app, "_vobe_server", server)
    except Exception:
        pass
    return app


def server_of(app: Any) -> VobeServer | None:
    """从 aiohttp Application 取回 VobeServer 实例（属性与映射两种方式都兼容）。"""
    if app is None:
        return None
    server = getattr(app, "_vobe_server", None)
    if server is not None:
        return server
    try:
        return app.get("_vobe_server")  # type: ignore[union-attr]
    except Exception:
        return None


def bind_tls(server: VobeServer) -> ssl.SSLContext | None:
    """集中构造 TLS 上下文，避免看板线程、命令行入口各自复制遗漏。"""
    cert_pair = server.ensure_cert_pair()
    if cert_pair is None:
        return None
    ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ssl_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ssl_ctx.load_cert_chain(cert_pair[0], cert_pair[1])
    server.mark_tls_bound()
    server.log_startup("TLS context 已集中加载并准备绑定站点")
    return ssl_ctx

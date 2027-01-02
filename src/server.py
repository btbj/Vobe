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
from urllib.parse import urlsplit

from aiohttp import web, WSMsgType

from . import auth, config, i18n
from .core.audio_bridge import AudioRecorder, clear_recordings as clear_recording_files
from .core.discovery import DiscoveryBroadcaster
from .core.driver_check import inspect_driver, uninstall_driver
from .core.platform.factory import create_backend, default_wechat_hotkey
from .core.rt_output import RealtimeAudioOutput
from .version import APP_VERSION

# WebSocket 未鉴权连接超时与配对失败限流参数
WS_AUTH_TIMEOUT_SECONDS = 8.0
WS_AUTH_MAX_FAILURES_PER_CONN = 5
WS_AUTH_FAIL_WINDOW_SECONDS = 60.0
WS_AUTH_MAX_FAILURES_PER_IP = 20
WS_AUTH_BLOCK_SECONDS = 60.0


def _origin_tuple(origin: str) -> tuple[str, str, int] | None:
    """把 Origin 规范化为 (scheme, hostname, port)，非法值返回 None。"""
    raw = str(origin or "").strip()
    if not raw:
        return None
    try:
        parts = urlsplit(raw)
        if parts.path not in ("", "/") or parts.query or parts.fragment:
            return None
        scheme = (parts.scheme or "").lower()
        if scheme not in ("http", "https") or not parts.hostname:
            return None
        port = parts.port
    except ValueError:
        return None
    if port is None:
        port = 443 if scheme == "https" else 80
    return scheme, parts.hostname.lower(), int(port)


def _host_header_tuple(host_header: str, scheme: str) -> tuple[str, int] | None:
    """解析 Host 请求头为 (hostname, port)，拒绝带路径或非法端口的伪造值。"""
    raw = str(host_header or "").strip()
    if not raw:
        return None
    try:
        parts = urlsplit(f"{scheme}://{raw}")
        if parts.path not in ("", "/") or parts.query or parts.fragment:
            return None
        hostname = parts.hostname
        port = parts.port
    except ValueError:
        return None
    if not hostname:
        return None
    if port is None:
        port = 443 if scheme == "https" else 80
    return hostname.lower(), int(port)


class VobeServer:
    def __init__(self, cfg: dict, logger: logging.Logger):
        self.cfg = cfg
        self.logger = logger
        self.backend = create_backend()
        self._permission_code = ""
        self._permission_params: dict[str, Any] = {}
        try:
            self._permission_ok, permission_message = self.backend.permission_status()
            self._set_permission_message(self._permission_ok, permission_message)
        except Exception as exc:
            self._permission_ok = False
            self._permission_code = (
                f"msg.perm.{self.backend.platform_name}.error"
                if i18n.has_key(f"msg.perm.{self.backend.platform_name}.error")
                else "msg.perm.generic.error"
            )
            self._permission_params = {"detail": str(exc)}
            self._permission_message = self._t(self._permission_code, self._permission_params)
        if not self._permission_ok:
            i18n.log_event(
                self.logger, "warning", "log.ws.permission_failed",
                {
                    "platform": self.backend.platform_name,
                    "message": i18n.LocalizedText(self._permission_code, self._permission_params),
                },
            )
        self.audio = AudioRecorder(
            save_enabled=bool(cfg["audio"].get("save_enabled", False)),
            save_dir=config.BASE_DIR / cfg["audio"].get("save_path", "recordings"),
            logger=logger,
        )
        self.rt_output = RealtimeAudioOutput(
            cfg["audio"], logger, on_fatal=self._on_rt_output_fatal_threadsafe
        )
        self._loop: asyncio.AbstractEventLoop | None = None
        self._ime_held = False
        self._ime_active_hotkey = ""
        self._ime_owner: int | None = None
        self._audio_owner: int | None = None
        self._audio_owner_peer = ""
        self._audio_recording_id = 0
        self._audio_started_at: float | None = None
        self._ws_count = 0
        self._clients: dict[int, dict[str, Any]] = {}
        self._ws_conns: dict[int, web.WebSocketResponse] = {}
        self._auth_conn_failures: dict[int, int] = {}
        self._auth_fail_by_peer: dict[str, list[float]] = {}
        self._auth_block_until: dict[str, float] = {}
        self._default_input_enabled = bool(cfg.get("audio", {}).get("auto_switch_input", False))
        self._default_input_switched = False
        self._default_input_message = self._t("msg.di.off")
        self._default_input_message_code = "msg.di.off"
        self._default_input_params: dict[str, Any] = {}
        self._default_input_code = "off"
        self._default_input_cli_missing = False
        self._routing_cache: dict[str, Any] | None = None
        self._routing_at = 0.0
        self._audio_peak = 0.0
        self._audio_peak_at = 0.0
        self._last_instruction = "—"
        self._last_instruction_code = ""
        self._last_instruction_params: dict[str, Any] = {}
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
        self._cert_debug.append("TLS context bound to site")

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

    # ---- 多语言消息辅助 ----
    def _t(self, code: str, params: dict[str, Any] | None = None) -> str:
        return i18n.render(code, params, self._effective_locale())

    def _msg_payload(self, code: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return i18n.message_fields(code, params, self._effective_locale())

    def _error_payload(self, code: str, message_code: str,
                       params: dict[str, Any] | None = None,
                       **extra: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {"type": "error"}
        if code:
            payload["code"] = code
        payload.update(self._msg_payload(message_code, params))
        payload.update(extra)
        return payload

    def _localize_message(self, message: Any) -> str:
        if isinstance(message, i18n.LocalizedText):
            return message.localized(self._effective_locale())
        if hasattr(message, "code") and hasattr(message, "params"):
            return i18n.render(getattr(message, "code"), getattr(message, "params"), self._effective_locale())
        return str(message)

    def _set_permission_message(self, ok: bool, message: Any) -> None:
        self._permission_ok = bool(ok)
        code = str(getattr(message, "code", "") or "")
        params = dict(getattr(message, "params", {}) or {})
        if not code:
            code = "msg.perm.generic.ready" if ok else "msg.perm.generic.error"
            params = {} if ok else {"detail": str(message)}
        self._permission_code = code
        self._permission_params = params
        self._permission_message = self._localize_message(message if code == getattr(message, "code", "") else i18n.LocalizedText(code, params))

    def _set_default_input_result(self, ok: bool, message: Any) -> None:
        code = str(getattr(message, "code", "") or "")
        params = dict(getattr(message, "params", {}) or {})
        semantic_map = {
            "msg.di.off": "off",
            "msg.di.cli_missing": "cli_missing",
            "msg.di.no_keyword": "no_keyword",
            "msg.di.no_virtual_keyword": "no_keyword",
            "msg.di.not_found": "not_found",
            "msg.di.no_devices": "not_found",
            "msg.di.no_sources": "not_found",
            "msg.di.already": "already",
            "msg.di.switched": "switched",
            "msg.di.switch_failed": "switch_failed",
            "msg.di.list_failed": "switch_failed",
            "msg.di.verify_failed": "switch_failed",
            "msg.di.restored": "restored",
            "msg.di.restore_failed": "restore_failed",
            "msg.di.no_saved": "no_saved",
            "msg.di.untouched": "untouched",
            "msg.di.not_implemented": "not_implemented",
        }
        semantic = semantic_map.get(code, "switched" if ok else "failed")
        self._default_input_message_code = code
        self._default_input_params = params
        self._default_input_code = semantic
        self._default_input_cli_missing = code == "msg.di.cli_missing"
        self._default_input_message = self._localize_message(message)

    def _instruction_payload(self) -> dict[str, Any]:
        code = str(getattr(self, "_last_instruction_code", "") or "")
        params = dict(getattr(self, "_last_instruction_params", {}) or {})
        if code:
            return {
                "last_instruction": i18n.render(code, params, self._effective_locale()),
                "last_instruction_code": code,
                "last_instruction_params": i18n.localize_value(params, self._effective_locale()),
            }
        return {
            "last_instruction": getattr(self, "_last_instruction", "—"),
            "last_instruction_code": "",
            "last_instruction_params": {},
        }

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
            i18n.log_event(self.logger, "info", "log.cert.reused", {"path": crt})
            self._cert_debug.append("reused existing certificate")
            return crt, key
        self._cert_debug.append(f"crt_exists={crt.exists()} key_exists={key.exists()} dir={crt.parent}")
        i18n.log_event(
            self.logger, "info", "log.cert.mismatch",
            {"crt": crt.exists(), "key": key.exists()},
        )

        try:
            self._cert_error = ""
            i18n.log_event(self.logger, "info", "log.cert.generating", {"host": cert_host})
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
            self._cert_debug.append(f"certificate generated: {crt}")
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
            i18n.log_event(
                self.logger, "error", "log.cert.failed",
                {"detail": str(exc)}, exc_info=True,
            )
            self._https_enabled = False
            if crt.parent.exists():
                try:
                    i18n.log_event(
                        self.logger, "warning", "log.cert.dir_writable",
                        {"path": crt.parent},
                    )
                except Exception:
                    pass
            else:
                self._cert_error = f"Certificate directory does not exist: {crt.parent}"
            return None

    async def _send(self, ws: web.WebSocketResponse, payload: dict[str, Any]) -> None:
        await ws.send_str(json.dumps(payload, ensure_ascii=False))

    async def _handle_text(self, ws: web.WebSocketResponse, session: auth.AuthSession,
                           text: str, client_key: int | None = None) -> None:
        if client_key is None:
            client_key = id(ws)
        try:
            msg = json.loads(text)
        except json.JSONDecodeError:
            await self._send(ws, {"type": "error", **self._msg_payload("err.bad_json")})
            return

        mtype = msg.get("type")

        if mtype == "auth":
            self._ensure_auth_guard()
            peer = self._auth_peer(client_key)
            was_authenticated = session.authenticated
            ok = session.authenticate(msg.get("code", ""), str(self.cfg.get("pair_code", "")))
            if not ok:
                failures, ip_blocked = self._record_auth_failure(client_key, peer)
                await self._send(ws, {"type": "auth_result", "ok": False, "token": ""})
                i18n.log_event(
                    self.logger, "warning", "log.auth.failed",
                    {
                        "peer": peer or "?",
                        "failures": failures,
                        "blocked": i18n.LocalizedText("log.auth.blocked_suffix") if ip_blocked else "",
                    },
                )
                if ip_blocked or failures >= WS_AUTH_MAX_FAILURES_PER_CONN:
                    try:
                        await ws.close(
                            code=4029 if ip_blocked else 4003,
                            message=b"too many attempts" if ip_blocked else b"auth failed",
                        )
                    except Exception:
                        pass
                return
            self._reset_auth_failures(client_key, peer)
            new_code = str(self.cfg.get("pair_code", ""))
            if not was_authenticated:
                rotate_enabled = bool(
                    self.cfg.get("security", {}).get("rotate_pair_code_after_pairing", True)
                )
                if rotate_enabled:
                    try:
                        new_code = self._rotate_pair_code_after_pairing()
                    except Exception as exc:
                        i18n.log_event(
                            self.logger, "warning", "log.auth.rotate_failed",
                            {"detail": str(exc)},
                        )
                        new_code = str(self.cfg.get("pair_code", ""))
                replaced = await self._evict_other_sessions(client_key, reason="replaced")
                i18n.log_event(
                    self.logger, "info", "log.auth.success",
                    {"code": new_code},
                )
            else:
                replaced = False
            self._maybe_switch_default_input()
            await self._send(ws, {
                "type": "auth_result",
                "ok": True,
                "token": session.token,
                "pair_code": new_code,
                "audio_state": self._audio_uplink_state(viewer_key=client_key),
            })
            if replaced:
                await self._broadcast_audio_state("replaced")
            return

        session.require_auth()

        if mtype == "audio_start":
            # 仅允许单台设备持有录音；另一连接占用中时拒绝，绝不停止当前录音。
            if self._audio_owner not in (None, client_key):
                await self._send(ws, self._error_payload(
                    "audio_busy", "err.voice_busy", reason="voice",
                    audio_state=self._audio_uplink_state(viewer_key=client_key),
                ))
                return
            if self._ime_owner not in (None, client_key):
                await self._send(ws, self._error_payload(
                    "audio_busy", "err.hotkey_busy", reason="hotkey",
                    audio_state=self._audio_uplink_state(viewer_key=client_key),
                ))
                return
            # 同一连接重复 audio_start：先结束上一轮再分配新的录音编号
            if self._audio_owner == client_key:
                await self._stop_audio_resources()
                self._release_ime_for(client_key)
            self._audio_owner = client_key
            self._audio_owner_peer = str(self._clients.get(client_key, {}).get("peer", ""))
            self._audio_recording_id += 1
            self._audio_started_at = time.time()
            self.audio.start()
            try:
                # 音频设备导入、枚举与打开可能阻塞，放到线程池避免卡住事件循环
                await asyncio.to_thread(self.rt_output.start)
            except Exception:
                i18n.log_event(
                    self.logger, "error", "log.rt.start_failed", exc_info=True
                )
            self._invalidate_audio_routing()
            i18n.log_event(
                self.logger, "info", "log.audio.started",
                {"recording_id": self._audio_recording_id,
                 "owner": self._audio_owner_peer or client_key},
            )
            await self._send(ws, {
                "type": "audio_started",
                "recording_id": self._audio_recording_id,
                "active": True,
                "rt_output": self.rt_output.status() if hasattr(self.rt_output, "status") else {},
            })
            await self._broadcast_audio_state("started")
        elif mtype == "audio_end":
            if self._audio_owner is None:
                await self._send(ws, {
                    "type": "audio_ended",
                    "recording_id": 0,
                    "active": False,
                    "audio_state": self._audio_uplink_state(viewer_key=client_key),
                })
                return
            if self._audio_owner != client_key:
                await self._send(ws, self._error_payload(
                    "audio_not_owner", "err.not_owner",
                    audio_state=self._audio_uplink_state(viewer_key=client_key),
                ))
                return
            requested_id = msg.get("recording_id")
            if requested_id not in (None, "", 0, "0"):
                try:
                    requested_id_int = int(requested_id)
                except (TypeError, ValueError):
                    requested_id_int = -1
                if requested_id_int != self._audio_recording_id:
                    await self._send(ws, self._error_payload(
                        "audio_stale", "err.stale_session",
                        audio_state=self._audio_uplink_state(viewer_key=client_key),
                    ))
                    return
            ended_id = self._audio_recording_id
            # 客户端在最后一个音频分片发送完成后才发 audio_end；先停录音器，
            # 再等待实时输出把缓冲尾音解码播放完，最后才释放输入法语音热键。
            try:
                self.audio.stop()
            except Exception:
                i18n.log_event(
                    self.logger, "error", "log.audio.stop_failed", exc_info=True
                )
            finish_result = await self._await_audio_output_finish()
            self._invalidate_audio_routing()
            cleared = False
            if self._audio_owner == client_key:
                self._audio_owner = None
                self._audio_owner_peer = ""
                self._audio_started_at = None
                self._release_ime_for(client_key)
                cleared = True
            i18n.log_event(
                self.logger, "info", "log.audio.ended",
                {
                    "recording_id": ended_id,
                    "result": i18n.LocalizedText(self._finish_result_code(finish_result)),
                },
            )
            if not getattr(ws, "closed", False):
                try:
                    await self._send(ws, {
                        "type": "audio_ended",
                        "recording_id": ended_id,
                        "active": False,
                        "output_result": finish_result,
                        "reason": "normal",
                        "audio_state": self._audio_uplink_state(viewer_key=client_key),
                    })
                except Exception:
                    i18n.log_event(
                        self.logger, "debug", "log.audio.send_ended_failed"
                    )
            if cleared:
                await self._broadcast_audio_state("ended")
        elif mtype == "ime_voice_start":
            if self._audio_owner not in (None, client_key) or self._ime_owner not in (None, client_key):
                await self._send(ws, self._error_payload(
                    "voice_busy", "err.voice_busy",
                    audio_state=self._audio_uplink_state(viewer_key=client_key),
                ))
                return
            self._ime_owner = client_key
            self._ime_trigger_start(str(msg.get("label") or "").strip())
        elif mtype == "ime_voice_end":
            if (
                self._ime_owner is not None
                and self._ime_owner != client_key
            ) or (
                self._ime_owner is None
                and self._audio_owner not in (None, client_key)
            ):
                await self._send(ws, self._error_payload(
                    "voice_not_owner", "err.not_ime_owner",
                    audio_state=self._audio_uplink_state(viewer_key=client_key),
                ))
                return
            self._release_ime_for(client_key)
        elif mtype == "key":
            self.backend.press_combo(msg.get("code", ""))
            label = msg.get("label") or msg.get("code", "")
            self._record_instruction_code("instr.key", {"label": label})
            i18n.log_event(self.logger, "info", "log.action.key", {"code": msg.get("code")})
        elif mtype == "mouse_move":
            sens = float(self.cfg.get("mouse", {}).get("sensitivity", 1.0))
            dx = round(msg.get("dx", 0) * sens)
            dy = round(msg.get("dy", 0) * sens)
            if dx or dy:
                self.backend.move_relative(dx, dy)
        elif mtype == "click":
            button = msg.get("button", "left")
            self.backend.click(button, bool(msg.get("double", False)))
            code = "instr.mouse.left" if button == "left" else "instr.mouse.right"
            self._record_instruction_code(code)
            i18n.log_event(self.logger, "info", "log.action.mouse_click", {"button": button})
        elif mtype == "wheel":
            self.backend.wheel(msg.get("delta", 120))
            self._record_instruction_code("instr.wheel")
            i18n.log_event(
                self.logger, "info", "log.action.mouse_wheel",
                {"delta": msg.get("delta", 120)},
            )
        elif mtype == "debug":
            if self._audio_owner == client_key:
                self._record_debug(msg)
        elif mtype == "config_get":
            await self._send(ws, self._config_payload())
        elif mtype == "config_set":
            await self._handle_config_set(ws, msg)
        else:
            await self._send(ws, {"type": "error", **self._msg_payload(
                "err.bad_message", {"type": str(mtype)}
            )})

    def _effective_locale(self) -> str:
        """按配置值解析当前生效语言（auto 跟随系统；仅系统中文优先 zh-CN，其余回退 en-US）。"""
        return i18n.resolve_locale(self.cfg.get("locale", i18n.AUTO_SETTING))

    def _locale_setting(self) -> str:
        """规范化后的语言配置值：auto / zh-CN / en-US。"""
        normalized = i18n.normalize_locale_setting(self.cfg.get("locale", i18n.AUTO_SETTING))
        return normalized or i18n.AUTO_SETTING

    def _config_payload(self) -> dict[str, Any]:
        return {
            "type": "config",
            "mouse": self.cfg["mouse"],
            "shortcuts": config.normalize_shortcuts(self.cfg["web"].get("shortcuts", [])),
            "ime": self.cfg["ime"],
            "default_input": self._default_input_state(),
            "locale": self._effective_locale(),
            "locale_setting": self._locale_setting(),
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
        audio = msg.get("audio")
        if isinstance(audio, dict) and "auto_switch_input" in audio:
            target = bool(audio["auto_switch_input"])
            if target != self._default_input_enabled:
                self.cfg.setdefault("audio", {})["auto_switch_input"] = target
                self.set_default_input_enabled(target)
                changed.append(f"auto_switch_input={target}")
        if "locale" in msg:
            normalized = i18n.normalize_locale_setting(msg.get("locale"))
            if normalized is None:
                i18n.log_event(
                    self.logger, "warning", "log.config.invalid_locale",
                    {"value": repr(msg.get("locale"))},
                )
            elif normalized != self._locale_setting():
                self.cfg["locale"] = normalized
                i18n.set_locale(i18n.resolve_locale(normalized))
                changed.append(f"locale={normalized}")
        if changed:
            try:
                config.save_config(self.cfg)
            except Exception as exc:
                i18n.log_event(
                    self.logger, "warning", "log.config.save_failed",
                    {"detail": str(exc)},
                )
            i18n.log_event(
                self.logger, "info", "log.config.saved",
                {"changes": ", ".join(changed)},
            )
        await self._send(ws, {**self._config_payload(), "saved": bool(changed)})

    def _record_debug(self, msg: dict[str, Any]) -> None:
        try:
            self._audio_peak = max(0.0, float(msg.get("peak", 0.0) or 0.0))
            self._audio_peak_at = time.time()
        except (TypeError, ValueError):
            pass
        i18n.log_event(
            self.logger, "debug", "log.debug.frontend",
            {"bytes": msg.get("bytes"), "peak": msg.get("peak")},
        )

    # ---- 配对码轮换与语音会话归属 ----
    def _rotate_pair_code_after_pairing(self) -> str:
        """成功配对后为下一次配对生成新的 6 位码并持久化。"""
        return self.rotate_pair_code()

    def _pair_url(self) -> str:
        """带当前配对码的扫码地址：一次扫码即消费，配对后旧码自动失效。"""
        code = str(self.cfg.get("pair_code", "") or "")
        base = self._base_url()
        if code:
            return f"{base}?code={code}"
        return base

    @staticmethod
    def _is_local_request(request: web.Request) -> bool:
        remote = str(request.remote or "")
        return remote in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    def _trusted_ws_hosts(self) -> set[str]:
        """可信的 Host 主机名集合，用于阻止 DNS 重绑定访问 WebSocket。"""
        security = self.cfg.get("security", {}) or {}
        hosts = {"localhost", "127.0.0.1", "::1"}
        cert_host = str(security.get("cert_host") or "").strip().lower()
        if cert_host:
            hosts.add(cert_host)
        try:
            hosts.add(str(self._lan_ip()).lower())
        except Exception:
            pass
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, proto=socket.IPPROTO_TCP):
                addr = info[4][0]
                if addr:
                    hosts.add(str(addr).split("%", 1)[0].lower())
        except Exception:
            pass
        for item in security.get("allowed_origins", []) or []:
            parsed = _origin_tuple(str(item))
            if parsed:
                hosts.add(parsed[1])
        return hosts

    def _ws_origin_allowed(self, request: web.Request) -> bool:
        """校验 WebSocket 握手的 Host 与 Origin；缺失 Origin 留给非浏览器客户端。"""
        scheme = str(getattr(request, "scheme", "http") or "http").lower()
        host_header = str(getattr(request, "host", "") or "")
        host_pair = _host_header_tuple(host_header, scheme)
        if host_pair is None:
            return False
        hostname, host_port = host_pair
        if hostname not in self._trusted_ws_hosts():
            return False
        headers = getattr(request, "headers", None) or {}
        raw_origin = headers.get("Origin") if hasattr(headers, "get") else None
        if raw_origin is None or not str(raw_origin).strip():
            # 非浏览器客户端（自检/脚本）通常不带 Origin；仍必须通过配对鉴权。
            return True
        origin = _origin_tuple(str(raw_origin))
        if origin is None:
            return False
        if origin == (scheme, hostname, host_port):
            return True
        allowed_raw = (self.cfg.get("security", {}) or {}).get("allowed_origins", []) or []
        allowed = {
            parsed for parsed in (_origin_tuple(str(item)) for item in allowed_raw)
            if parsed is not None
        }
        return origin in allowed

    def _ensure_auth_guard(self) -> None:
        if not hasattr(self, "_auth_conn_failures"):
            self._auth_conn_failures = {}
        if not hasattr(self, "_auth_fail_by_peer"):
            self._auth_fail_by_peer = {}
        if not hasattr(self, "_auth_block_until"):
            self._auth_block_until = {}

    def _auth_peer(self, client_key: int | None) -> str:
        if client_key is None:
            return ""
        info = getattr(self, "_clients", {}).get(client_key, {}) or {}
        return str(info.get("peer", "") or "")

    def _auth_block_remaining(self, peer: str) -> float:
        self._ensure_auth_guard()
        key = str(peer or "")
        if not key:
            return 0.0
        now = time.time()
        until = float(self._auth_block_until.get(key, 0.0) or 0.0)
        if until > now:
            return until - now
        if until:
            self._auth_block_until.pop(key, None)
        return 0.0

    def _record_auth_failure(self, client_key: int | None, peer: str) -> tuple[int, bool]:
        self._ensure_auth_guard()
        now = time.time()
        conn_key = client_key if client_key is not None else -1
        count = int(self._auth_conn_failures.get(conn_key, 0)) + 1
        self._auth_conn_failures[conn_key] = count
        blocked = False
        key = str(peer or "")
        if key:
            recent = [
                t for t in self._auth_fail_by_peer.get(key, [])
                if now - t <= WS_AUTH_FAIL_WINDOW_SECONDS
            ]
            recent.append(now)
            if len(recent) >= WS_AUTH_MAX_FAILURES_PER_IP:
                self._auth_block_until[key] = now + WS_AUTH_BLOCK_SECONDS
                self._auth_fail_by_peer[key] = []
                blocked = True
            else:
                self._auth_fail_by_peer[key] = recent
        return count, blocked

    def _reset_auth_failures(self, client_key: int | None, peer: str) -> None:
        self._ensure_auth_guard()
        if client_key is not None:
            self._auth_conn_failures.pop(client_key, None)
        if peer:
            self._auth_fail_by_peer.pop(peer, None)

    def _authed_count(self) -> int:
        return sum(1 for info in getattr(self, "_clients", {}).values() if info.get("authed"))

    def _on_rt_output_fatal_threadsafe(self, session_id: int, code: str, message: str) -> None:
        """解码/写入线程触发 fatal 时，安全地调度回 asyncio 事件循环处理。"""
        loop = getattr(self, "_loop", None)
        if loop is None or loop.is_closed():
            return
        try:
            asyncio.run_coroutine_threadsafe(
                self._handle_rt_output_fatal(session_id, code, message), loop
            )
        except Exception:
            i18n.log_event(
                self.logger, "error", "log.rt.dispatch_failed", exc_info=True
            )

    async def _handle_rt_output_fatal(self, session_id: int, code: str, message: str) -> None:
        """实时输出发生不可恢复错误：结束当前语音会话、释放热键并通知手机端。"""
        if self._audio_owner is None:
            return
        current_session = getattr(self.rt_output, "session_id", None)
        if current_session is not None and session_id != current_session:
            return
        owner_key = self._audio_owner
        owner_ws = self._ws_conns.get(owner_key)
        ended_id = self._audio_recording_id
        details = {}
        if hasattr(self.rt_output, "error_details"):
            try:
                details = self.rt_output.error_details() or {}
            except Exception:
                details = {}
        message_code = ""
        params: dict[str, Any] = {}
        if isinstance(details, dict) and details.get("code") == code:
            message_code = str(details.get("message_code") or "")
            params = dict(details.get("params") or {})
        if not message_code:
            candidate = f"rt.error.{code}"
            message_code = candidate if i18n.has_key(candidate) else "rt.error.generic"
            if code == "rt_overflow":
                params = {"reason": i18n.LocalizedText("rt.reason.unknown")}
        error_fields = self._msg_payload(message_code, params)
        i18n.log_event(
            self.logger, "warning", "log.rt.session_failed",
            {
                "recording_id": ended_id,
                "code": code,
                "message": error_fields["message"],
            },
        )
        try:
            self.audio.stop()
        except Exception:
            i18n.log_event(
                self.logger, "error", "log.audio.stop_failed", exc_info=True
            )
        try:
            await asyncio.to_thread(self.rt_output.stop)
        except Exception:
            i18n.log_event(
                self.logger, "error", "log.rt.stop_failed", exc_info=True
            )
        self._invalidate_audio_routing()
        if self._audio_owner == owner_key:
            self._audio_owner = None
            self._audio_owner_peer = ""
            self._audio_started_at = None
            self._release_ime_for(owner_key)
        if owner_ws is not None and not getattr(owner_ws, "closed", False):
            try:
                await self._send(owner_ws, {
                    "type": "rt_output_error",
                    "code": code,
                    **error_fields,
                    "recording_id": ended_id,
                })
            except Exception:
                i18n.log_event(
                    self.logger, "debug", "log.rt.send_error_failed"
                )
            try:
                await self._send(owner_ws, {
                    "type": "audio_ended",
                    "recording_id": ended_id,
                    "active": False,
                    "reason": "rt_error",
                    "output_result": "error",
                    "audio_state": self._audio_uplink_state(viewer_key=owner_key),
                })
            except Exception:
                i18n.log_event(
                    self.logger, "debug", "log.audio.send_ended_failed"
                )
        await self._broadcast_audio_state("rt_error")

    def _audio_uplink_state(self, viewer_key: int | None = None) -> dict[str, Any]:
        active = self._audio_owner is not None
        owner_ws = self._ws_conns.get(self._audio_owner) if self._audio_owner is not None else None
        owner_connected = bool(
            active and owner_ws is not None and not getattr(owner_ws, "closed", True)
        )
        state: dict[str, Any] = {
            "active": bool(active),
            "recording_id": int(self._audio_recording_id) if active else 0,
            "started_at": self._audio_started_at if active else None,
            "owner_connected": owner_connected,
        }
        if viewer_key is not None:
            state["owner"] = bool(active and self._audio_owner == viewer_key)
        return state

    async def _broadcast_audio_state(self, event: str = "changed") -> None:
        """向所有连接广播当前音频上行/录音归属状态，保证手机与看板同步。"""
        conns = list(self._ws_conns.items())
        for key, target in conns:
            if getattr(target, "closed", True):
                continue
            payload = {
                "type": "audio_state",
                "event": event,
                **self._audio_uplink_state(viewer_key=key),
            }
            try:
                await target.send_str(json.dumps(payload, ensure_ascii=False))
            except Exception:
                pass

    async def _stop_audio_resources(self) -> None:
        try:
            self.audio.stop()
        except Exception:
            i18n.log_event(
                self.logger, "error", "log.audio.stop_failed", exc_info=True
            )
        await self._stop_rt_output_only()

    async def _stop_rt_output_only(self) -> None:
        try:
            await asyncio.to_thread(self.rt_output.stop)
        except Exception:
            i18n.log_event(
                self.logger, "error", "log.rt.stop_failed", exc_info=True
            )
        self._invalidate_audio_routing()

    @staticmethod
    def _normalize_finish_result(result: Any) -> str:
        if isinstance(result, str) and result in ("finished", "timeout", "error", "idle"):
            return result
        if result is True:
            return "finished"
        if result is False:
            return "timeout"
        return "finished" if result else "error"

    @staticmethod
    def _finish_result_code(result: str) -> str:
        return {
            "finished": "msg.rt.finished",
            "timeout": "msg.rt.timeout",
            "error": "msg.rt.error",
            "idle": "msg.rt.no_session",
        }.get(result, "msg.rt.finished" if result else "msg.rt.error")

    @staticmethod
    def _finish_result_label(result: str) -> str:
        code = VobeServer._finish_result_code(result)
        return i18n.t(code) if i18n.has_key(code) else str(result)

    async def _await_audio_output_finish(self) -> str:
        """在线程池中等待实时输出收尾；收尾超时由 rt_output 按积压动态计算。"""
        loop = asyncio.get_running_loop()
        max_wait = float(getattr(self.rt_output, "max_drain_timeout", 5.0) or 5.0)
        try:
            result = await asyncio.wait_for(
                loop.run_in_executor(None, self.rt_output.finish),
                timeout=max_wait + 2.0,
            )
            return self._normalize_finish_result(result)
        except asyncio.TimeoutError:
            i18n.log_event(
                self.logger, "warning", "log.audio.finish_wait_timeout"
            )
        except Exception as exc:
            i18n.log_event(
                self.logger, "warning", "log.audio.finish_wait_error",
                {"detail": str(exc)},
            )
        try:
            await asyncio.wait_for(self._stop_rt_output_only(), timeout=3.0)
        except Exception:
            i18n.log_event(
                self.logger, "error", "log.audio.force_stop_failed", exc_info=True
            )
        return "timeout"

    def _release_ime_for(self, client_key: int) -> bool:
        """只释放属于指定连接的语音热键，避免误释放其他会话。"""
        if self._ime_owner is not None and self._ime_owner != client_key:
            return False
        changed = self._ime_owner == client_key or self._ime_held
        self._ime_release_safely()
        self._ime_owner = None
        return changed

    async def _cleanup_connection_state(
        self, client_key: int, reason: str, drain: bool = True
    ) -> bool:
        """连接断开/被替换时只清理该连接持有的录音与热键。

        正常断开（drain=True）会先等待实时输出尾音收尾（带超时兜底）再释放热键；
        被新配对强制接管（drain=False）则立即停止以尽快让新使用者接管。
        """
        changed = False
        if self._audio_owner == client_key:
            ended_id = self._audio_recording_id
            try:
                self.audio.stop()
            except Exception:
                i18n.log_event(
                    self.logger, "error", "log.audio.stop_failed", exc_info=True
                )
            if drain:
                finish_result = await self._await_audio_output_finish()
                self._invalidate_audio_routing()
                i18n.log_event(
                    self.logger, "info", "log.audio.owner_disconnected_drain",
                    {
                        "reason": reason,
                        "result": i18n.LocalizedText(self._finish_result_code(finish_result)),
                        "recording_id": ended_id,
                    },
                )
            else:
                await self._stop_rt_output_only()
                i18n.log_event(
                    self.logger, "info", "log.audio.owner_disconnected_stop",
                    {"reason": reason, "recording_id": ended_id},
                )
            if self._audio_owner == client_key:
                self._audio_owner = None
                self._audio_owner_peer = ""
                self._audio_started_at = None
                self._release_ime_for(client_key)
                changed = True
            elif self._ime_owner == client_key:
                self._release_ime_for(client_key)
                changed = True
        elif self._ime_owner == client_key:
            self._release_ime_for(client_key)
            changed = True
        return changed

    async def _evict_other_sessions(self, keep_key: int, reason: str = "replaced") -> bool:
        """新配对会话接管时，清理并关闭旧的已鉴权连接，确保同一时间只有一位使用者。"""
        changed = False
        for key in list(self._ws_conns.keys()):
            if key == keep_key:
                continue
            if not self._clients.get(key, {}).get("authed", False):
                # 未鉴权连接只关闭，不触碰全局音频/热键状态
                target = self._ws_conns.get(key)
                if target is not None and not target.closed:
                    try:
                        await asyncio.wait_for(target.close(code=4001, message=b"replaced"), timeout=0.5)
                    except Exception:
                        pass
                continue
            if await self._cleanup_connection_state(key, reason, drain=False):
                changed = True
            target = self._ws_conns.get(key)
            if target is not None and not target.closed:
                try:
                    await asyncio.wait_for(target.close(code=4001, message=b"replaced"), timeout=0.5)
                except Exception:
                    pass
            i18n.log_event(
                self.logger, "info", "log.session.replaced", {"client_id": key}
            )
        return changed

    # ---- 默认麦克风自动切换（二期，可配置） ----
    def _invalidate_audio_routing(self) -> None:
        self._routing_cache = None
        self._routing_at = 0.0

    def _audio_routing_state(self) -> dict[str, Any]:
        """汇总“声音送到哪里 / 输入法从哪个麦克风采音”，供看板直接展示。

        output_device 为实时输出实际解析到的设备名（启动后才有值），未启动时
        看板回退 output_keyword；current_input 为系统当前默认录音端名称，
        即输入法实际取音的麦克风。结果带 3 秒缓存，避免频繁调用平台音频 CLI。
        """
        now = time.time()
        cached = getattr(self, "_routing_cache", None)
        if cached is not None and now - float(getattr(self, "_routing_at", 0.0) or 0.0) < 3.0:
            return cached
        audio_cfg = self.cfg.get("audio", {}) or {}
        out_kw = str(audio_cfg.get("output_device_keyword") or "")
        in_kw = str(audio_cfg.get("input_device_keyword") or "")
        rt = self.rt_output.status() if hasattr(self.rt_output, "status") else {}
        current_input = ""
        try:
            getter = getattr(self.backend, "current_default_input", None)
            if callable(getter):
                current_input = str(getter() or "")
        except Exception:
            current_input = ""
        state: dict[str, Any] = {
            "output_keyword": out_kw,
            "output_device": str(rt.get("device") or ""),
            "output_running": bool(rt.get("running")),
            "output_enabled": bool(rt.get("enabled", True)),
            "output_error": str(rt.get("error") or ""),
            "output_error_code": str(rt.get("error_code") or ""),
            "output_disabled": not bool(rt.get("enabled", True)),
            "input_keyword": in_kw,
            "current_input": current_input,
            "input_switched": bool(getattr(self, "_default_input_switched", False)),
            "auto_switch_input": bool(getattr(self, "_default_input_enabled", False)),
        }
        # 结构化路由状态：供上层按字段判断，不再依赖中文括号标记。
        if state["output_error"]:
            state["output_code"] = "error"
        elif state["output_disabled"]:
            state["output_code"] = "disabled"
        elif state["output_device"]:
            state["output_code"] = "ready"
        elif out_kw:
            state["output_code"] = "configured"
        else:
            state["output_code"] = "missing"
        if current_input:
            state["input_code"] = "current"
        elif in_kw:
            state["input_code"] = "configured"
        else:
            state["input_code"] = "missing"
        state["input_missing"] = bool(not current_input and in_kw)
        self._routing_cache = state
        self._routing_at = now
        return state

    def _default_input_state(self) -> dict[str, Any]:
        code = str(getattr(self, "_default_input_message_code", "") or "")
        params = dict(getattr(self, "_default_input_params", {}) or {})
        message = (
            i18n.render(code, params, self._effective_locale())
            if code else getattr(self, "_default_input_message", "")
        )
        return {
            "enabled": self._default_input_enabled,
            "switched": self._default_input_switched,
            "message": message,
            "message_code": code,
            "params": i18n.localize_value(params, self._effective_locale()),
            "code": str(getattr(self, "_default_input_code", "") or ""),
            "cli_missing": bool(getattr(self, "_default_input_cli_missing", False)),
            "keyword": self.cfg.get("audio", {}).get("input_device_keyword", ""),
        }

    def set_default_input_enabled(self, enabled: bool) -> None:
        """运行期切换默认麦克风自动开关；开启时立即尝试切换，关闭时恢复原输入。"""
        self._default_input_enabled = bool(enabled)
        if enabled:
            self._maybe_switch_default_input()
        else:
            was_switched = self._default_input_switched
            self._restore_default_input()
            if not was_switched:
                self._default_input_message_code = "msg.di.off"
                self._default_input_params = {}
                self._default_input_code = "off"
                self._default_input_cli_missing = False
                self._default_input_message = self._t("msg.di.off")
        self._invalidate_audio_routing()

    def _maybe_switch_default_input(self) -> None:
        if not self._default_input_enabled:
            self._default_input_message_code = "msg.di.off"
            self._default_input_params = {}
            self._default_input_code = "off"
            self._default_input_cli_missing = False
            self._default_input_message = self._t("msg.di.off")
            return
        keyword = str(self.cfg.get("audio", {}).get("input_device_keyword", "") or "")
        ok, message = self.backend.switch_default_input(keyword)
        self._set_default_input_result(ok, message)
        self._default_input_switched = bool(ok)
        log_message = message if isinstance(message, i18n.LocalizedText) else self._default_input_message
        i18n.log_event(
            self.logger, "info" if ok else "warning",
            "log.mic.switch_result" if ok else "log.mic.switch_not_applied",
            {"message": log_message},
        )
        self._invalidate_audio_routing()

    def _restore_default_input(self) -> None:
        if not self._default_input_switched:
            return
        ok, message = self.backend.restore_default_input()
        self._set_default_input_result(ok, message)
        self._default_input_switched = False
        log_message = message if isinstance(message, i18n.LocalizedText) else self._default_input_message
        i18n.log_event(
            self.logger, "info", "log.mic.restore_result",
            {"message": log_message},
        )
        self._invalidate_audio_routing()

    # ---- 本地驱动（声卡桥接）检测与卸载 ----
    def _localize_driver_desc(self, desc: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(desc, dict):
            return desc
        out = dict(desc)
        code = str(out.get("message_code") or "")
        params = out.get("params") or {}
        if code:
            out["message"] = i18n.render(code, params, self._effective_locale())
            out["params"] = i18n.localize_value(params, self._effective_locale())
        return out

    def driver_status(self) -> dict[str, Any]:
        """返回当前平台声卡驱动状态，结果带 5 秒缓存避免高频枚举。"""
        now = time.time()
        if self._driver_status is None or now - self._driver_at >= 5:
            self._driver_status = inspect_driver(self.cfg)
            self._driver_at = now
        return self._localize_driver_desc(self._driver_status)

    def uninstall_driver(self) -> tuple[bool, str]:
        """执行当前平台驱动卸载动作，并强制刷新检测缓存。"""
        desc = self.driver_status()
        ok, raw_message = uninstall_driver(desc)
        display = self._localize_message(raw_message)
        self._driver_status = None
        self._driver_at = 0.0
        i18n.log_event(
            self.logger, "info", "log.driver.uninstalled",
            {
                "ok": ok,
                "message": raw_message if isinstance(raw_message, i18n.LocalizedText) else display,
            },
        )
        return ok, display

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
        i18n.log_event(self.logger, "info", "log.pair.rotated")
        return new_code

    def clear_recordings(self) -> dict:
        """清空本地落盘音频文件；正在写入的当前文件保留，不影响本次收音。"""
        active = str(getattr(self.audio, "current_file", "") or "")
        result = clear_recording_files(self.audio.save_dir, keep={active} if active else None)
        i18n.log_event(
            self.logger, "info", "log.save.cleared",
            {
                "deleted": result["deleted"],
                "freed": result["freed"],
                "failed": len(result["failed"]),
            },
        )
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
        i18n.log_event(
            self.logger, "info", "log.save.enabled" if enabled else "log.save.disabled"
        )
        return enabled

    def _discovery_info(self) -> dict[str, Any]:
        return {
            "name": "VOBE",
            "hostname": socket.gethostname(),
            "ips": [self._lan_ip()],
            "port": int(self.cfg.get("port", 8080)),
            "https": self._cert_pair is not None,
        }

    def _record_instruction(self, label: str) -> None:
        self._last_instruction = label or "—"
        self._last_instruction_code = ""
        self._last_instruction_params = {}
        self._last_instruction_time = time.strftime("%H:%M:%S")

    def _record_instruction_code(self, code: str,
                                 params: dict[str, Any] | None = None) -> None:
        values = dict(params or {})
        self._last_instruction_code = str(code)
        self._last_instruction_params = values
        self._last_instruction = i18n.render(code, values, self._effective_locale())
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
            self._record_instruction_code(
                "instr.hotkey", {"label": label, "combo": hotkey}
            )
        if not hotkey:
            i18n.log_event(self.logger, "info", "log.hotkey.disabled")
            return
        mode = str(self.cfg["ime"].get("voice_mode", "hold")).lower()
        self._ime_active_hotkey = hotkey
        try:
            if mode == "toggle":
                self.backend.press_combo(hotkey)
                self._ime_held = False
                i18n.log_event(
                    self.logger, "info", "log.hotkey.toggle", {"hotkey": hotkey}
                )
            else:
                self.backend.hold_combo(hotkey)
                self._ime_held = True
                i18n.log_event(
                    self.logger, "info", "log.hotkey.hold", {"hotkey": hotkey}
                )
        except Exception as exc:
            self._ime_held = False
            i18n.log_event(
                self.logger, "error", "log.hotkey.trigger_failed",
                {"detail": str(exc)}, exc_info=True,
            )

    def _ime_release_safely(self) -> None:
        if self._ime_held:
            try:
                self.backend.release_combo(self._ime_active_hotkey)
            except Exception:
                i18n.log_event(
                    self.logger, "error", "log.hotkey.release_failed", exc_info=True
                )
            self._ime_held = False

    async def ws_handler(self, request: web.Request) -> web.WebSocketResponse:
        peer = str(request.remote or "")
        headers = getattr(request, "headers", None) or {}
        origin_header = headers.get("Origin", "") if hasattr(headers, "get") else ""
        host_header = getattr(request, "host", "")
        if not self._ws_origin_allowed(request):
            i18n.log_event(
                self.logger, "warning", "log.ws.bad_origin",
                {"peer": peer, "origin": repr(origin_header), "host": repr(host_header)},
            )
            fields = self._msg_payload("err.bad_origin")
            raise web.HTTPForbidden(
                text=fields["message"],
                headers={
                    "X-Vobe-Message-Code": fields["message_code"],
                    "X-Vobe-Message-Params": json.dumps(fields["params"], ensure_ascii=False),
                },
            )
        self._ensure_auth_guard()
        block_left = self._auth_block_remaining(peer)
        if block_left > 0:
            seconds = max(1, int(round(block_left)))
            i18n.log_event(
                self.logger, "warning", "log.ws.rate_limited",
                {"peer": peer, "seconds": seconds},
            )
            fields = self._msg_payload("err.rate_limited", {"seconds": seconds})
            raise web.HTTPTooManyRequests(
                text=fields["message"],
                headers={
                    "X-Vobe-Message-Code": fields["message_code"],
                    "X-Vobe-Message-Params": json.dumps(fields["params"], ensure_ascii=False),
                },
            )

        # 心跳用于及时发现手机弱网/异常断连，避免录音与按住热键长期悬挂。
        ws = web.WebSocketResponse(heartbeat=10.0)
        await ws.prepare(request)
        session = auth.AuthSession(self.cfg["pair_code"])
        self._ws_count += 1
        self._connect_started_at = time.time()
        client_key = id(ws)
        self._clients[client_key] = {"peer": peer, "since": time.strftime("%H:%M:%S"), "authed": False}
        self._ws_conns[client_key] = ws
        i18n.log_event(
            self.logger, "info", "log.ws.connected",
            {"peer": peer, "count": self._ws_count},
        )
        auth_deadline = time.monotonic() + WS_AUTH_TIMEOUT_SECONDS
        try:
            while True:
                if not session.authenticated:
                    remaining = auth_deadline - time.monotonic()
                    if remaining <= 0:
                        i18n.log_event(
                            self.logger, "warning", "log.ws.auth_timeout",
                            {"peer": peer},
                        )
                        try:
                            await ws.close(code=4008, message=b"auth timeout")
                        except Exception:
                            pass
                        break
                    try:
                        msg = await asyncio.wait_for(ws.receive(), timeout=remaining)
                    except asyncio.TimeoutError:
                        i18n.log_event(
                            self.logger, "warning", "log.ws.auth_timeout",
                            {"peer": peer},
                        )
                        try:
                            await ws.close(code=4008, message=b"auth timeout")
                        except Exception:
                            pass
                        break
                else:
                    msg = await ws.receive()
                try:
                    if msg.type == WSMsgType.BINARY:
                        session.require_auth()
                        # 只接收当前录音持有者的音频分片；其他连接/旧连接的尾包直接丢弃。
                        if self._audio_owner == client_key:
                            self.audio.feed(msg.data)
                            self.rt_output.feed(msg.data)
                    elif msg.type == WSMsgType.TEXT:
                        await self._handle_text(ws, session, msg.data, client_key)
                        if session.authenticated:
                            self._clients[client_key]["authed"] = True
                    elif msg.type == WSMsgType.ERROR:
                        i18n.log_event(
                            self.logger, "warning", "log.ws.error",
                            {"detail": str(ws.exception())},
                        )
                    elif msg.type in (WSMsgType.CLOSE, WSMsgType.CLOSING, WSMsgType.CLOSED):
                        break
                except PermissionError as exc:
                    raw = exc.args[0] if exc.args else str(exc)
                    code = str(getattr(raw, "code", "") or "err.not_authenticated")
                    params = dict(getattr(raw, "params", {}) or {})
                    if not i18n.has_key(code):
                        code, params = "err.not_authenticated", {}
                    await self._send(ws, {"type": "error", **self._msg_payload(code, params)})
                except Exception as exc:
                    i18n.log_event(
                        self.logger, "error", "log.ws.message_failed",
                        {"detail": str(exc)}, exc_info=True,
                    )
                    await self._send(ws, {"type": "error", **self._msg_payload("err.internal")})
                if getattr(ws, "closed", False):
                    break
        finally:
            self._ensure_auth_guard()
            self._auth_conn_failures.pop(client_key, None)
            self._ws_conns.pop(client_key, None)
            self._clients.pop(client_key, None)
            self._ws_count -= 1
            changed = await self._cleanup_connection_state(
                client_key, "disconnected", drain=True
            )
            if self._ws_count == 0:
                self._connect_started_at = None
                self._restore_default_input()
            i18n.log_event(
                self.logger, "info", "log.ws.disconnected",
                {"peer": peer, "count": self._ws_count},
            )
            if changed:
                await self._broadcast_audio_state("owner_disconnected")
        return ws

    def _status_uptime(self) -> str:
        if not self._connect_started_at:
            return ""
        elapsed = int(time.time() - self._connect_started_at)
        return f"{elapsed // 3600:02d}:{(elapsed % 3600) // 60:02d}:{elapsed % 60:02d}"

    def _public_status_payload(self) -> dict[str, Any]:
        """手机端与基础健康检查可见的精简状态；不包含本机路径、诊断和连接明细。"""
        audio_cfg = self.cfg.get("audio", {}) or {}
        mouse_cfg = self.cfg.get("mouse", {}) or {}
        ime_cfg = self.cfg.get("ime", {}) or {}
        default_input = self._default_input_state()
        return {
            "version": APP_VERSION,
            "platform": self.backend.platform_name,
            "platform_display": self.backend.display_name,
            "title": self.cfg["web"].get("title", "VOBE"),
            "locale": self._effective_locale(),
            "available_locales": i18n.available_locales(),
            "connected": self._authed_count(),
            "session_uptime": self._status_uptime(),
            "audio": {
                "format": audio_cfg.get("format", "webm_opus"),
                "sample_rate": audio_cfg.get("sample_rate", 16000),
                "channels": audio_cfg.get("channels", 1),
                "save_enabled": bool(audio_cfg.get("save_enabled", False)),
                "rt_output_enabled": bool(audio_cfg.get("rt_output_enabled", True)),
                "stats": self.audio.stats(),
                "rt_output": self.rt_output.status(),
                "level": {
                    "peak": round(self._audio_peak, 4),
                    "at": self._audio_peak_at,
                },
            },
            "audio_uplink": self._audio_uplink_state(),
            "default_input": {
                "enabled": bool(default_input.get("enabled", False)),
                "switched": bool(default_input.get("switched", False)),
            },
            "mouse": {
                "sensitivity": mouse_cfg.get("sensitivity", 1.0),
                "wheel_ratio": mouse_cfg.get("wheel_ratio", 1.5),
                "inertia": bool(mouse_cfg.get("inertia", True)),
            },
            "shortcuts": config.normalize_shortcuts(self.cfg["web"].get("shortcuts", [])),
            "ime": {
                "voice_trigger": ime_cfg.get("voice_trigger", "off"),
                "voice_mode": ime_cfg.get("voice_mode", "hold"),
                "voice_hotkey": ime_cfg.get("voice_hotkey", ""),
            },
        }

    async def status_handler(self, request: web.Request) -> web.Response:
        """公开精简状态：手机页面与基础健康检查使用，不含配对码与本机诊断信息。"""
        return web.json_response(self._public_status_payload())

    def _local_only_http_error(self) -> web.HTTPForbidden:
        fields = self._msg_payload("err.local_only")
        return web.HTTPForbidden(
            text=fields["message"],
            headers={
                "X-Vobe-Message-Code": fields["message_code"],
                "X-Vobe-Message-Params": json.dumps(fields["params"], ensure_ascii=False),
            },
        )

    async def i18n_handler(self, request: web.Request) -> web.Response:
        """下发指定语言的界面字典；公开只读，不含任何本机信息。"""
        locale = str(request.match_info.get("locale", "") or "")
        if locale not in i18n.SUPPORTED_LOCALES:
            return web.json_response(
                {"error": "unsupported_locale", "locale": locale,
                 "available_locales": i18n.available_locales()},
                status=404,
            )
        resp = web.json_response({"locale": locale, "messages": i18n.messages_for(locale)})
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    async def local_status_handler(self, request: web.Request) -> web.Response:
        """本机看板专用完整状态；仅允许 localhost 访问。"""
        if not self._is_local_request(request):
            raise self._local_only_http_error()
        payload = self._public_status_payload()
        audio_cfg = self.cfg.get("audio", {}) or {}
        payload["audio"].update({
            "output_device_keyword": audio_cfg.get("output_device_keyword", ""),
            "input_device_keyword": audio_cfg.get("input_device_keyword", ""),
        })
        payload["default_input"] = self._default_input_state()
        has_cert = self._cert_pair is not None
        permission_code = str(getattr(self, "_permission_code", "") or "")
        permission_params = dict(getattr(self, "_permission_params", {}) or {})
        permission_message = (
            i18n.render(permission_code, permission_params, self._effective_locale())
            if permission_code else self._permission_message
        )
        payload.update({
            "pair_code": str(self.cfg.get("pair_code", "")),
            "platform_permission": {
                "ok": self._permission_ok,
                "message": permission_message,
                "message_code": permission_code,
                "code": permission_code,
                "params": i18n.localize_value(permission_params, self._effective_locale()),
            },
            "host": self.cfg["host"],
            "port": self.cfg["port"],
            "audio_routing": self._audio_routing_state(),
            "audio_driver": self.driver_status(),
            "discovery": {
                "enabled": self._discovery.enabled,
                "running": self._discovery.running,
            },
            "last_instruction_time": self._last_instruction_time,
            "lan_ip": self._lan_ip(),
            "https_enabled": has_cert,
            "has_cert": has_cert,
            "tls_bound": self._tls_bound,
            "cert_error": self._cert_error,
            "startup_error": self._startup_error,
        })
        payload.update(self._instruction_payload())
        return web.json_response(payload)

    async def debug_handler(self, request: web.Request) -> web.Response:
        """深度调试信息；仅允许 localhost 访问。"""
        if not self._is_local_request(request):
            raise self._local_only_http_error()
        return web.json_response({
            "server_id": id(self),
            "pid": os.getpid(),
            "tls_bound": self._tls_bound,
            "https_enabled": self._cert_pair is not None,
            "has_cert": self._cert_pair is not None,
            "startup_log": self._startup_log,
            "startup_error": self._startup_error,
            "entry_marks": self._entry_marks,
            "cert_pair": [str(p) for p in self._cert_pair] if self._cert_pair else None,
            "cert_dir": str(config.CERT_DIR),
            "cert_debug": list(self._cert_debug),
            "config_path": str(config.CONFIG_PATH),
            "base_dir": str(config.BASE_DIR),
            "clients": list(self._clients.values()),
            "module": __name__,
            "frozen": bool(getattr(sys, "frozen", False)),
            "meipass": getattr(sys, "_MEIPASS", None),
            "module_file": getattr(sys.modules.get("src.dashboard"), "__file__", "missing"),
        })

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
        app.router.add_get("/api/i18n/{locale}", self.i18n_handler)
        app.router.add_get("/api/local/status", self.local_status_handler)
        app.router.add_get("/api/debug", self.debug_handler)
        app.router.add_static("/static", path=config.STATIC_DIR, name="static")
        app.on_startup.append(self._on_startup)
        app.on_cleanup.append(self._on_cleanup)
        return app

    async def _on_startup(self, app: web.Application) -> None:
        self._loop = asyncio.get_running_loop()
        self._discovery.start()

    async def _on_cleanup(self, app: web.Application) -> None:
        self._discovery.stop()
        self._ime_release_safely()
        await self._stop_audio_resources()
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
    server.log_startup("TLS context loaded centrally; ready to bind site")
    return ssl_ctx

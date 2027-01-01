# -*- coding: utf-8 -*-
"""二期：虚拟声卡实时输出（流式增量解码）。

把手机端 WebSocket 传来的 WebM/Opus 分片，在后台线程里用 PyAV 流式解码为
48kHz 单声道 s16 PCM，再通过 sounddevice 写入虚拟声卡播放端（Windows 默认
CABLE INPUT），由输入法从虚拟声卡录音端取音出字。

设计要点：
- PyAV 通过阻塞式自定义输入流（_LiveAudioInput）读取持续到达的分片，容器
  demuxer 只解析一次，每个包只解码一次，不再随着录音时长重复重解整段缓冲。
- 实时输出按“缓冲延迟”与“字节硬上限”双重保护：超过任一上限时不再截断
  压缩流，而是将本次会话置为错误态并通知上层结束会话，避免损坏 WebM 流后
  静默无声。
- 解码失败、写入设备失败、缓冲溢出都会立刻更新状态并触发一次 fatal 回调；
  旧会话的迟到回调通过 session_id 隔离，不会影响新会话。
- 所有可能阻塞的 start / stop / finish 生命周期操作通过互斥锁串行化，
  服务端在线程池中调用，不阻塞 asyncio 事件循环。
- 收尾 finish 按实际缓冲积压动态计算等待时间（带上限），并返回明确结果：
  finished / timeout / error / idle。
"""
from __future__ import annotations

import io
import threading
import time
from collections import deque
from typing import Any, Callable, Optional

# 新配置语义：允许的最大缓冲延迟（秒）、异常内存硬上限、收尾最大等待（秒）
DEFAULT_BUFFER_MAX_SECONDS = 2.0
DEFAULT_BUFFER_MAX_BYTES = 1024 * 1024
DEFAULT_DRAIN_GRACE_SECONDS = 1.0
DEFAULT_DRAIN_TIMEOUT_SECONDS = 5.0
MIN_DRAIN_TIMEOUT_SECONDS = 1.5
FORCE_STOP_JOIN_TIMEOUT = 1.5


class _RtFatal(Exception):
    """实时输出不可恢复错误，携带稳定错误码。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class _LiveAudioInput(io.RawIOBase):
    """阻塞式只读流：把持续到达的音频分片按顺序交给 PyAV demuxer。

    PyAV 的 libavformat 会把该对象当作普通文件读取；没有新数据时 read() 阻塞
    等待（带短超时以响应停止），有关闭信号且缓冲耗尽时返回 b'' 表示 EOF。
    """

    def __init__(self, max_buffer_seconds: float = DEFAULT_BUFFER_MAX_SECONDS,
                 max_buffer_bytes: int = DEFAULT_BUFFER_MAX_BYTES):
        super().__init__()
        self._buf = bytearray()
        # 每个元素为 [尚未被 read 消费的字节数, 该分片到达时的 monotonic 时间]
        self._chunks: deque[list] = deque()
        self._cond = threading.Condition()
        self._closed = False
        self._aborted = False
        self._abort_reason = ""
        self._max_seconds = max(0.2, float(max_buffer_seconds))
        self._max_bytes = max(64 * 1024, int(max_buffer_bytes))

    @property
    def overflowed(self) -> bool:
        return self._abort_reason in ("seconds", "bytes")

    @property
    def abort_reason(self) -> str:
        return self._abort_reason

    def _abort_locked(self, reason: str) -> None:
        if self._aborted:
            return
        self._aborted = True
        self._abort_reason = reason
        self._closed = True
        self._buf.clear()
        self._chunks.clear()
        self._cond.notify_all()

    def feed(self, data: bytes) -> bool:
        """追加分片；超过延迟或字节上限时不接受数据并抛出逻辑错误标记。"""
        if not data:
            return True
        with self._cond:
            if self._closed or self._aborted:
                return False
            now = time.monotonic()
            if self._chunks and now - self._chunks[0][1] > self._max_seconds:
                # 不删除旧字节：截断压缩流会破坏 EBML/Cluster 边界，直接失败更可靠
                self._abort_locked("seconds")
                return False
            if len(self._buf) + len(data) > self._max_bytes:
                self._abort_locked("bytes")
                return False
            self._buf.extend(data)
            self._chunks.append([len(data), now])
            self._cond.notify_all()
            return True

    def unread(self, data: bytes) -> None:
        """把预嗅探读取的字节放回缓冲头部。"""
        if not data:
            return
        with self._cond:
            if self._closed or self._aborted:
                return
            self._buf[:0] = data
            self._chunks.appendleft([len(data), time.monotonic()])
            self._cond.notify_all()

    def queued_bytes(self) -> int:
        with self._cond:
            return len(self._buf)

    def oldest_age(self, now: float | None = None) -> float:
        """最早未消费分片距今的秒数，用于评估缓冲积压延迟。"""
        with self._cond:
            if self._aborted or not self._chunks:
                return 0.0
            current = time.monotonic() if now is None else float(now)
            return max(0.0, current - float(self._chunks[0][1]))

    def close_input(self) -> None:
        """通知 EOF：缓冲区剩余字节仍会被读取完，然后返回 b''。"""
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    def abort(self, reason: str = "stopped") -> None:
        """强制停止：丢弃缓冲并立即返回 EOF，避免阻塞停止流程。"""
        with self._cond:
            self._abort_locked(reason)

    # ---- 文件对象接口 ----
    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return False

    def writable(self) -> bool:
        return False

    @staticmethod
    def _consume_chunk_bytes(chunks: deque, count: int) -> None:
        remaining = count
        while remaining > 0 and chunks:
            head = chunks[0]
            if head[0] <= remaining:
                remaining -= head[0]
                chunks.popleft()
            else:
                head[0] -= remaining
                remaining = 0

    def read(self, size: int = -1) -> bytes:
        with self._cond:
            while not self._buf and not self._closed:
                self._cond.wait(0.1)
            if self._aborted or not self._buf:
                return b""
            if size is None or size < 0 or size >= len(self._buf):
                data = bytes(self._buf)
                self._buf.clear()
                self._chunks.clear()
            else:
                data = bytes(self._buf[:size])
                del self._buf[:size]
                self._consume_chunk_bytes(self._chunks, len(data))
            return data

    def readinto(self, b) -> int:
        data = self.read(len(b))
        n = len(data)
        b[:n] = data
        return n

    def close(self) -> None:
        self.close_input()
        try:
            super().close()
        except Exception:
            pass


class RealtimeAudioOutput:
    """把 WebM/Opus 分片增量解码并写入虚拟声卡播放端。"""

    def __init__(self, audio_cfg: dict, logger,
                 on_fatal: Callable[[int, str, str], None] | None = None):
        self._logger = logger
        self.enabled = bool(audio_cfg.get("rt_output_enabled", True))
        self.sample_rate = 48000
        self.channels = 1
        self.device_keyword = str(audio_cfg.get("output_device_keyword", "CABLE Input") or "")
        self.blocksize = int(audio_cfg.get("rt_blocksize", 480))
        self.max_buffer_seconds = max(
            0.2, float(audio_cfg.get("buffer_max_seconds", DEFAULT_BUFFER_MAX_SECONDS))
        )
        self.max_buffer_bytes = max(
            64 * 1024, int(audio_cfg.get("buffer_max_bytes", DEFAULT_BUFFER_MAX_BYTES))
        )
        self.max_drain_timeout = max(
            MIN_DRAIN_TIMEOUT_SECONDS,
            float(audio_cfg.get("rt_drain_timeout_seconds", DEFAULT_DRAIN_TIMEOUT_SECONDS)),
        )
        self._on_fatal = on_fatal
        self._op_lock = threading.RLock()
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._live: Optional[_LiveAudioInput] = None
        self._stream = None
        self._frames = 0
        self._bytes = 0
        self._device_name = ""
        self._error = ""
        self._error_code = ""
        self._state = "idle"
        self._session_id = 0
        self._fatal_notified_session = -1
        self._rejected_bytes = 0
        self._last_finish_result = "idle"

    @property
    def session_id(self) -> int:
        return self._session_id

    def set_fatal_callback(self, callback: Callable[[int, str, str], None] | None) -> None:
        self._on_fatal = callback

    # ---- 设备选择 ----
    def _pick_device(self):
        import sounddevice as sd

        devices = sd.query_devices()
        hostapis = sd.query_hostapis()
        candidates = []
        for idx, dev in enumerate(devices):
            if dev.get("max_output_channels", 0) <= 0:
                continue
            name = str(dev.get("name", ""))
            if self.device_keyword and self.device_keyword.lower() in name.lower():
                candidates.append((idx, dev))
        if not candidates:
            return None, ""

        def priority(item):
            idx, dev = item
            api_idx = dev.get("hostapi", 0)
            api_name = hostapis[api_idx].get("name", "") if 0 <= api_idx < len(hostapis) else ""
            lowered = api_name.lower()
            if "mme" in lowered:
                return 0
            if "wasapi" in lowered:
                return 1
            if "coreaudio" in lowered or "core audio" in lowered:
                return 0
            if "pulse" in lowered:
                return 1
            if "alsa" in lowered:
                return 2
            return 3

        idx, dev = sorted(candidates, key=priority)[0]
        hostapi = ""
        try:
            hostapi = hostapis[dev.get("hostapi", 0)].get("name", "")
        except Exception:
            pass
        label = f"{dev.get('name', self.device_keyword)}"
        if hostapi:
            label += f" ({hostapi})"
        return idx, label

    # ---- 错误上报 ----
    def _mark_fatal(self, code: str, message: str, session_id: int) -> None:
        callback = None
        with self._cond:
            if session_id != self._session_id:
                return
            if self._fatal_notified_session == session_id:
                return
            self._fatal_notified_session = session_id
            self._error_code = str(code or "rt_error")
            self._error = str(message or "实时输出异常")
            self._state = "error"
            self._running = False
            callback = self._on_fatal
        self._logger.warning("实时输出异常[%s]: %s", self._error_code, self._error)
        if callback is not None:
            try:
                callback(session_id, self._error_code, self._error)
            except Exception:
                self._logger.exception("实时输出 fatal 回调执行失败")

    def _set_start_error(self, code: str, message: str) -> None:
        with self._cond:
            self._error_code = code
            self._error = message
            self._state = "error"
            self._running = False
        self._logger.warning("实时输出不可用: %s", message)

    # ---- 生命周期 ----
    def start(self) -> None:
        """启动实时输出；可能阻塞（导入/枚举设备/打开流），调用方应放到线程池。"""
        with self._op_lock:
            self._stop_locked()
            with self._cond:
                self._session_id += 1
                session_id = self._session_id
                self._frames = 0
                self._bytes = 0
                self._error = ""
                self._error_code = ""
                self._state = "idle"
                self._fatal_notified_session = -1
                self._rejected_bytes = 0
                self._last_finish_result = "idle"
                self._device_name = ""
                self._running = False

            if not self.enabled:
                self._logger.info("实时输出已关闭（audio.rt_output_enabled=false）")
                return

            try:
                import av  # noqa: F401
                import sounddevice as sd
            except Exception as exc:
                self._set_start_error("rt_missing_dependency", f"缺少依赖: {exc}")
                return

            idx, desc = self._pick_device()
            if idx is None:
                self._set_start_error(
                    "rt_device_missing",
                    f"未找到输出设备（关键字 {self.device_keyword}）",
                )
                return

            try:
                stream = sd.RawOutputStream(
                    samplerate=self.sample_rate,
                    channels=self.channels,
                    dtype="int16",
                    blocksize=self.blocksize,
                    device=idx,
                )
                stream.start()
            except Exception as exc:
                self._set_start_error("rt_device_open_failed", f"打开输出设备失败: {exc}")
                return

            live = _LiveAudioInput(
                max_buffer_seconds=self.max_buffer_seconds,
                max_buffer_bytes=self.max_buffer_bytes,
            )
            with self._cond:
                self._stream = stream
                self._live = live
                self._device_name = desc
                self._running = True
                self._state = "running"
                self._thread = threading.Thread(
                    target=self._decode_loop,
                    args=(stream, live, session_id),
                    name=f"vobe-rt-output-{session_id}",
                    daemon=True,
                )
                self._thread.start()
            self._logger.info("实时输出已开启: %s @ %dHz（会话 %d）", desc, self.sample_rate, session_id)

    def _close_stream_quietly(self, stream) -> None:
        if stream is None:
            return
        try:
            stream.stop()
        except Exception:
            pass
        try:
            stream.close()
        except Exception:
            pass

    def _stop_locked(self) -> bool:
        """在持有 _op_lock 时强制停止当前输出。"""
        with self._cond:
            was_running = bool(self._running or self._thread is not None)
            alive_error = self._state == "error"
            live = self._live
            thread = self._thread
            self._running = False
            self._live = None
            self._thread = None
            self._cond.notify_all()
        if live is not None:
            live.abort("stopped")
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=FORCE_STOP_JOIN_TIMEOUT)
        stream = None
        with self._cond:
            stream = self._stream
            self._stream = None
            if not alive_error:
                self._state = "stopped"
            self._cond.notify_all()
        if thread is not None and thread.is_alive() and stream is not None:
            # 写设备阻塞时先 abort 丢弃缓冲，尽量解除阻塞
            try:
                stream.abort()
            except Exception:
                pass
            thread.join(timeout=0.5)
        self._close_stream_quietly(stream)
        return was_running

    def stop(self) -> None:
        """强制停止（用于连接断开/新会话接管/异常兜底）；可能阻塞，调用方应放到线程池。"""
        with self._op_lock:
            was_running = self._stop_locked()
            if was_running:
                self._logger.info(
                    "实时输出已停止: frames=%d bytes=%d", self._frames, self._bytes
                )

    def finish(self, timeout: float | None = None) -> str:
        """收尾：正常 EOF 排空缓冲并播放尾音，返回 finished/timeout/error/idle。

        超时时间未显式指定时按当前缓冲积压动态计算：
        max(1.5s, 积压秒数 + 1.0s)，并受 rt_drain_timeout_seconds 上限约束。
        """
        with self._op_lock:
            return self._finish_locked(timeout)

    def _finish_locked(self, timeout: float | None) -> str:
        with self._cond:
            live = self._live
            thread = self._thread
            session_id = self._session_id
            state = self._state
            was_running = self._running
            already_error = bool(self._error_code or self._fatal_notified_session == session_id)
        if live is None and thread is None:
            result = "error" if already_error else "idle"
            self._last_finish_result = result
            return result

        if state == "error" or already_error:
            if live is not None:
                live.abort("error")
            if thread is not None and thread.is_alive() and thread is not threading.current_thread():
                thread.join(timeout=0.5)
            self._cleanup_finished_locked(
                live, thread,
                force=bool(thread is not None and thread.is_alive()),
            )
            self._last_finish_result = "error"
            return "error"

        backlog = live.oldest_age() if live is not None else 0.0
        if timeout is None:
            wait_timeout = max(MIN_DRAIN_TIMEOUT_SECONDS, backlog + DEFAULT_DRAIN_GRACE_SECONDS)
            wait_timeout = min(wait_timeout, self.max_drain_timeout)
        else:
            wait_timeout = max(0.1, float(timeout))

        if live is not None:
            live.close_input()
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=wait_timeout)

        if thread is not None and thread.is_alive():
            self._logger.warning(
                "实时输出收尾超时（等待 %.2fs，积压约 %.2fs），强制停止",
                wait_timeout, backlog,
            )
            if live is not None:
                live.abort("timeout")
            with self._cond:
                self._running = False
            self._cleanup_finished_locked(live, thread, force=True)
            self._last_finish_result = "timeout"
            return "timeout"

        with self._cond:
            failed = bool(self._error_code or self._fatal_notified_session == session_id)
            if failed:
                self._state = "error"
        self._cleanup_finished_locked(live, thread)
        result = "error" if failed else "finished"
        self._last_finish_result = result
        if result == "finished" and was_running:
            self._logger.info(
                "实时输出收尾完成: frames=%d bytes=%d", self._frames, self._bytes
            )
        elif result == "error":
            self._logger.warning("实时输出收尾失败: %s", self._error or self._error_code)
        return result

    def _cleanup_finished_locked(self, live, thread, force: bool = False) -> None:
        with self._cond:
            if self._live is live and self._thread is thread:
                self._running = False
                self._live = None
                self._thread = None
                stream = self._stream
                self._stream = None
                if self._state != "error":
                    self._state = "stopped"
            else:
                stream = None
            self._cond.notify_all()
        if force and thread is not None and thread.is_alive() and stream is not None:
            try:
                stream.abort()
            except Exception:
                pass
            thread.join(timeout=0.5)
        self._close_stream_quietly(stream)

    def feed(self, data: bytes) -> bool:
        """接收一个 WebM/Opus 分片；成功返回 True，已失败或溢出返回 False。"""
        if not data:
            return True
        with self._cond:
            live = self._live
            state = self._state
            session_id = self._session_id
        if live is None or state != "running":
            with self._cond:
                self._rejected_bytes += len(data)
            return False
        ok = live.feed(bytes(data))
        if not ok:
            with self._cond:
                self._rejected_bytes += len(data)
            if live.overflowed:
                reason = "延迟超过上限" if live.abort_reason == "seconds" else "输入缓冲超过字节上限"
                self._mark_fatal(
                    "rt_overflow",
                    f"实时输出缓冲溢出（{reason}），已结束本次语音输入",
                    session_id,
                )
        return ok

    def status(self) -> dict:
        with self._cond:
            live = self._live
            state = self._state
            running = bool(self._running and state == "running")
            queued_bytes = live.queued_bytes() if live is not None else 0
            queued_age = live.oldest_age() if live is not None else 0.0
            return {
                "enabled": self.enabled,
                "state": state,
                "running": running,
                "device": self._device_name,
                "keyword": self.device_keyword,
                "frames": int(self._frames),
                "bytes": int(self._bytes),
                "queued_bytes": int(queued_bytes),
                "queued_ms": int(round(queued_age * 1000)),
                "error": self._error,
                "error_code": self._error_code,
                "rejected_bytes": int(self._rejected_bytes),
                "last_finish_result": self._last_finish_result,
                "session_id": int(self._session_id),
                "buffer_max_seconds": self.max_buffer_seconds,
                "buffer_max_bytes": self.max_buffer_bytes,
            }

    # ---- 解码线程 ----
    def _write_frame(self, stream, frame) -> None:
        try:
            pcm = frame.to_ndarray().tobytes()
            if not pcm:
                return
            stream.write(pcm)
            self._bytes += len(pcm)
            self._frames += 1
        except Exception as exc:
            raise _RtFatal("rt_write_error", f"写入输出设备失败: {exc}") from exc

    def _decode_loop(self, stream, live: _LiveAudioInput, session_id: int | None = None) -> None:
        """持续从 live 流解封装并解码；不可恢复错误调用 _mark_fatal。"""
        if session_id is None:
            session_id = self._session_id
        try:
            import av
        except Exception as exc:
            self._mark_fatal("rt_missing_dependency", f"缺少解码依赖: {exc}", session_id)
            return

        container = None
        try:
            prefix = self._read_prefix(live, 12)
            if not prefix or self._session_id != session_id:
                return
            if live.overflowed:
                raise _RtFatal("rt_overflow", "实时输出缓冲溢出")
            fmt = None
            if prefix.startswith(b"\x1a\x45\xdf\xa3"):
                fmt = "webm"
            elif b"ftyp" in prefix[:12]:
                fmt = "mov"
            elif prefix.startswith(b"OggS"):
                fmt = "ogg"
            live.unread(prefix)

            open_kwargs = {"mode": "r", "buffer_size": 4096}
            if fmt:
                open_kwargs["format"] = fmt
            container = av.open(live, **open_kwargs)
            streams = list(container.streams.audio)
            if not streams:
                raise _RtFatal("rt_decode_error", "未找到音频流")
            audio_stream = streams[0]
            resampler = av.AudioResampler(
                format="s16", layout="mono", rate=self.sample_rate
            )
            for packet in container.demux(audio_stream):
                if not self._running or self._session_id != session_id:
                    break
                if live.overflowed:
                    raise _RtFatal("rt_overflow", "实时输出缓冲溢出")
                if packet.size <= 0:
                    continue
                for frame in packet.decode():
                    if not self._running or self._session_id != session_id:
                        break
                    for out in resampler.resample(frame):
                        self._write_frame(stream, out)
            if live.overflowed:
                reason = "延迟超过上限" if live.abort_reason == "seconds" else "输入缓冲超过字节上限"
                raise _RtFatal("rt_overflow", f"实时输出缓冲溢出（{reason}）")
            if self._running and self._session_id == session_id:
                for out in resampler.resample(None):
                    self._write_frame(stream, out)
        except _RtFatal as exc:
            if self._running and self._session_id == session_id:
                self._mark_fatal(exc.code, exc.message, session_id)
            elif live.overflowed and self._session_id == session_id:
                self._mark_fatal("rt_overflow", exc.message, session_id)
        except Exception as exc:
            # 正常停止/收尾关闭输入流会返回 EOF，不记为错误
            if self._running and self._session_id == session_id:
                self._mark_fatal("rt_decode_error", f"解码失败: {exc}", session_id)
            elif live.overflowed and self._session_id == session_id:
                self._mark_fatal("rt_overflow", "实时输出缓冲溢出", session_id)
            else:
                self._logger.debug("实时输出解码异常: %s", exc)
        finally:
            if container is not None:
                try:
                    container.close()
                except Exception:
                    pass

    @staticmethod
    def _read_prefix(live: _LiveAudioInput, size: int) -> bytes:
        buf = bytearray()
        while len(buf) < size:
            remaining = size - len(buf)
            chunk = live.read(remaining)
            if not chunk:
                break
            buf.extend(chunk)
        return bytes(buf)

# -*- coding: utf-8 -*-
"""二期：虚拟声卡实时输出（流式增量解码）。

把手机端 WebSocket 传来的 WebM/Opus 分片，在后台线程里用 PyAV 流式解码为
48kHz 单声道 s16 PCM，再通过 sounddevice 写入虚拟声卡播放端（Windows 默认
CABLE Input），由输入法从虚拟声卡录音端取音出字。

设计要点：
- PyAV 通过阻塞式自定义输入流（_LiveAudioInput）读取持续到达的分片，容器
  demuxer 只解析一次，每个包只解码一次，不再随着录音时长重复重解整段缓冲，
  避免长语音会话 CPU 与延迟线性增长。
- 停止时关闭输入流唤醒阻塞 read，解码线程可快速退出。
- 解码使用固定 48kHz 单声道 s16（Opus 原生 48k，不做重采样以保证采样计数精确）。
- 本模块不负责本地落盘；落盘由 AudioRecorder 按调试开关独立控制。
"""
from __future__ import annotations

import io
import threading
from typing import Optional

# 输入缓冲上限：仅作极端情况下的内存保护，正常实时解码时缓冲只有几 KB
MAX_INPUT_BUFFER = 4 * 1024 * 1024


class _LiveAudioInput(io.RawIOBase):
    """阻塞式只读流：把持续到达的音频分片按顺序交给 PyAV demuxer。

    PyAV 的 libavformat 会把该对象当作普通文件读取；没有新数据时 read() 阻塞
    等待（带短超时以响应停止），有关闭信号且缓冲耗尽时返回 b'' 表示 EOF。
    """

    def __init__(self, max_buffer: int = MAX_INPUT_BUFFER):
        super().__init__()
        self._buf = bytearray()
        self._cond = threading.Condition()
        self._closed = False
        self._max_buffer = max_buffer
        self.overflowed = False

    def feed(self, data: bytes) -> None:
        if not data:
            return
        with self._cond:
            if self._closed:
                return
            if len(self._buf) + len(data) > self._max_buffer:
                # 正常不会触发；极端积压时丢弃最旧数据以限制内存
                over = len(self._buf) + len(data) - self._max_buffer
                del self._buf[:over]
                self.overflowed = True
            self._buf.extend(data)
            self._cond.notify_all()

    def unread(self, data: bytes) -> None:
        """把预嗅探读取的字节放回缓冲头部。"""
        if not data:
            return
        with self._cond:
            self._buf[:0] = data
            self._cond.notify_all()

    def queued_bytes(self) -> int:
        with self._cond:
            return len(self._buf)

    def close_input(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    # ---- 文件对象接口 ----
    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return False

    def writable(self) -> bool:
        return False

    def read(self, size: int = -1) -> bytes:
        with self._cond:
            while not self._buf and not self._closed:
                self._cond.wait(0.1)
            if not self._buf:
                return b""
            if size is None or size < 0 or size >= len(self._buf):
                data = bytes(self._buf)
                self._buf.clear()
            else:
                data = bytes(self._buf[:size])
                del self._buf[:size]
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

    def __init__(self, audio_cfg: dict, logger):
        self._logger = logger
        self.enabled = bool(audio_cfg.get("rt_output_enabled", True))
        self.sample_rate = 48000
        self.channels = 1
        self.device_keyword = str(audio_cfg.get("output_device_keyword", "CABLE Input") or "")
        self.blocksize = int(audio_cfg.get("rt_blocksize", 480))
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

    # ---- 生命周期 ----
    def start(self) -> None:
        self.stop()
        self._frames = 0
        self._bytes = 0
        self._error = ""
        if not self.enabled:
            self._logger.info("实时输出已关闭（audio.rt_output_enabled=false）")
            return

        try:
            import av  # noqa: F401
            import sounddevice as sd
        except Exception as exc:
            self._error = f"缺少依赖: {exc}"
            self._logger.warning("实时输出不可用: %s", self._error)
            return

        idx, desc = self._pick_device()
        if idx is None:
            self._error = f"未找到输出设备（关键字 {self.device_keyword}）"
            self._logger.warning("实时输出不可用: %s", self._error)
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
            self._error = f"打开输出设备失败: {exc}"
            self._logger.warning("实时输出不可用: %s", self._error)
            return

        live = _LiveAudioInput()
        with self._cond:
            self._stream = stream
            self._live = live
            self._device_name = desc
            self._running = True
            self._thread = threading.Thread(
                target=self._decode_loop,
                args=(stream, live),
                name="vobe-rt-output",
                daemon=True,
            )
            self._thread.start()
        self._logger.info("实时输出已开启: %s @ %dHz", desc, self.sample_rate)

    def stop(self) -> None:
        with self._cond:
            was_running = self._running
            self._running = False
            live = self._live
            self._live = None
            thread = self._thread
            self._thread = None
            self._cond.notify_all()
        if live is not None:
            live.close_input()
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.5)
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        if was_running:
            self._logger.info("实时输出已停止: frames=%d bytes=%d", self._frames, self._bytes)

    def finish(self, timeout: float = 1.5) -> bool:
        """收尾：通知输入流 EOF，等待解码线程把已缓冲分片全部解码播放后再关闭输出。

        与 stop() 的区别：finish() 在收尾期间保持 _running=True，解码循环会读完
        _LiveAudioInput 中剩余字节、flush 重采样器并写完最后一帧，随后由 PortAudio
        的 stop() 等待设备缓冲播放完成；超过 timeout 仍未结束则退化为强制 stop()。
        """
        with self._cond:
            live = self._live
            thread = self._thread
            was_running = self._running
        if live is None and thread is None:
            self.stop()
            return True
        if live is not None:
            live.close_input()
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=max(0.1, float(timeout)))
            if thread.is_alive():
                self._logger.warning("实时输出收尾超时（%.1fs），强制停止", timeout)
                self.stop()
                return False
        stream = None
        drained = False
        with self._cond:
            # 并发 stop()/新会话接管时状态已被替换，不再重复关闭他人的流
            if self._live is live and self._thread is thread:
                self._running = False
                self._live = None
                self._thread = None
                self._cond.notify_all()
                stream = self._stream
                self._stream = None
                drained = True
        if stream is not None:
            try:
                # Pa_StopStream 会等待 PortAudio 设备缓冲中的尾音播放完
                stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        if drained and was_running:
            self._logger.info(
                "实时输出收尾完成: frames=%d bytes=%d", self._frames, self._bytes
            )
        return drained

    def feed(self, data: bytes) -> None:
        """接收一个 WebM/Opus 分片，立即交给流式解码线程。"""
        if not data:
            return
        live = self._live
        if live is not None:
            live.feed(bytes(data))

    def status(self) -> dict:
        return {
            "enabled": self.enabled,
            "running": bool(self._running),
            "device": self._device_name,
            "keyword": self.device_keyword,
            "frames": int(self._frames),
            "bytes": int(self._bytes),
            "queued_bytes": int(self._live.queued_bytes()) if self._live is not None else 0,
            "error": self._error,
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
            self._error = f"写入输出设备失败: {exc}"
            self._logger.warning(self._error)

    def _decode_loop(self, stream, live: _LiveAudioInput) -> None:
        """持续从 live 流解封装并解码。

        PyAV 容器只创建一次，后续分片追加到输入流后由 demuxer 继续读取，
        已播放的音频不会再次解码，开销与录音时长无关。
        """
        try:
            import av
        except Exception as exc:
            self._error = f"缺少解码依赖: {exc}"
            return

        container = None
        try:
            # 显式 sniff 容器格式：不指定 format 时 libavformat 会先探测约 32KB/数秒音频，
            # 导致实时语音输出首帧延迟数秒；按文件头直接指定格式可立即开始解码。
            prefix = self._read_prefix(live, 12)
            if not prefix or not self._running:
                return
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
                self._error = "未找到音频流"
                return
            audio_stream = streams[0]
            resampler = av.AudioResampler(
                format="s16", layout="mono", rate=self.sample_rate
            )
            for packet in container.demux(audio_stream):
                if not self._running:
                    break
                if packet.size <= 0:
                    continue
                for frame in packet.decode():
                    if not self._running:
                        break
                    for out in resampler.resample(frame):
                        self._write_frame(stream, out)
            if self._running:
                for out in resampler.resample(None):
                    self._write_frame(stream, out)
            if live.overflowed:
                self._logger.warning("实时输出输入缓冲达到上限，已丢弃最旧缓冲")
        except Exception as exc:
            # 正常停止时容器/输入流会返回 EOF，不记为错误
            if self._running:
                self._error = f"解码失败: {exc}"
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

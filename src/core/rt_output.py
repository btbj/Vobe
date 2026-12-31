# -*- coding: utf-8 -*-
"""二期：虚拟声卡实时输出。

把手机端 WebSocket 传来的 WebM/Opus 分片，在后台线程里用 PyAV 增量解码为
PCM，再通过 sounddevice 写入虚拟声卡播放端（默认关键字 CABLE Input），
让语音输入法可以从 CABLE Output 取到手机麦克风声音。

设计要点：
- 依赖（av / sounddevice / numpy）全部懒加载：缺失或找不到设备时只写状态文案，
  不影响主服务与录音落盘。
- WebM 分片流是逐步到达的：每次新分片到达后从缓冲区开头重新解封装，按已播放
  采样数跳过，只输出新增的 PCM。语音输入场景单次录音通常只有几秒，开销可接受。
- 解码使用固定 48kHz 单声道 s16（Opus 原生 48k，不做重采样以保证采样计数精确）。
"""
from __future__ import annotations

import io
import threading


class RealtimeAudioOutput:
    def __init__(self, audio_cfg: dict, logger):
        self.enabled = bool(audio_cfg.get("rt_output_enabled", True))
        self.keyword = str(audio_cfg.get("output_device_keyword", "CABLE Input") or "")
        self.sample_rate = 48000
        self._logger = logger
        self._lock = threading.Lock()
        self._cond = threading.Condition()
        self._buf = bytearray()
        self._version = 0
        self._running = False
        self._thread: threading.Thread | None = None
        self._stream = None
        self._device_name = ""
        self._error = ""
        self._played_samples = 0
        self._frames = 0
        self._bytes = 0

    # ---- 设备选择 ----
    def _pick_device(self, sd) -> tuple[int | None, str]:
        kw = self.keyword.strip().lower()
        if not kw:
            return None, "未配置输出设备关键字"
        try:
            hostapis = sd.query_hostapis()
            devices = sd.query_devices()
        except Exception as exc:
            return None, f"枚举音频设备失败: {exc}"
        priority = {
            "MME": 0,
            "Windows DirectSound": 1,
            "Windows WASAPI": 2,
            "CoreAudio": 0,
            "ALSA": 1,
            "PulseAudio": 2,
            "PipeWire": 2,
            "JACK": 3,
        }
        best = None
        for idx, dev in enumerate(devices):
            name = str(dev.get("name", ""))
            if kw not in name.lower() or int(dev.get("max_output_channels", 0)) < 1:
                continue
            api_idx = int(dev.get("hostapi", 0))
            api_name = str(hostapis[api_idx].get("name", "")) if api_idx < len(hostapis) else ""
            score = priority.get(api_name, 5)
            if best is None or score < best[0]:
                best = (score, idx, name, api_name)
        if best is None:
            return None, f"未找到输出设备（关键字 {self.keyword}）"
        return best[1], f"{best[2]} / {best[3]}"

    # ---- 生命周期 ----
    def start(self) -> None:
        self.stop()
        with self._cond:
            self._buf = bytearray()
            self._version = 0
            self._played_samples = 0
            self._frames = 0
            self._bytes = 0
        self._error = ""
        if not self.enabled:
            self._logger.info("实时虚拟声卡输出未启用")
            return
        try:
            import sounddevice as sd  # type: ignore
            import av  # noqa: F401  # type: ignore
        except Exception as exc:
            self._error = f"缺少依赖（av / sounddevice）: {exc}"
            self._logger.warning("实时输出不可用: %s", self._error)
            return
        idx, desc = self._pick_device(sd)
        if idx is None:
            self._error = desc
            self._logger.warning("实时输出不可用: %s", desc)
            return
        try:
            stream = sd.RawOutputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="int16",
                device=idx,
            )
            stream.start()
        except Exception as exc:
            self._error = f"打开输出设备失败: {exc}"
            self._logger.warning("实时输出不可用: %s", self._error)
            return
        self._stream = stream
        self._device_name = desc
        with self._cond:
            self._running = True
        self._thread = threading.Thread(target=self._decode_loop, name="vobe-rt-output", daemon=True)
        self._thread.start()
        self._logger.info("实时输出已开启: %s @ %dHz", desc, self.sample_rate)

    def stop(self) -> None:
        with self._cond:
            was_running = self._running
            self._running = False
            self._cond.notify_all()
        thread, self._thread = self._thread, None
        if thread is not None and thread.is_alive():
            thread.join(timeout=2)
        stream, self._stream = self._stream, None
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

    def feed(self, data: bytes) -> None:
        if not self._running:
            return
        with self._cond:
            self._buf.extend(data)
            if len(self._buf) > 2 * 1024 * 1024:  # 2MB 上限，防止长录音拖慢重解码
                self._buf = self._buf[-1024 * 1024:]
            self._version += 1
            self._cond.notify_all()

    # ---- 解码线程 ----
    def _decode_loop(self) -> None:
        try:
            import av  # type: ignore
            from av import AudioFrame  # noqa: F401
        except Exception as exc:  # pragma: no cover
            self._error = f"解码器不可用: {exc}"
            return
        seen_version = -1
        while True:
            with self._cond:
                while self._running and self._version == seen_version:
                    self._cond.wait(0.1)
                if not self._running and self._version == seen_version:
                    break
                seen_version = self._version
                snapshot = bytes(self._buf)
            if not snapshot:
                continue
            try:
                self._decode_snapshot(av, snapshot)
            except Exception as exc:
                self._error = f"解码失败: {exc}"
                self._logger.debug("实时输出解码异常: %s", exc)
            with self._cond:
                if not self._running:
                    break
            # 给分片到达留一点节奏，避免空转
            with self._cond:
                self._cond.wait(0.02)

    def _decode_snapshot(self, av, snapshot: bytes) -> None:
        stream = self._stream
        if stream is None:
            return
        resampler = av.AudioResampler(format="s16", layout="mono", rate=self.sample_rate)
        total = 0
        with av.open(io.BytesIO(snapshot)) as container:
            audio_streams = list(container.streams.audio)
            if not audio_streams:
                return
            astream = audio_streams[0]
            for frame in container.decode(astream):
                for out in resampler.resample(frame):
                    total += self._consume_frame(out, stream, total)
            for out in resampler.resample(None):
                total += self._consume_frame(out, stream, total)
        self._played_samples = total

    def _consume_frame(self, frame, stream, position: int) -> int:
        """把已重采样为 48k 单声道 s16 的一帧，跳过已播放部分后写入输出流。

        position 为该帧在整段流中的起始采样序号；已播放的采样数记录在
        self._played_samples，重解码整段快照时只输出 position 之后的新增部分。
        """
        pcm = frame.to_ndarray().tobytes()
        samples = len(pcm) // 2
        if samples <= 0:
            return 0
        skip = max(0, self._played_samples - position)
        if skip < samples:
            chunk = pcm[skip * 2:]
            try:
                stream.write(chunk)
                self._bytes += len(chunk)
                self._frames += 1
            except Exception as exc:
                self._error = f"写入输出设备失败: {exc}"
                self._logger.warning(self._error)
        return samples

    def status(self) -> dict:
        return {
            "enabled": self.enabled,
            "running": self._running,
            "device": self._device_name,
            "keyword": self.keyword,
            "frames": self._frames,
            "bytes": self._bytes,
            "error": self._error,
        }

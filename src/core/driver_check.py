# -*- coding: utf-8 -*-
"""本地声卡桥接驱动检测与卸载引导。

只检测当前操作系统所需的虚拟声卡组件（Windows VB-Cable / macOS BlackHole /
Linux PulseAudio 虚拟 sink）；其他平台不参与看板展示。检测结果供
``/api/local/status`` 的 ``audio_driver`` 字段与电脑端看板「本地驱动」卡片使用。

状态机：
- ready：期望端点全部匹配；
- partial：仅匹配到一部分端点；
- missing：没有匹配到任何端点；
- unsupported：当前平台不在支持范围内。
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import webbrowser
from typing import Any

from .platform.factory import platform_key

GUIDES: dict[str, dict[str, Any]] = {
    "windows": {
        "name": "VB-Cable",
        "guide_url": "https://vb-audio.com/Cable/",
        "expected": ["CABLE Input", "CABLE Output"],
    },
    "macos": {
        "name": "BlackHole 2ch",
        "guide_url": "https://existential.audio/blackhole/",
        "expected": ["BlackHole 2ch"],
    },
    "linux": {
        "name": "PulseAudio 虚拟 sink",
        "guide_url": "https://www.freedesktop.org/wiki/Software/PulseAudio/",
        "expected": ["vobe_sink", "vobe_sink.monitor"],
    },
}


# ---- 设备枚举 ----

def _sounddevice_lists() -> tuple[list[str], list[str], str]:
    """返回 (输出端名, 输入端名, 错误文案)；枚举失败时两端为空。"""
    try:
        import sounddevice as sd  # type: ignore
    except Exception as exc:
        return [], [], f"sounddevice 不可用: {exc}"
    try:
        devices = sd.query_devices()
    except Exception as exc:
        return [], [], f"枚举音频设备失败: {exc}"
    outs: list[str] = []
    ins: list[str] = []
    for dev in devices:
        name = str(dev.get("name", "")).strip()
        if not name:
            continue
        try:
            if int(dev.get("max_output_channels", 0)) > 0 and name not in outs:
                outs.append(name)
            if int(dev.get("max_input_channels", 0)) > 0 and name not in ins:
                ins.append(name)
        except (TypeError, ValueError):
            continue
    return outs, ins, ""


def _match(keyword: str, devices: list[str]) -> list[str]:
    kw = (keyword or "").strip().lower()
    if not kw:
        return []
    return [d for d in devices if kw in d.lower()]


def _pactl(*args: str) -> tuple[int, str, str]:
    exe = shutil.which("pactl")
    if not exe:
        return 127, "", "未找到 pactl 命令（需要 PulseAudio 或 PipeWire-pulse）"
    try:
        res = subprocess.run([exe, *args], capture_output=True, text=True, timeout=5)
        return res.returncode, res.stdout, res.stderr.strip()
    except Exception as exc:
        return 1, "", f"pactl 调用失败: {exc}"


def _short_pactl_names(kind: str) -> list[str]:
    """解析 ``pactl list short sinks|sources`` 第二列为设备名。"""
    code, out, err = _pactl("list", "short", kind)
    if code != 0:
        return []
    names: list[str] = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[1].strip() not in names:
            names.append(parts[1].strip())
    return names


# ---- 各平台检测 ----

def _inspect_sounddevice(platform: str, cfg: dict) -> dict[str, Any]:
    audio = cfg.get("audio", {})
    out_kw = str(audio.get("output_device_keyword") or "")
    in_kw = str(audio.get("input_device_keyword") or "")
    outs, ins, err = _sounddevice_lists()
    guide = GUIDES[platform]
    expected = list(guide["expected"])

    if platform == "macos":
        # BlackHole 在 CoreAudio 中同时出现在播放与录音两端，任一匹配即视为命中。
        matched = _match(out_kw, outs) or _match(in_kw, ins)
        ready = bool(matched)
    else:
        matched_out = _match(out_kw, outs)
        matched_in = _match(in_kw, ins)
        matched = matched_out + matched_in
        # 播放端与录音端各命中至少一个即视为就绪。
        ready = bool(matched_out) and bool(matched_in)

    # 去重，保持出现顺序
    seen: set[str] = set()
    matched = [name for name in matched if not (name in seen or seen.add(name))]

    state = "ready" if ready else ("partial" if matched else "missing")

    if matched:
        message = f"已识别：{' · '.join(matched)}" if state == "ready" \
            else f"仅匹配到：{' · '.join(matched)}，请检查另一端或配置关键字"
    else:
        message = err or f"未找到匹配设备（关键字 {out_kw} / {in_kw}）"

    return {
        "platform": platform,
        "id": platform,
        "name": guide["name"],
        "state": state,
        "endpoints": expected,
        "matched": matched,
        "message": message,
        "guide_url": guide["guide_url"],
        "guide_cmd": None,
        "uninstall": _uninstall_descriptor(platform),
    }


def _inspect_linux(cfg: dict) -> dict[str, Any]:
    audio = cfg.get("audio", {})
    kw = str(audio.get("output_device_keyword") or audio.get("input_device_keyword") or "vobe_sink")
    guide = GUIDES["linux"]
    sinks = _short_pactl_names("sinks")
    sources = _short_pactl_names("sources")
    matched_sink = _match(kw, sinks)
    matched_source = [s for s in _match(kw, sources) if s.endswith(".monitor") or "monitor" in s.lower()]
    matched_names = matched_sink + matched_source
    expected = guide["expected"]

    state = "ready" if len(matched_names) >= 2 else ("partial" if matched_names else "missing")
    _, _, pactl_err = _pactl("info")
    if matched_names:
        message = f"已识别：{' · '.join(matched_names)}"
    else:
        message = pactl_err or f"未找到虚拟 sink（关键字 {kw}）"

    guide_cmd = (
        "pactl load-module module-null-sink sink_name=vobe_sink "
        'sink_properties=device.description=VOBE-Mic\n'
        "pactl set-default-source vobe_sink.monitor"
    )
    return {
        "platform": "linux",
        "id": "linux",
        "name": guide["name"],
        "state": state,
        "endpoints": expected,
        "matched": matched_names,
        "message": message,
        "guide_url": guide["guide_url"],
        "guide_cmd": guide_cmd,
        "uninstall": _uninstall_descriptor("linux"),
    }


# ---- 卸载信息 ----

def _find_windows_uninstaller() -> str | None:
    """在注册表卸载项中查找 VB-Cable 的卸载命令。"""
    if sys.platform != "win32":
        return None
    try:
        import winreg
    except Exception:
        return None

    needles = ("vb-cable", "vbcable", "vb-audio cable", "virtual audio cable")
    roots = (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER)
    paths = (
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
        r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
    )

    def _value(key: Any, name: str) -> str | None:
        try:
            val, _ = winreg.QueryValueEx(key, name)
            return str(val)
        except OSError:
            return None

    for root in roots:
        for path in paths:
            try:
                parent = winreg.OpenKey(root, path)
            except OSError:
                continue
            try:
                sub_count = winreg.QueryInfoKey(parent)[0]
                for i in range(sub_count):
                    try:
                        sub_name = winreg.EnumKey(parent, i)
                        sub = winreg.OpenKey(parent, sub_name)
                    except OSError:
                        continue
                    try:
                        name = (_value(sub, "DisplayName") or "").lower()
                        if not any(n in name for n in needles):
                            continue
                        uninstall = _value(sub, "QuietUninstallString") or _value(sub, "UninstallString")
                        if uninstall:
                            return uninstall
                    finally:
                        winreg.CloseKey(sub)
            finally:
                winreg.CloseKey(parent)
    return None


def _uninstall_descriptor(platform: str) -> dict[str, Any]:
    if platform == "windows":
        return {
            "supported": True,
            "kind": "uninstaller",
            "label": "卸载 VB-Cable",
            "hint": "卸载后需重启电脑或重启 Windows 音频服务生效",
            "uninstall_string": _find_windows_uninstaller(),
        }
    if platform == "macos":
        return {
            "supported": True,
            "kind": "command",
            "label": "复制卸载命令",
            "hint": "BlackHole 由 Homebrew 安装时可用此命令移除，执行后需重启 coreaudiod",
            "command": "brew uninstall blackhole-2ch",
        }
    if platform == "linux":
        return {
            "supported": True,
            "kind": "action",
            "label": "移除虚拟 sink",
            "hint": "移除后 vobe_sink 及其 monitor 录音源将从音频系统消失",
            "command": None,
        }
    return {"supported": False, "kind": "none", "label": "", "hint": "", "command": None}


def inspect_driver(cfg: dict) -> dict[str, Any]:
    """检测当前平台的声卡桥接驱动，返回状态描述字典。"""
    platform = platform_key()
    if platform not in GUIDES:
        return {
            "platform": platform,
            "id": platform,
            "name": "未知平台",
            "state": "unsupported",
            "endpoints": [],
            "matched": [],
            "message": "当前平台暂不提供声卡桥接驱动检测",
            "guide_url": None,
            "guide_cmd": None,
            "uninstall": {"supported": False, "kind": "none", "label": "", "hint": "", "command": None},
        }
    try:
        if platform == "linux":
            return _inspect_linux(cfg)
        return _inspect_sounddevice(platform, cfg)
    except Exception as exc:  # 检测异常不影响主服务
        guide = GUIDES[platform]
        return {
            "platform": platform,
            "id": platform,
            "name": guide["name"],
            "state": "missing",
            "endpoints": guide["expected"],
            "matched": [],
            "message": f"驱动检测异常: {exc}",
            "guide_url": guide["guide_url"],
            "guide_cmd": None,
            "uninstall": _uninstall_descriptor(platform),
        }


def _unload_linux_sink() -> tuple[bool, str]:
    """卸载 vobe_sink 对应的 null-sink 模块（按模块编号精确卸载）。"""
    code, out, err = _pactl("list", "short", "modules")
    if code != 0:
        return False, err or "无法列出 PulseAudio 模块"
    target_idx: str | None = None
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        if "module-null-sink" not in parts[1]:
            continue
        if "sink_name=vobe_sink" in parts[2]:
            target_idx = parts[0].strip()
            break
    if target_idx is None:
        return False, "未找到 vobe_sink 对应的虚拟 sink 模块"
    code, _, err = _pactl("unload-module", target_idx)
    if code != 0:
        return False, err or f"卸载模块失败（exit={code}）"
    return True, "已移除 vobe_sink 虚拟 sink 及其 monitor 录音源"


def uninstall_driver(desc: dict[str, Any]) -> tuple[bool, str]:
    """按平台执行卸载动作，返回 (是否成功, 结果文案)。"""
    platform = desc.get("platform", "")
    uninstall = desc.get("uninstall") or {}
    if not uninstall.get("supported"):
        return False, "当前平台不提供一键卸载"

    if platform == "windows":
        uninstall_string = uninstall.get("uninstall_string")
        if uninstall_string:
            try:
                subprocess.Popen(uninstall_string, shell=True)
                return True, "已启动系统卸载程序，请在弹出窗口中完成卸载"
            except Exception as exc:
                return False, f"启动卸载程序失败: {exc}"
        webbrowser.open("ms-settings:appsfeatures")
        return True, "已打开系统已安装应用列表，请找到 VB-Cable 后卸载"

    if platform == "macos":
        command = uninstall.get("command") or ""
        return True, f"卸载命令：{command}（终端执行后需 sudo killall coreaudiod）"

    if platform == "linux":
        return _unload_linux_sink()

    return False, "当前平台不支持卸载"

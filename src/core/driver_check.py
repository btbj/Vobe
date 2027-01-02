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

from .. import i18n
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
        "name": "PulseAudio virtual sink",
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
        return [], [], f"sounddevice unavailable: {exc}"
    try:
        devices = sd.query_devices()
    except Exception as exc:
        return [], [], f"audio device enumeration failed: {exc}"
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
        return 127, "", "pactl not found (requires PulseAudio or PipeWire-pulse)"
    try:
        res = subprocess.run([exe, *args], capture_output=True, text=True, timeout=5)
        return res.returncode, res.stdout, res.stderr.strip()
    except Exception as exc:
        return 1, "", f"pactl call failed: {exc}"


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
    matched_text = " · ".join(matched)
    missing_expected = [ep for ep in expected if ep.lower() not in matched_text.lower()]
    missing_text = " · ".join(missing_expected) or "-"

    if state == "ready":
        message_code = "driver.state.ready"
        params = {"name": guide["name"], "matched": matched_text}
    elif state == "partial":
        message_code = "driver.state.partial"
        params = {
            "name": guide["name"],
            "matched": matched_text,
            "missing": missing_text,
        }
    elif err:
        message_code = "driver.state.missing_error"
        params = {"name": guide["name"], "detail": err, "missing": " · ".join(expected)}
    else:
        message_code = "driver.state.missing"
        params = {"name": guide["name"], "missing": " · ".join(expected)}

    return {
        "platform": platform,
        "id": platform,
        "name": guide["name"],
        "state": state,
        "endpoints": expected,
        "matched": matched,
        "missing": missing_expected,
        "message_code": message_code,
        "params": params,
        "message": i18n.LocalizedText(message_code, params),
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
    matched_text = " · ".join(matched_names)
    missing_expected = [ep for ep in expected if ep not in matched_names]
    missing_text = " · ".join(missing_expected) or "-"
    if state == "ready":
        message_code = "driver.state.ready"
        params = {"name": guide["name"], "matched": matched_text}
    elif state == "partial":
        message_code = "driver.state.partial"
        params = {
            "name": guide["name"],
            "matched": matched_text,
            "missing": missing_text,
        }
    elif pactl_err:
        message_code = "driver.state.missing_error"
        params = {"name": guide["name"], "detail": pactl_err, "missing": " · ".join(expected)}
    else:
        message_code = "driver.state.missing"
        params = {"name": guide["name"], "missing": " · ".join(expected)}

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
        "missing": missing_expected,
        "message_code": message_code,
        "params": params,
        "message": i18n.LocalizedText(message_code, params),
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
            "label": "卸载 VB-Cable",  # i18n-allow: legacy compatibility field (UI renders label_code)
            "label_code": "driver.uninstall.label.windows",
            "hint": "卸载后需重启电脑或重启 Windows 音频服务生效",  # i18n-allow: legacy compatibility field (UI renders hint_code)
            "hint_code": "driver.uninstall.hint.windows",
            "uninstall_string": _find_windows_uninstaller(),
        }
    if platform == "macos":
        return {
            "supported": True,
            "kind": "command",
            "label": "复制卸载命令",  # i18n-allow: legacy compatibility field (UI renders label_code)
            "label_code": "driver.card.uninstall_copy",
            "hint": "BlackHole 由 Homebrew 安装时可用此命令移除，执行后需重启 coreaudiod",  # i18n-allow: legacy compatibility field (UI renders hint_code)
            "hint_code": "driver.uninstall.hint.macos",
            "command": "brew uninstall blackhole-2ch",
        }
    if platform == "linux":
        return {
            "supported": True,
            "kind": "action",
            "label": "移除虚拟 sink",  # i18n-allow: legacy compatibility field (UI renders label_code)
            "label_code": "driver.uninstall.label.linux",
            "hint": "移除后 vobe_sink 及其 monitor 录音源将从音频系统消失",  # i18n-allow: legacy compatibility field (UI renders hint_code)
            "hint_code": "driver.uninstall.hint.linux",
            "command": None,
        }
    return {"supported": False, "kind": "none", "label": "", "hint": "", "command": None}


def inspect_driver(cfg: dict) -> dict[str, Any]:
    """检测当前平台的声卡桥接驱动，返回状态描述字典。"""
    platform = platform_key()
    if platform not in GUIDES:
        message_code = "driver.state.unsupported"
        params: dict[str, Any] = {}
        return {
            "platform": platform,
            "id": platform,
            "name": "Unknown platform",
            "state": "unsupported",
            "endpoints": [],
            "matched": [],
            "missing": [],
            "message_code": message_code,
            "params": params,
            "message": i18n.LocalizedText(message_code, params),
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
        message_code = "driver.state.error"
        params = {"detail": str(exc)}
        return {
            "platform": platform,
            "id": platform,
            "name": guide["name"],
            "state": "missing",
            "endpoints": guide["expected"],
            "matched": [],
            "missing": list(guide["expected"]),
            "message_code": message_code,
            "params": params,
            "message": i18n.LocalizedText(message_code, params),
            "guide_url": guide["guide_url"],
            "guide_cmd": None,
            "uninstall": _uninstall_descriptor(platform),
        }


def _unload_linux_sink() -> tuple[bool, str]:
    """卸载 vobe_sink 对应的 null-sink 模块（按模块编号精确卸载）。"""
    code, out, err = _pactl("list", "short", "modules")
    if code != 0:
        if err:
            return False, err
        return False, i18n.LocalizedText("driver.uninstall.linux_list_failed")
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
        return False, i18n.LocalizedText("driver.uninstall.linux_missing_module")
    code, _, err = _pactl("unload-module", target_idx)
    if code != 0:
        if err:
            return False, err
        return False, i18n.LocalizedText("driver.uninstall.linux_unload_failed", {"code": code})
    return True, i18n.LocalizedText("driver.uninstall.linux_unloaded")


def uninstall_driver(desc: dict[str, Any]) -> tuple[bool, str]:
    """按平台执行卸载动作，返回 (是否成功, 结果文案)。"""
    platform = desc.get("platform", "")
    uninstall = desc.get("uninstall") or {}
    if not uninstall.get("supported"):
        return False, i18n.LocalizedText("driver.uninstall.unsupported")

    if platform == "windows":
        uninstall_string = uninstall.get("uninstall_string")
        if uninstall_string:
            try:
                subprocess.Popen(uninstall_string, shell=True)
                return True, i18n.LocalizedText("driver.uninstall.started")
            except Exception as exc:
                return False, i18n.LocalizedText("driver.uninstall.start_failed", {"detail": str(exc)})
        webbrowser.open("ms-settings:appsfeatures")
        return True, i18n.LocalizedText("driver.uninstall.apps_opened")

    if platform == "macos":
        command = uninstall.get("command") or ""
        return True, i18n.LocalizedText("driver.uninstall.macos_command", {"command": command})

    if platform == "linux":
        return _unload_linux_sink()

    return False, i18n.LocalizedText("driver.uninstall.unsupported_platform")

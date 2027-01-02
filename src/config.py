# -*- coding: utf-8 -*-
"""配置加载与保存。

- 源码运行：工程根目录的 ``config.json``（本地运行文件，不纳入 Git）；
- Windows / Linux 打包：可执行文件所在目录的 ``config.json``（便携模式）；
- macOS 打包：``~/Library/Application Support/VOBE/config.json``，避免写入只读的 .app 包。

运行时以当前平台默认配置为底，``config.json`` 只保存用户明确修改过的字段；
``config.example.json`` 提供完整字段与各平台默认值示例。
平台专用默认值（如虚拟声卡设备关键字）由平台工厂按当前系统给出，不写死在模板里。
"""
from __future__ import annotations

import json
import logging
import secrets
import sys
from pathlib import Path
from typing import Any

from . import i18n
from .core.platform.factory import default_audio_keywords

_DEFAULT_INPUT_KEYWORD, _DEFAULT_OUTPUT_KEYWORD = default_audio_keywords()
_MISSING = object()


def resolve_base_dir(
    frozen: bool,
    platform_name: str,
    executable: str,
    home: str,
    module_file: str,
) -> Path:
    """解析运行数据根目录（配置/日志/证书/录音落盘均位于其下）。"""
    if frozen:
        if platform_name == "darwin":
            return Path(home) / "Library" / "Application Support" / "VOBE"
        return Path(executable).resolve().parent
    return Path(module_file).resolve().parents[1]


def generate_pair_code(exclude: str = "") -> str:
    """生成一个 6 位数字配对码（100000-999999），避免旧版本固定的 000000。"""
    old = str(exclude or "")
    while True:
        code = str(secrets.randbelow(900000) + 100000)
        if code != old:
            return code


def _pair_code_ready(value: object) -> bool:
    """合法配对码：6 位数字，且不是旧版本遗留的全零占位值。"""
    code = str(value or "")
    return len(code) == 6 and code.isdigit() and code != "000000"


def _default_shortcuts() -> list[dict[str, str]]:
    """按平台给出常用快捷键默认值：macOS 用 Cmd，其余平台用 Ctrl。"""
    mod = "cmd" if sys.platform == "darwin" else "ctrl"
    win_key = "alt+tab" if sys.platform != "darwin" else "cmd+tab"
    return [
        {"id": "copy", "label": "复制", "code": f"{mod}+c"},  # i18n-allow: legacy default shortcut label (UI renders by id)
        {"id": "paste", "label": "粘贴", "code": f"{mod}+v"},  # i18n-allow: legacy default shortcut label (UI renders by id)
        {"id": "enter", "label": "回车", "code": "enter"},  # i18n-allow: legacy default shortcut label (UI renders by id)
        {"id": "backspace", "label": "退格", "code": "backspace"},  # i18n-allow: legacy default shortcut label (UI renders by id)
        {"id": "switch_window", "label": "切换窗口", "code": win_key},  # i18n-allow: legacy default shortcut label (UI renders by id)
        {"id": "escape", "label": "Esc", "code": "escape"},
    ]


def normalize_shortcuts(items: object) -> list[dict[str, Any]]:
    """旧配置快捷键没有 id 时，按 code 与内置默认项匹配推断稳定 id。"""
    if not isinstance(items, list):
        return json.loads(json.dumps(_default_shortcuts(), ensure_ascii=False))
    by_code = {
        str(item.get("code") or "").strip().lower(): str(item.get("id") or "")
        for item in _default_shortcuts()
    }
    result: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        copy_item = dict(item)
        if not copy_item.get("id"):
            code = str(copy_item.get("code") or "").strip().lower()
            inferred = by_code.get(code, "")
            if inferred:
                copy_item["id"] = inferred
        result.append(copy_item)
    return result

BASE_DIR = resolve_base_dir(
    bool(getattr(sys, "frozen", False)),
    sys.platform,
    sys.executable,
    str(Path.home()),
    __file__,
)

CONFIG_PATH = BASE_DIR / "config.json"
LOG_DIR = BASE_DIR / "logs"
RECORDING_DIR = BASE_DIR / "recordings"
CERT_DIR = BASE_DIR / "certs"

if getattr(sys, "frozen", False):
    _MEI = Path(getattr(sys, "_MEIPASS", BASE_DIR))
    STATIC_DIR = _MEI / "static"
    ASSET_DIR = _MEI / "assets"
else:
    STATIC_DIR = BASE_DIR / "static"
    ASSET_DIR = BASE_DIR / "assets"

DEFAULT_CONFIG = {
    "host": "0.0.0.0",
    "port": 8080,
    "pair_code": "",
    "theme": "auto",
    "locale": "auto",
    "security": {
        "https_enabled": True,
        "cert_host": "vobe.local",
        "allowed_origins": [],
        "rotate_pair_code_after_pairing": True,
    },
    "audio": {
        "format": "webm_opus",
        "sample_rate": 16000,
        "channels": 1,
        "save_enabled": False,
        "save_path": "recordings",
        "buffer_max_seconds": 2.0,
        "buffer_max_bytes": 1048576,
        "rt_drain_timeout_seconds": 5.0,
        "output_device_keyword": _DEFAULT_OUTPUT_KEYWORD,
        "input_device_keyword": _DEFAULT_INPUT_KEYWORD,
        "auto_switch_input": False,
        "rt_output_enabled": True,
    },
    "mouse": {"sensitivity": 1.0, "wheel_ratio": 1.5, "inertia": True},
    "ime": {
        "voice_trigger": "off",
        "voice_mode": "hold",
        "voice_hotkey": "",
    },
    "web": {
        "title": "VOBE",
        "shortcuts": _default_shortcuts(),
    },
    "log_level": "INFO",
    "discovery": {"enabled": False, "udp_port": 28766, "interval_seconds": 3},
}


def _merge(base: dict, override: dict) -> dict:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _apply_platform_audio_defaults(cfg: dict) -> None:
    """平台音频设备关键字为空/缺失时回退当前平台默认值，只有非空自定义值才覆盖。"""
    audio = cfg.setdefault("audio", {})
    if not str(audio.get("output_device_keyword") or "").strip():
        audio["output_device_keyword"] = _DEFAULT_OUTPUT_KEYWORD
    if not str(audio.get("input_device_keyword") or "").strip():
        audio["input_device_keyword"] = _DEFAULT_INPUT_KEYWORD


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        cfg = json.loads(json.dumps(DEFAULT_CONFIG, ensure_ascii=False))
        cfg["pair_code"] = generate_pair_code()
        save_config(cfg)
        return cfg
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        user_cfg = json.load(f)
    merged = _merge(DEFAULT_CONFIG, user_cfg)
    _apply_platform_audio_defaults(merged)
    changed = False
    # 首次启动（或旧版本遗留 000000 / 非法值）自动生成 6 位随机码并持久化。
    if not _pair_code_ready(merged.get("pair_code")):
        merged["pair_code"] = generate_pair_code(str(merged.get("pair_code") or ""))
        changed = True
    theme = str(merged.get("theme", "auto")).lower()
    if theme not in ("dark", "light", "auto"):
        theme = "auto"
    if merged.get("theme") != theme:
        merged["theme"] = theme
        changed = True
    # 语言配置：auto / zh-CN / en-US；缺失保持默认 auto，非法值静默修正为 auto 并记日志。
    raw_locale = user_cfg.get("locale") if isinstance(user_cfg, dict) else None
    locale = i18n.normalize_locale_setting(raw_locale)
    if locale is None:
        i18n.log_event(
            logging.getLogger("vobe"), "warning", "log.config.invalid_locale",
            {"value": repr(raw_locale)},
        )
        locale = i18n.AUTO_SETTING
    elif raw_locale is None and isinstance(user_cfg, dict) and "locale" not in user_cfg:
        i18n.log_event(logging.getLogger("vobe"), "info", "log.config.locale_default")
    if merged.get("locale") != locale:
        merged["locale"] = locale
        changed = True
    web_cfg = merged.setdefault("web", {})
    web_cfg["shortcuts"] = normalize_shortcuts(web_cfg.get("shortcuts"))
    # 旧版本地配置可能只保留 security.allowed_origins，导致 HTTPS 开关被清空。
    security = merged.setdefault("security", {})
    if "https_enabled" not in security:
        security["https_enabled"] = True
        changed = True
    if "cert_host" not in security:
        security["cert_host"] = "vobe.local"
        changed = True
    if changed:
        save_config(merged)
    return merged


def _diff_value(value: Any, base: Any) -> Any:
    """返回 value 相对 base 的差异；完全相同（含嵌套字典）返回 _MISSING。"""
    if isinstance(value, dict) and isinstance(base, dict):
        diff: dict[str, Any] = {}
        for key, item in value.items():
            if key in base:
                sub = _diff_value(item, base[key])
                if sub is not _MISSING:
                    diff[key] = sub
            else:
                diff[key] = json.loads(json.dumps(item, ensure_ascii=False))
        return diff if diff else _MISSING
    if value == base:
        return _MISSING
    return json.loads(json.dumps(value, ensure_ascii=False))


def minimal_overrides(cfg: dict) -> dict:
    """仅保留相对当前平台默认配置有差异的字段（以及平台未知的扩展字段）。"""
    result: dict[str, Any] = {}
    for key, value in cfg.items():
        if key in DEFAULT_CONFIG:
            diff = _diff_value(value, DEFAULT_CONFIG[key])
            if diff is not _MISSING:
                result[key] = diff
        else:
            result[key] = json.loads(json.dumps(value, ensure_ascii=False))
    return result


def save_config(cfg: dict) -> None:
    """写回 config.json：只落盘用户明确覆盖的字段，平台默认值不固化到文件。"""
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    overrides = minimal_overrides(cfg)
    with CONFIG_PATH.open("w", encoding="utf-8") as f:
        json.dump(overrides, f, ensure_ascii=False, indent=2)


def ensure_dirs() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    RECORDING_DIR.mkdir(parents=True, exist_ok=True)
    CERT_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("vobe")
    i18n.log_event(logger, "info", "log.config.base_dir", {"path": BASE_DIR})
    i18n.log_event(logger, "info", "log.config.cert_dir", {"path": CERT_DIR})
    i18n.log_event(logger, "info", "log.cert.dir_writable", {"path": CERT_DIR.exists()})
    return CERT_DIR


def cert_paths() -> tuple[Path, Path]:
    return CERT_DIR / "vobe.crt", CERT_DIR / "vobe.key"

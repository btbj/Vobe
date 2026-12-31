# -*- coding: utf-8 -*-
"""配置加载与保存。

配置文件位于工程根目录 config.json；打包后以可执行文件所在目录为根。
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

from .core.platform.factory import default_audio_keywords

_DEFAULT_INPUT_KEYWORD, _DEFAULT_OUTPUT_KEYWORD = default_audio_keywords()


def _default_shortcuts() -> list[dict[str, str]]:
    """按平台给出常用快捷键默认值：macOS 用 Cmd，其余平台用 Ctrl。"""
    mod = "cmd" if sys.platform == "darwin" else "ctrl"
    win_key = "alt+tab" if sys.platform != "darwin" else "cmd+tab"
    return [
        {"label": "复制", "code": f"{mod}+c"},
        {"label": "粘贴", "code": f"{mod}+v"},
        {"label": "回车", "code": "enter"},
        {"label": "退格", "code": "backspace"},
        {"label": "切换窗口", "code": win_key},
        {"label": "Esc", "code": "escape"},
    ]

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    # config.py 位于 vobe/src/config.py，工程根目录为上两级。
    BASE_DIR = Path(__file__).resolve().parents[1]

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
    "pair_code": "000000",
    "security": {
        "https_enabled": True,
        "cert_host": "vobe.local",
        "allowed_origins": [],
    },
    "audio": {
        "format": "webm_opus",
        "sample_rate": 16000,
        "channels": 1,
        "save_enabled": True,
        "save_path": "recordings",
        "max_buffer_seconds": 0.6,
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


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        save_config(DEFAULT_CONFIG)
        return json.loads(json.dumps(DEFAULT_CONFIG, ensure_ascii=False))
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        user_cfg = json.load(f)
    merged = _merge(DEFAULT_CONFIG, user_cfg)
    # 旧版本地配置可能只保留 security.allowed_origins，导致 HTTPS 开关被清空。
    security = merged.setdefault("security", {})
    security.setdefault("https_enabled", True)
    security.setdefault("cert_host", "vobe.local")
    return merged


def save_config(cfg: dict) -> None:
    with CONFIG_PATH.open("w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def ensure_dirs() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    RECORDING_DIR.mkdir(parents=True, exist_ok=True)
    CERT_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("vobe")
    logger.info("运行目录: %s", BASE_DIR)
    logger.info("证书目录: %s", CERT_DIR)
    logger.info("证书目录可写: %s", CERT_DIR.exists())
    return CERT_DIR


def cert_paths() -> tuple[Path, Path]:
    return CERT_DIR / "vobe.crt", CERT_DIR / "vobe.key"

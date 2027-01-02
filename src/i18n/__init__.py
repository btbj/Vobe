# -*- coding: utf-8 -*-
"""多语言基础设施：语言解析、字典加载、回退与格式化渲染。

设计约定见 ``design/VOBE-多语言拓展计划书.md`` §3.1 / §3.4：
- 支持 ``zh-CN`` 与 ``en-US``，默认回退语言 ``en-US``；配置值 ``auto`` 跟随系统 UI
  语言，仅系统主语言为中文（``zh*``）时优先 ``zh-CN``，其余一律回退 ``en-US``；
- 字典为扁平点分键 JSON，源码与 PyInstaller 冻结态共用同一读取逻辑；
- 缺键回退顺序：当前语言 → ``en-US`` → 键名本身，并记录警告日志；
- 复数键：英文 ``#one / #other``，中文仅 ``#other``。
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from . import formatter

SUPPORTED_LOCALES: tuple[str, ...] = ("zh-CN", "en-US")
# 默认回退语言：auto 下仅系统主语言为中文时优先 zh-CN，其余语言统一回退 en-US。
FALLBACK_LOCALE = "en-US"
DEFAULT_LOCALE = FALLBACK_LOCALE
# 源语言：仅用于内置中文兜底与 LocalizedText 旧兼容字符串，不参与界面语言选择。
SOURCE_LOCALE = "zh-CN"
AUTO_SETTING = "auto"

# 冻结态打包漏掉字典文件时的最小中文兜底，保证程序可启动、不崩溃。
_BUILTIN_ZH: dict[str, str] = {
    "app.title": "VOBE",
    "top.status.waiting": "等待手机接入",
    "left.pair.rotate": "更换配对码",
    "config.hotkey.disabled": "未启用",
    "diag.startup.label": "启动自检",
    "diag.sum.ok": "正常",
    "h5.voice.hold": "按住说话",
    "msg.frames#other": "{count} 个分片",
    "msg.clients#other": "已连接 {count} 个客户端",
    "err.bad_json": "无效 JSON",
    "err.internal": "内部错误",
    "err.local_only": "仅本机可访问",
    "err.bad_origin": "来源校验失败",
    "err.not_authenticated": "未通过配对鉴权",
    "err.voice_busy": "另一设备正在进行语音输入",
    "err.hotkey_busy": "另一设备正在使用语音热键",
    "msg.di.off": "未启用自动切换",
    "msg.di.untouched": "未改动默认麦克风",
    "msg.rt.finished": "完成",
    "msg.rt.timeout": "超时强制停止",
    "msg.rt.error": "实时输出异常",
    "msg.rt.no_session": "无实时输出会话",
    "log.app.started": "VOBE 服务已启动",
}

# 冻结态打包漏掉缺失的英文字典时的最小英文兜底（默认回退语言，键与 _BUILTIN_ZH 对齐）。
_BUILTIN_EN: dict[str, str] = {
    "app.title": "VOBE",
    "top.status.waiting": "Waiting for phone",
    "left.pair.rotate": "New code",
    "config.hotkey.disabled": "Off",
    "diag.startup.label": "Startup self-check",
    "diag.sum.ok": "OK",
    "h5.voice.hold": "Hold to talk",
    "msg.frames#other": "{count} frames",
    "msg.clients#other": "{count} clients connected",
    "err.bad_json": "Invalid JSON",
    "err.internal": "Internal error",
    "err.local_only": "Local access only",
    "err.bad_origin": "Origin check failed",
    "err.not_authenticated": "Pairing authentication required",
    "err.voice_busy": "Another device is using voice input",
    "err.hotkey_busy": "Another device is using the voice hotkey",
    "msg.di.off": "Auto-switch off",
    "msg.di.untouched": "Default mic unchanged",
    "msg.rt.finished": "Finished",
    "msg.rt.timeout": "Timed out; forced stop",
    "msg.rt.error": "Realtime output error",
    "msg.rt.no_session": "No realtime output session",
    "log.app.started": "VOBE service started",
}

_lock = threading.RLock()
_catalogs: dict[str, dict[str, str]] | None = None
_catalog_errors: list[str] = []
_current_locale: str = DEFAULT_LOCALE
_system_language_cache: str | None = None
_warned_missing: set[tuple[str, str]] = set()


def available_locales() -> list[str]:
    """返回本期支持的语言列表（稳定顺序）。"""
    return list(SUPPORTED_LOCALES)


def locales_dir() -> Path:
    """字典所在目录：源码为 ``src/i18n/locales``，冻结态为 ``_MEIPASS/i18n/locales``。"""
    if getattr(sys, "frozen", False):
        mei = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
        primary = mei / "i18n" / "locales"
        legacy = mei / "src" / "i18n" / "locales"
        if primary.exists() or not legacy.exists():
            return primary
        return legacy
    return Path(__file__).resolve().parent / "locales"


def normalize_locale_setting(value: object) -> str | None:
    """规范化配置值：空/缺失→auto，合法值原样，非法值返回 None。"""
    if value is None:
        return AUTO_SETTING
    raw = str(value).strip()
    if raw == "" or raw == AUTO_SETTING:
        return AUTO_SETTING
    if raw in SUPPORTED_LOCALES:
        return raw
    return None


def match_language(language: object) -> str:
    """按主语言子标签匹配：zh*→zh-CN（系统中文优先中文），其余统一回退 en-US。"""
    raw = str(language or "").strip().replace("_", "-")
    primary = raw.split("-", 1)[0].lower()
    if primary == "zh":
        return SOURCE_LOCALE
    return FALLBACK_LOCALE


def _parse_macos_languages(text: str) -> str:
    for line in str(text or "").splitlines():
        token = line.strip().strip(",").strip()
        if not token or token in ("(", ")", "{"):
            continue
        token = token.strip('"').strip("'")
        if token:
            return token
    return ""


def _detect_system_ui_language() -> str:
    """读取操作系统 UI 语言；仅用于 ``auto`` 解析，失败时返回空串。"""
    try:
        if sys.platform.startswith("win"):
            import ctypes

            langid = int(ctypes.windll.kernel32.GetUserDefaultUILanguage())
            primary = langid & 0x3FF
            if primary == 0x04:
                return "zh-CN"
            if primary == 0x09:
                return "en-US"
            return ""
        if sys.platform == "darwin":
            try:
                out = subprocess.run(
                    ["defaults", "read", "-g", "AppleLanguages"],
                    capture_output=True,
                    text=True,
                    timeout=1.5,
                    check=False,
                )
                parsed = _parse_macos_languages(out.stdout)
                if parsed:
                    return parsed
            except Exception:
                pass
            return os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG", "")
        for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
            value = str(os.environ.get(name, "") or "").strip()
            if value and value not in ("C", "POSIX"):
                # 去掉 .UTF-8 编码与 @modifier 修饰，仅保留语言标签。
                return value.split(".", 1)[0].split("@", 1)[0]
    except Exception:
        return ""
    return ""


def system_ui_language(refresh: bool = False) -> str:
    """带缓存读取系统 UI 语言，避免 /api/status 每次请求都触发平台调用。"""
    global _system_language_cache
    if _system_language_cache is None or refresh:
        _system_language_cache = _detect_system_ui_language()
    return _system_language_cache or ""


def reset_system_language_cache() -> None:
    global _system_language_cache
    _system_language_cache = None


def resolve_locale(setting: object = AUTO_SETTING, system_lang: object | None = None) -> str:
    """把配置值解析为实际生效语言（仅返回受支持语言）。"""
    raw = "" if setting is None else str(setting).strip()
    if raw in SUPPORTED_LOCALES:
        return raw
    # auto、缺失或非法值：按系统 UI 语言匹配；仅系统中文优先 zh-CN，其余回退 en-US。
    language = system_lang if system_lang is not None else system_ui_language()
    return match_language(language)


def _load_one(path: Path, locale: str) -> tuple[dict[str, str], str | None]:
    if not path.exists():
        return {}, f"missing catalog file: {path}"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {}, f"failed to parse catalog: {path} ({exc})"
    if not isinstance(raw, dict):
        return {}, f"invalid catalog format (expected flat object): {path}"
    result: dict[str, str] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not isinstance(value, str):
            return {}, f"catalog contains non-string key/value: {path} ({key!r})"
        result[key] = value
    return result, None


def load_catalogs(logger: logging.Logger | None = None) -> dict[str, dict[str, str]]:
    """一次性载入全部语言字典；缺失或为空时记录错误并回退对应语言的内置最小兜底。"""
    global _catalogs, _catalog_errors
    with _lock:
        if _catalogs is not None:
            return _catalogs
        log = logger or logging.getLogger("vobe.i18n")
        catalogs: dict[str, dict[str, str]] = {}
        errors: list[str] = []
        root = locales_dir()
        for locale in SUPPORTED_LOCALES:
            data, error = _load_one(root / f"{locale}.json", locale)
            if error:
                errors.append(error)
                log.error(error)
            if data:
                catalogs[locale] = data
            else:
                if not error:
                    message = f"catalog is empty: {root / f'{locale}.json'}"
                    errors.append(message)
                    log.error(message)
                catalogs[locale] = {}
        if not catalogs.get(SOURCE_LOCALE):
            # 中文源语言字典缺失时使用内置中文兜底，保证 t() 仍可用。
            log.error("Chinese catalog unavailable; using built-in minimal fallback")
            catalogs[SOURCE_LOCALE] = dict(_BUILTIN_ZH)
        if not catalogs.get(FALLBACK_LOCALE):
            # 英文是默认回退语言，字典缺失时同样提供内置最小英文兜底。
            log.error("English catalog unavailable; using built-in minimal fallback")
            catalogs[FALLBACK_LOCALE] = dict(_BUILTIN_EN)
        _catalogs = catalogs
        _catalog_errors = errors
        return _catalogs


def reload_catalogs(logger: logging.Logger | None = None) -> dict[str, dict[str, str]]:
    """清空缓存后重新读取字典（测试与启动自检使用）。"""
    global _catalogs, _catalog_errors, _warned_missing
    with _lock:
        _catalogs = None
        _catalog_errors = []
        _warned_missing = set()
    return load_catalogs(logger)


def catalog_status(logger: logging.Logger | None = None) -> dict[str, Any]:
    """返回字典加载状态，供启动自检与测试判断「文件存在且条数 > 0」。"""
    catalogs = load_catalogs(logger)
    return {
        "ok": not _catalog_errors and all(len(catalogs.get(loc) or {}) > 0 for loc in SUPPORTED_LOCALES),
        "dir": str(locales_dir()),
        "counts": {loc: len(catalogs.get(loc) or {}) for loc in SUPPORTED_LOCALES},
        "errors": list(_catalog_errors),
    }


def messages_for(locale: str) -> dict[str, str]:
    """获取某语言的字典副本；不受支持的语言回退默认回退语言 en-US。"""
    target = str(locale or "")
    if target not in SUPPORTED_LOCALES:
        target = FALLBACK_LOCALE
    catalogs = load_catalogs()
    data = catalogs.get(target) or {}
    if not data and target != FALLBACK_LOCALE:
        data = catalogs.get(FALLBACK_LOCALE) or {}
    return dict(data)


def get_locale() -> str:
    """当前生效语言（始终为受支持语言之一）。"""
    with _lock:
        return _current_locale


def _set_effective(locale: str) -> str:
    global _current_locale
    with _lock:
        _current_locale = locale if locale in SUPPORTED_LOCALES else FALLBACK_LOCALE
        return _current_locale


def set_locale(locale: object) -> str:
    """设置当前生效语言；auto 走系统解析（中文系统优先中文）；非法值安全回退 en-US。"""
    raw = "" if locale is None else str(locale).strip()
    if raw in SUPPORTED_LOCALES:
        resolved = raw
    elif raw == "" or raw == AUTO_SETTING:
        resolved = resolve_locale(AUTO_SETTING)
    else:
        resolved = FALLBACK_LOCALE
    return _set_effective(resolved)


def initialize(setting: object = AUTO_SETTING, logger: logging.Logger | None = None,
               system_lang: object | None = None) -> str:
    """启动初始化：加载全部字典、校验非空、按配置解析并设置当前语言。"""
    log = logger or logging.getLogger("vobe.i18n")
    status = catalog_status(log)
    if not status["ok"]:
        log.error("i18n catalog self-check failed: %s", status)
    normalized = normalize_locale_setting(setting)
    if normalized is None:
        log.warning("invalid locale setting %r; falling back to auto", setting)
        normalized = AUTO_SETTING
    resolved = resolve_locale(normalized, system_lang=system_lang)
    return _set_effective(resolved)


def _lookup(locale: str, key: str, params: dict[str, Any]) -> str | None:
    catalogs = load_catalogs()
    data = catalogs.get(locale) or {}
    if not data:
        return None
    return formatter.format_from(data, key, params, locale)


def render(key: str, params: dict[str, Any] | None = None, locale: str | None = None) -> str:
    """按指定语言（缺省当前语言）渲染文案；缺键回退 en-US，再缺失返回键名并记一次警告。"""
    current = locale if locale in SUPPORTED_LOCALES else get_locale()
    values = localize_value(params or {}, current)
    text = _lookup(current, key, values)
    if text is None and current != FALLBACK_LOCALE:
        text = _lookup(FALLBACK_LOCALE, key, values)
    if text is not None:
        return text
    marker = (current, str(key))
    if marker not in _warned_missing:
        _warned_missing.add(marker)
        logging.getLogger("vobe.i18n").warning(
            "missing i18n key: %s (locale=%s)", key, current
        )
    return str(key)


def has_key(key: str) -> bool:
    """当前字典（任一已加载语言）是否包含指定键。"""
    catalogs = load_catalogs()
    return any(str(key) in (catalogs.get(loc) or {}) for loc in SUPPORTED_LOCALES)


class LocalizedText(str):
    """携带字典键与参数的兼容字符串。

    字符串本身固定为源语言中文渲染结果，保证旧代码/测试按中文直接比较或显示不回归；
    服务端、日志与 JSON 字段通过 ``localize_value()`` 按目标语言重新渲染。
    """

    def __new__(cls, code: str, params: dict[str, Any] | None = None):
        values = dict(params or {})
        obj = super().__new__(cls, render(code, values, SOURCE_LOCALE))
        obj.code = str(code)
        obj.params = values
        return obj

    def localized(self, locale: str | None = None) -> str:
        return render(self.code, self.params, locale)


class LocalizedError(RuntimeError):
    """带字典键的运行时异常；原始技术 detail 保存在 params 中不翻译。"""

    def __init__(self, code: str, params: dict[str, Any] | None = None):
        self.code = str(code)
        self.params = dict(params or {})
        super().__init__(LocalizedText(self.code, self.params))


def localize_value(value: Any, locale: str | None = None) -> Any:
    """递归把 LocalizedText 渲染为目标语言；普通值原样返回。"""
    target = locale if locale in SUPPORTED_LOCALES else get_locale()
    if isinstance(value, LocalizedText):
        return value.localized(target)
    if isinstance(value, dict):
        return {k: localize_value(v, target) for k, v in value.items()}
    if isinstance(value, list):
        return [localize_value(v, target) for v in value]
    if isinstance(value, tuple):
        return tuple(localize_value(v, target) for v in value)
    return value


def message_fields(code: str, params: dict[str, Any] | None = None,
                   locale: str | None = None) -> dict[str, Any]:
    """构造统一消息结构：message_code + params + 当前语言 message。"""
    values = dict(params or {})
    return {
        "message_code": str(code),
        "params": localize_value(values, locale),
        "message": render(code, values, locale),
    }


def log_event(logger: logging.Logger, level: str, code: str,
              params: dict[str, Any] | None = None, exc_info: bool = False):
    """结构化日志事件：按事件键与参数渲染当前语言，并保留原始堆栈与事件元数据。"""
    values = dict(params or {})
    text = render(code, values)
    level_no = getattr(logging, str(level or "info").upper(), logging.INFO)
    extra = {"event_code": str(code), "event_params": values}
    try:
        logger.log(level_no, text, exc_info=exc_info, extra=extra)
    except (AttributeError, TypeError):
        # 兼容只实现 info/warning 等方法的轻量 logger（测试替身）。
        method = getattr(logger, str(level or "info").lower(), None)
        if callable(method):
            method(text)
    return text


def t(key: str, **params: Any) -> str:
    """按当前语言渲染文案；缺键回退 en-US，再缺失返回键名并记一次警告。"""
    return render(key, params)

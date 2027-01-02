# -*- coding: utf-8 -*-
"""文案占位符与复数格式化。

- 占位符统一为 ``{name}``，只做单次替换；缺失参数保留占位符不抛异常。
- 复数规则：英文 ``1`` 选 ``#one``，其余选 ``#other``；中文固定 ``#other``。
- 不依赖任何第三方库，供桌面端、服务端与测试共用。
"""
from __future__ import annotations

import re
from typing import Any, Mapping

PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")

# 字典中允许存在的复数分类后缀
PLURAL_SUFFIXES = ("one", "other")


def extract_placeholders(template: str) -> set[str]:
    """提取模板中出现的所有占位符名称（去重）。"""
    return set(PLACEHOLDER_RE.findall(str(template or "")))


def is_plural_key(key: str) -> bool:
    return "#" in str(key)


def plural_category(locale: str, count: Any) -> str:
    """按语言与 count 选择复数分类。中文等非英文语言固定 other。"""
    lang = str(locale or "").split("-")[0].lower()
    if lang == "en":
        try:
            numeric = float(count)
        except (TypeError, ValueError):
            return "other"
        return "one" if numeric == 1 else "other"
    return "other"


def select_key(messages: Mapping[str, Any], key: str, params: Mapping[str, Any], locale: str) -> str | None:
    """在单份字典中选择实际命中的键，未命中返回 None。"""
    exact = str(key or "")
    if exact in messages:
        return exact
    if "count" not in params:
        return None
    if is_plural_key(exact):
        candidate = exact
    else:
        candidate = f"{exact}#{plural_category(locale, params.get('count'))}"
    if candidate in messages:
        return candidate
    # 英文缺 #one 等场景统一回退 #other；中文只提供 #other。
    base = exact.split("#", 1)[0]
    other = f"{base}#other"
    if other in messages:
        return other
    return None


def format_text(template: str, params: Mapping[str, Any] | None = None) -> str:
    """单次替换占位符；缺失参数保留 ``{name}`` 原样，不二次展开替换值。"""
    values = params or {}
    text = str(template or "")

    def repl(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in values:
            return match.group(0)
        return str(values[name])

    return PLACEHOLDER_RE.sub(repl, text)


def format_from(messages: Mapping[str, Any], key: str, params: Mapping[str, Any] | None, locale: str) -> str | None:
    """从单份字典渲染文案；未找到键返回 None。"""
    values = dict(params or {})
    selected = select_key(messages, key, values, locale)
    if selected is None:
        return None
    return format_text(messages[selected], values)


def format_message(messages: Mapping[str, Any], key: str, params: Mapping[str, Any] | None = None,
                   locale: str = "zh-CN") -> str | None:
    """带默认参数的格式化入口。"""
    return format_from(messages, key, params, locale)

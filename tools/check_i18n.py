#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""VOBE 多语言门禁：字典对齐、英文残留、静态兜底与源码中文逻辑扫描。

用法：
    python tools/check_i18n.py            # 人类可读报告，失败时退出码 1
    python tools/check_i18n.py --json     # 机器可读摘要

扫描范围：
- ``src/i18n/locales/zh-CN.json`` 与 ``en-US.json``：键集合、占位符、复数键、英文目录 CJK；
- ``src/**/*.py`` 与 ``app.py``：业务字符串中的中文（docstring 与 ``_BUILTIN_ZH`` 除外）；
- ``static/index.html``、``static/app.js``、``static/style.css``：I18N-FALLBACK 块之外不得残留中文。

白名单只允许两类：
1. ``src/i18n/__init__.py`` 的 ``_BUILTIN_ZH`` 内置最小兜底字典；
2. 行尾带 ``# i18n-allow: <原因>`` 的兼容字段（默认快捷键中文 label、驱动卸载旧字段）。
比较、成员判断与 ``str.replace`` 等逻辑耦合的中文字面量即使带 allow 注解也会失败。
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_ROOT = Path(__file__).resolve().parent.parent
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
FULLWIDTH_PUNCT_RE = re.compile(r"[\u3000-\u303f\uff00-\uffef]")
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")
ALLOWED_EN_CJK = {"top.lang.short.zh", "h5.lang.zh"}
PRAGMA_RE = re.compile(r"#\s*i18n-allow:\s*(\S.*)$")
JS_FALLBACK_RE = re.compile(r"/\* I18N-FALLBACK:START \*/.*?/\* I18N-FALLBACK:END \*/", re.S)
HTML_FALLBACK_RE = re.compile(r"<!-- I18N-FALLBACK:START.*?<!-- I18N-FALLBACK:END -->", re.S)
LOGIC_METHODS = {
    "replace", "startswith", "endswith", "find", "rfind", "index", "rindex",
    "count", "strip", "lstrip", "rstrip", "split", "rsplit", "partition", "rpartition",
}


@dataclass
class Report:
    root: Path
    errors: list[str] = field(default_factory=list)
    allowlisted: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)

    def error(self, message: str) -> None:
        self.errors.append(message)

    def ok(self) -> bool:
        return not self.errors


def _load_catalog(path: Path, report: Report) -> dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        report.error(f"catalog parse failed: {path}: {exc}")
        return {}
    if not isinstance(data, dict):
        report.error(f"catalog must be a flat object: {path}")
        return {}
    result: dict[str, str] = {}
    for key, value in data.items():
        if not isinstance(key, str) or not isinstance(value, str):
            report.error(f"catalog entry must be string: {path}: {key!r}")
            continue
        if not value.strip():
            report.error(f"catalog value is empty: {path}: {key}")
        result[key] = value
    return result


def _base_key(key: str) -> tuple[str, str]:
    for suffix in ("#one", "#other"):
        if key.endswith(suffix):
            return key[: -len(suffix)], suffix
    return key, ""


def _check_catalogs(root: Path, report: Report) -> tuple[dict[str, str], dict[str, str]]:
    locales = root / "src" / "i18n" / "locales"
    zh = _load_catalog(locales / "zh-CN.json", report)
    en = _load_catalog(locales / "en-US.json", report)
    report.stats["zh_keys"] = len(zh)
    report.stats["en_keys"] = len(en)

    zh_bases: dict[str, set[str]] = {}
    en_bases: dict[str, set[str]] = {}
    for key in zh:
        base, suffix = _base_key(key)
        zh_bases.setdefault(base, set()).add(suffix)
    for key in en:
        base, suffix = _base_key(key)
        en_bases.setdefault(base, set()).add(suffix)

    if set(zh_bases) != set(en_bases):
        only_zh = sorted(set(zh_bases) - set(en_bases))
        only_en = sorted(set(en_bases) - set(zh_bases))
        report.error(f"catalog key sets differ: only_zh={only_zh[:12]} only_en={only_en[:12]}")

    for base, suffixes in zh_bases.items():
        if "" in suffixes:
            if len(suffixes) > 1:
                report.error(f"mixed plural and plain keys in zh-CN: {base}")
        else:
            if "#other" not in suffixes:
                report.error(f"zh-CN plural key missing #other: {base}")
            if "#one" in suffixes:
                report.error(f"zh-CN must not define #one plural: {base}")
    for base, suffixes in en_bases.items():
        if "" in suffixes:
            if len(suffixes) > 1:
                report.error(f"mixed plural and plain keys in en-US: {base}")
        elif "#other" not in suffixes:
            report.error(f"en-US plural key missing #other: {base}")

    for base in sorted(set(zh_bases) & set(en_bases)):
        zh_suffixes = zh_bases[base]
        en_suffixes = en_bases[base]
        zh_key = base if "" in zh_suffixes else f"{base}#other"
        for suffix in sorted(en_suffixes):
            en_key = f"{base}{suffix}"
            zh_ref = zh.get(f"{base}#other" if suffix == "#one" else zh_key)
            if zh_ref is None:
                report.error(f"en-US key has no zh-CN template: {en_key}")
                continue
            en_value = en.get(en_key, "")
            if set(PLACEHOLDER_RE.findall(zh_ref)) != set(PLACEHOLDER_RE.findall(en_value)):
                report.error(
                    f"placeholder mismatch: {en_key}: zh={sorted(set(PLACEHOLDER_RE.findall(zh_ref)))} "
                    f"en={sorted(set(PLACEHOLDER_RE.findall(en_value)))}"
                )

    for key, value in en.items():
        if key in ALLOWED_EN_CJK:
            if not CJK_RE.search(value):
                report.error(f"allowed language-name key no longer contains CJK: {key}")
            continue
        if CJK_RE.search(value):
            report.error(f"en-US contains Chinese outside allowlist: {key}={value!r}")
        if FULLWIDTH_PUNCT_RE.search(value):
            report.error(f"en-US contains fullwidth punctuation: {key}={value!r}")
    return zh, en


def _python_files(root: Path) -> list[Path]:
    files = sorted((root / "src").rglob("*.py"))
    app = root / "app.py"
    if app.exists():
        files.append(app)
    return files


def _check_python(root: Path, report: Report) -> None:
    total_allow = 0
    for path in _python_files(root):
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError as exc:
            report.error(f"python parse failed: {path}: {exc}")
            continue
        lines = source.splitlines()
        rel = path.relative_to(root).as_posix()
        docstrings: set[int] = set()
        builtin_nodes: set[int] = set()
        parents: dict[int, ast.AST] = {}
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                parents[id(child)] = parent
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if (
                    node.body
                    and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)
                ):
                    docstrings.add(id(node.body[0].value))
            if isinstance(node, ast.Assign):
                targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
                if "_BUILTIN_ZH" in targets:
                    for child in ast.walk(node.value):
                        if isinstance(child, ast.Constant) and isinstance(child.value, str):
                            builtin_nodes.add(id(child))
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                if node.target.id == "_BUILTIN_ZH" and node.value is not None:
                    for child in ast.walk(node.value):
                        if isinstance(child, ast.Constant) and isinstance(child.value, str):
                            builtin_nodes.add(id(child))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                continue
            if id(node) in docstrings or not CJK_RE.search(node.value):
                continue
            if id(node) in builtin_nodes:
                total_allow += 1
                continue
            line_no = getattr(node, "lineno", 0)
            line = lines[line_no - 1] if 0 < line_no <= len(lines) else ""
            pragma = PRAGMA_RE.search(line)
            # 逻辑耦合检查：比较、成员判断、子串判断、replace 等不接受白名单豁免。
            parent = parents.get(id(node))
            logic_issue = isinstance(parent, ast.Compare)
            if isinstance(parent, ast.Call) and isinstance(parent.func, ast.Attribute):
                if parent.func.attr in LOGIC_METHODS:
                    logic_issue = True
            if logic_issue:
                report.error(
                    f"logic-coupled Chinese literal: {rel}:{line_no}: {node.value!r}"
                )
                continue
            if pragma:
                reason = pragma.group(1).strip()
                if not reason:
                    report.error(f"empty i18n-allow reason: {rel}:{line_no}")
                    continue
                total_allow += 1
                report.allowlisted.append(f"{rel}:{line_no} — {reason}")
                continue
            report.error(
                f"Chinese literal outside catalog/allowlist: {rel}:{line_no}: {node.value!r}"
            )
    report.stats["python_allowlisted"] = total_allow


def _check_static(root: Path, zh: dict[str, str], en: dict[str, str], report: Report) -> None:
    index = root / "static" / "index.html"
    app = root / "static" / "app.js"
    style = root / "static" / "style.css"

    html = index.read_text(encoding="utf-8")
    if "<!-- I18N-FALLBACK:START" not in html or "<!-- I18N-FALLBACK:END -->" not in html:
        report.error("index.html missing I18N-FALLBACK markers")
    html_outside = HTML_FALLBACK_RE.sub("", html)
    html_outside = re.sub(r"<!--.*?-->", "", html_outside, flags=re.S)
    html_outside = re.sub(r"<script\b.*?</script>", "", html_outside, flags=re.S | re.I)
    html_outside = re.sub(r"<style\b.*?</style>", "", html_outside, flags=re.S | re.I)
    html_outside = re.sub(r"/\*.*?\*/", "", html_outside, flags=re.S)
    for line_no, line in enumerate(html_outside.splitlines(), 1):
        if CJK_RE.search(line):
            report.error(f"index.html Chinese outside fallback block near line {line_no}: {line.strip()[:90]!r}")
    html_keys = set(re.findall(r'data-i18n="([^"]+)"', html))
    for spec in re.findall(r'data-i18n-attr="([^"]+)"', html):
        for pair in spec.split(","):
            if ":" not in pair:
                report.error(f"invalid data-i18n-attr entry: {pair!r}")
                continue
            html_keys.add(pair.split(":", 1)[1].strip())
    for key in sorted(html_keys):
        if key not in zh:
            report.error(f"index.html key missing in zh-CN: {key}")
        if key not in en:
            report.error(f"index.html key missing in en-US: {key}")
    report.stats["index_i18n_keys"] = len(html_keys)

    js = app.read_text(encoding="utf-8")
    fallback_match = JS_FALLBACK_RE.search(js)
    if not fallback_match:
        report.error("app.js missing I18N-FALLBACK block")
    else:
        payload = fallback_match.group(0).split("/* I18N-FALLBACK:START */", 1)[1]
        payload = payload.split("/* I18N-FALLBACK:END */", 1)[0]
        try:
            fallback_data = json.loads(payload)
        except Exception as exc:
            report.error(f"app.js I18N-FALLBACK JSON invalid: {exc}")
            fallback_data = {}
        zh_h5 = {k: v for k, v in zh.items() if k.startswith("h5.")}
        if isinstance(fallback_data, dict):
            if set(fallback_data) != set(zh_h5):
                report.error(
                    "app.js fallback keys differ from zh-CN h5 catalog: "
                    f"missing={sorted(set(zh_h5) - set(fallback_data))[:8]} "
                    f"extra={sorted(set(fallback_data) - set(zh_h5))[:8]}"
                )
            for key, value in fallback_data.items():
                if zh_h5.get(key) != value:
                    report.error(f"app.js fallback value differs from zh-CN: {key}")
        report.stats["app_fallback_keys"] = len(fallback_data) if isinstance(fallback_data, dict) else 0

    js_outside = JS_FALLBACK_RE.sub("", js)
    js_outside = re.sub(r"/\*.*?\*/", "", js_outside, flags=re.S)
    js_outside = re.sub(r"//[^\n]*", "", js_outside)
    for line_no, line in enumerate(js_outside.splitlines(), 1):
        if CJK_RE.search(line):
            report.error(f"app.js Chinese outside fallback block near stripped line {line_no}: {line.strip()[:90]!r}")
    js_keys = set(re.findall(r"['\"](h5\.[a-zA-Z0-9_#.]+)['\"]", js_outside))
    for key in sorted(js_keys):
        if key == "h5.audio.sent":
            continue
        if key not in zh:
            report.error(f"app.js key missing in zh-CN: {key}")
        if key not in en:
            report.error(f"app.js key missing in en-US: {key}")
    report.stats["app_literal_keys"] = len(js_keys)

    css = style.read_text(encoding="utf-8")
    css_outside = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for line_no, line in enumerate(css_outside.splitlines(), 1):
        if CJK_RE.search(line):
            report.error(f"style.css Chinese outside comments: line {line_no}: {line.strip()[:90]!r}")


def run_checks(root: Path = DEFAULT_ROOT) -> Report:
    root = root.resolve()
    report = Report(root=root)
    zh, en = _check_catalogs(root, report)
    _check_python(root, report)
    _check_static(root, zh, en, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="VOBE i18n 多语言门禁")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="仓库根目录")
    parser.add_argument("--json", action="store_true", help="输出 JSON 摘要")
    args = parser.parse_args(argv)
    report = run_checks(args.root)
    summary = {
        "ok": report.ok(),
        "root": str(report.root),
        "stats": report.stats,
        "allowlisted": report.allowlisted,
        "errors": report.errors,
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if report.ok() else 1
    print("VOBE i18n check")
    print(
        "  catalogs: zh-CN={zh_keys} keys, en-US={en_keys} keys".format(**report.stats)
    )
    print(
        "  static: index={index_i18n_keys} key refs, app.js={app_literal_keys} literal keys, "
        "fallback={app_fallback_keys} keys".format(**report.stats)
    )
    print(
        "  python: allowlisted {python_allowlisted} literals (built-in fallback + legacy compat)".format(
            **report.stats
        )
    )
    if report.allowlisted:
        for item in report.allowlisted:
            print(f"    allow: {item}")
    if report.errors:
        print(f"FAIL: {len(report.errors)} issue(s)")
        for item in report.errors:
            print(f"  - {item}")
        return 1
    print("OK: 0 residual Chinese/style/key issues")
    return 0


if __name__ == "__main__":
    sys.exit(main())

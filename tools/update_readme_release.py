# -*- coding: utf-8 -*-
"""同步更新 README.md 与 README.zh-CN.md 中的当前版本信息块（本地 release.ps1 与 CI 共用）。

用法：python tools/update_readme_release.py 1.5.0 [--date YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS: tuple[tuple[Path, str], ...] = (
    (ROOT / "README.md", "en-US"),
    (ROOT / "README.zh-CN.md", "zh-CN"),
)
LABELS: dict[str, str] = {
    "en-US": "**Current version:**",
    "zh-CN": "**当前版本：**",
}
START = "<!-- RELEASE_INFO:START -->"
END = "<!-- RELEASE_INFO:END -->"
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
BLOCK = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)


def build_block(version: str, date: str, locale: str = "zh-CN") -> str:
    label = LABELS.get(locale)
    if label is None:
        raise ValueError(f"不支持的语言：{locale}")
    tag = f"v{version}"
    return (
        f"{START}\n"
        f"{label} [{tag}](https://github.com/btbj/Vobe/releases/tag/{tag}) · {date}\n"
        f"{END}"
    )


def update_content(text: str, version: str, date: str, locale: str = "zh-CN") -> str:
    if not SEMVER.match(version):
        raise ValueError(f"版本号格式非法：{version}（需为 x.y.z）")
    if not DATE.match(date):
        raise ValueError(f"日期格式非法：{date}（需为 YYYY-MM-DD）")
    if text.count(START) != 1 or text.count(END) != 1:
        raise ValueError("README 文件必须各包含一个 RELEASE_INFO 起止标记")
    new_text, count = BLOCK.subn(build_block(version, date, locale), text, count=1)
    if count != 1:
        raise ValueError("README 文件中的 RELEASE_INFO 标记顺序异常")
    return new_text


def update_readme(path: Path, version: str, date: str, locale: str = "zh-CN") -> bool:
    old_text = path.read_text(encoding="utf-8")
    new_text = update_content(old_text, version, date, locale)
    if new_text == old_text:
        return False
    path.write_text(new_text, encoding="utf-8", newline="\n")
    return True


def update_all(
    version: str,
    date: str,
    targets: tuple[tuple[Path, str], ...] | None = None,
) -> list[tuple[Path, bool]]:
    """更新所有 README 目标，返回 [(path, changed), ...]。"""
    selected = TARGETS if targets is None else targets
    results: list[tuple[Path, bool]] = []
    for path, locale in selected:
        changed = update_readme(path, version, date, locale)
        results.append((path, changed))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="更新多语言 README 当前版本信息块")
    parser.add_argument("version", help="版本号 x.y.z")
    parser.add_argument("--date", default="", help="发布日期 YYYY-MM-DD，默认 UTC 当天")
    args = parser.parse_args(argv)
    date = args.date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    version = args.version.strip()
    try:
        results = update_all(version, date)
    except (OSError, ValueError) as exc:
        print(f"更新 README 失败：{exc}", file=sys.stderr)
        return 1
    for path, changed in results:
        suffix = "已更新" if changed else "无变化"
        print(f"{path.name} ({suffix}) -> v{version} · {date}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

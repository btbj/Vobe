# -*- coding: utf-8 -*-
"""把新版本号写入 src/version.py（跨平台，CI 与本地发布脚本共用）。

用法：python tools/set_version.py 1.5.0
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "src" / "version.py"
PATTERN = re.compile(r'APP_VERSION\s*=\s*"[^"]*"')
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def main() -> int:
    if len(sys.argv) != 2 or not SEMVER.match(sys.argv[1]):
        print("用法: python tools/set_version.py <x.y.z>")
        return 2
    version = sys.argv[1]
    text = TARGET.read_text(encoding="utf-8")
    new_text, count = PATTERN.subn(f'APP_VERSION = "{version}"', text, count=1)
    if count != 1:
        print("未在 src/version.py 找到 APP_VERSION")
        return 1
    TARGET.write_text(new_text, encoding="utf-8", newline="\n")
    print(f"src/version.py -> {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

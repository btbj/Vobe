# -*- coding: utf-8 -*-
"""依赖安装辅助脚本：避免 WindowsApps Python 占位程序导致 pip 静默退出。"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REQUIREMENTS = ROOT / "requirements.txt"


def main() -> int:
    print(f"Python: {sys.executable}")
    print(f"版本: {sys.version.split()[0]}")
    if sys.version_info[:2] < (3, 10):
        print("错误: 需要 Python 3.10 或更高版本。")
        return 1

    cmd = [sys.executable, "-m", "pip", "install", "-r", str(REQUIREMENTS)]
    print("执行:", " ".join(cmd))
    result = subprocess.run(cmd, check=False)
    if result.returncode != 0:
        print(f"\n依赖安装失败，退出码: {result.returncode}")
        return result.returncode

    try:
        import aiohttp, qrcode, PIL  # noqa: F401
        import tkinter  # noqa: F401
    except ImportError as exc:
        print(f"依赖导入校验失败: {exc}")
        return 1

    print("依赖安装与导入校验通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

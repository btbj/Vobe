# -*- coding: utf-8 -*-
"""VOBE PyInstaller 打包入口：启动原生看板桌面程序。"""
from __future__ import annotations

from src.dashboard import run_dashboard


if __name__ == "__main__":
    run_dashboard()

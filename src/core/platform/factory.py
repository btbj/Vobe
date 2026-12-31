# -*- coding: utf-8 -*-
"""平台后端选择工厂。"""
from __future__ import annotations

import sys

from .base import PlatformBackend
from .unsupported import UnsupportedPlatformBackend


def create_backend() -> PlatformBackend:
    if sys.platform.startswith("win"):
        from .windows import WindowsBackend

        return WindowsBackend()
    return UnsupportedPlatformBackend(sys.platform)

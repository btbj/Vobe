# -*- coding: utf-8 -*-
"""VOBE 版本号单一来源。

发布流水线（.github/workflows/release.yml 的 prepare job）与本地 release.ps1
都会在打包前改写本文件；看板标题栏、/api/status 的 version 字段均读取这里。
格式：主版本.次版本.修订号（不带 v 前缀，tag 为 v<APP_VERSION>）。
"""
from __future__ import annotations

APP_VERSION = "1.4.2"

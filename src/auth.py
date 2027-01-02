# -*- coding: utf-8 -*-
"""连接配对鉴权。"""
from __future__ import annotations

import hmac
import secrets

from . import i18n


class AuthSession:
    """单条 WebSocket 连接的鉴权状态。"""

    def __init__(self, pair_code: str):
        self._pair_code = str(pair_code)
        self.authenticated = False
        self.token = ""

    def authenticate(self, code: str, expected_code: str | None = None) -> bool:
        """校验配对码；传入 expected_code 时按服务端当前值实时比对，支持热更新。"""
        expected = self._pair_code if expected_code is None else str(expected_code)
        ok = hmac.compare_digest(str(code or ""), expected)
        if ok:
            self.authenticated = True
            self.token = secrets.token_hex(16)
        return ok

    def require_auth(self) -> None:
        if not self.authenticated:
            raise PermissionError(i18n.LocalizedText("err.not_authenticated"))

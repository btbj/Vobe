# -*- coding: utf-8 -*-
"""连接配对鉴权。"""
from __future__ import annotations

import hmac
import secrets


class AuthSession:
    """单条 WebSocket 连接的鉴权状态。"""

    def __init__(self, pair_code: str):
        self._pair_code = str(pair_code)
        self.authenticated = False
        self.token = ""

    def authenticate(self, code: str) -> bool:
        ok = hmac.compare_digest(str(code or ""), self._pair_code)
        if ok:
            self.authenticated = True
            self.token = secrets.token_hex(16)
        return ok

    def require_auth(self) -> None:
        if not self.authenticated:
            raise PermissionError("未通过配对鉴权")

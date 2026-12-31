# -*- coding: utf-8 -*-
"""VOBE 单实例锁（跨平台）。

- Windows：命名互斥体 `VOBE_SingleInstance_Mutex` + 命名事件
  `VOBE_ShowWindow_Event`，ctypes 调 kernel32，无第三方依赖。
- macOS / Linux（POSIX）：临时目录下的 flock 文件锁 + 唤醒请求文件，
  第二实例写入请求文件后退出，首实例轮询到后把主窗口调到前台。
- 首实例持有锁句柄（模块级全局），进程退出时由系统自动释放。
参考 VibeMic 的同名模块实现。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

_MUTEX_NAME = "VOBE_SingleInstance_Mutex"
_SHOW_EVENT_NAME = "VOBE_ShowWindow_Event"
_ERROR_ALREADY_EXISTS = 183
EVENT_MODIFY_STATE = 0x0002
WAIT_OBJECT_0 = 0x00000000

_IS_WINDOWS = sys.platform == "win32"
_IS_POSIX = os.name == "posix"

if _IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.windll.kernel32
    _kernel32.CreateMutexW.restype = wintypes.HANDLE
    _kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    _kernel32.CreateEventW.restype = wintypes.HANDLE
    _kernel32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    _kernel32.OpenEventW.restype = wintypes.HANDLE
    _kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    _kernel32.SetEvent.argtypes = [wintypes.HANDLE]
    _kernel32.ResetEvent.argtypes = [wintypes.HANDLE]
    _kernel32.WaitForSingleObject.restype = wintypes.DWORD
    _kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
else:  # pragma: no cover - 非 Windows 平台走 POSIX 文件锁或占位
    _kernel32 = None

if _IS_POSIX:
    import fcntl

    _LOCK_PATH = Path(tempfile.gettempdir()) / "vobe_single_instance.lock"
    _SHOW_REQUEST_PATH = Path(tempfile.gettempdir()) / "vobe_show_request"
else:
    _LOCK_PATH = None
    _SHOW_REQUEST_PATH = None

# 句柄/文件对象必须留在模块级：被垃圾回收关闭会导致互斥体提前释放、锁失效。
_lock_handle = None
_show_event = None


def acquire():
    """尝试获取单实例锁。成功返回句柄/文件对象；已被占用返回 None。"""
    global _lock_handle
    if _IS_WINDOWS:
        handle = _kernel32.CreateMutexW(None, False, _MUTEX_NAME)
        if not handle:
            return None
        if _kernel32.GetLastError() == _ERROR_ALREADY_EXISTS:
            _kernel32.CloseHandle(handle)
            return None
        _lock_handle = handle
        return _lock_handle
    if _IS_POSIX:
        try:
            fh = open(_LOCK_PATH, "a+")
        except OSError:
            return 1  # 无法创建锁文件时不阻止启动
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return None
        try:
            fh.seek(0)
            fh.truncate()
            fh.write(str(os.getpid()))
            fh.flush()
        except OSError:
            pass
        _lock_handle = fh
        return _lock_handle
    return 1  # 未知平台：不阻止启动


def create_show_event():
    """首实例创建“调出主窗口”信号通道并返回句柄。"""
    global _show_event
    if _IS_WINDOWS:
        _show_event = _kernel32.CreateEventW(None, True, False, _SHOW_EVENT_NAME)
        return _show_event
    if _IS_POSIX:
        try:
            _SHOW_REQUEST_PATH.unlink(missing_ok=True)
        except OSError:
            pass
        _show_event = _SHOW_REQUEST_PATH
        return _show_event
    return None


def wait_show_event(handle, timeout_ms: int = 200) -> bool:
    """等待调出信号；返回 True 表示收到信号。timeout_ms=0 为非阻塞查询。"""
    if handle is None:
        return False
    if _IS_WINDOWS:
        return _kernel32.WaitForSingleObject(handle, timeout_ms) == WAIT_OBJECT_0
    if _IS_POSIX:
        path = Path(handle)
        if path.exists():
            return True
        deadline = time.monotonic() + max(0, timeout_ms) / 1000.0
        while timeout_ms > 0 and time.monotonic() < deadline:
            time.sleep(0.02)
            if path.exists():
                return True
        return False
    return False


def signal_show_window() -> bool:
    """第二实例通知首实例调出主窗口；成功返回 True。"""
    if _IS_WINDOWS:
        handle = _kernel32.OpenEventW(EVENT_MODIFY_STATE, False, _SHOW_EVENT_NAME)
        if not handle:
            return False
        try:
            return bool(_kernel32.SetEvent(handle))
        finally:
            _kernel32.CloseHandle(handle)
    if _IS_POSIX:
        try:
            _SHOW_REQUEST_PATH.write_text(str(time.time()), encoding="utf-8")
            return True
        except OSError:
            return False
    return False


def reset_show_event(handle) -> None:
    """清除已置位的调出信号。"""
    if handle is None:
        return
    if _IS_WINDOWS:
        _kernel32.ResetEvent(handle)
    elif _IS_POSIX:
        try:
            Path(handle).unlink(missing_ok=True)
        except OSError:
            pass

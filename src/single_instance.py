# -*- coding: utf-8 -*-
"""VOBE 单实例锁：Windows 命名互斥体保证同一时刻只运行一个看板/服务进程。

- 首实例持有互斥体并创建一个命名事件，用于接收“调出主界面”的信号；
- 第二实例发现互斥体已被占用时，不弹窗、不驻留，只打开同名事件置位，
  通知首实例把主窗口显示到前台，随后自身退出。
参考 VibeMic 的同名模块实现（ctypes 调 kernel32，无第三方依赖）。
"""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

_MUTEX_NAME = "VOBE_SingleInstance_Mutex"
_SHOW_EVENT_NAME = "VOBE_ShowWindow_Event"
_ERROR_ALREADY_EXISTS = 183
EVENT_MODIFY_STATE = 0x0002
WAIT_OBJECT_0 = 0x00000000

_IS_WINDOWS = sys.platform == "win32"
if _IS_WINDOWS:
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
else:  # pragma: no cover - 非 Windows 平台仅保留占位，便于后续扩展
    _kernel32 = None

# 句柄必须留在模块级，被垃圾回收关闭会导致互斥体提前释放、锁失效。
_lock_handle = None
_show_event = None


def acquire():
    """尝试获取单实例互斥体。成功返回句柄；已被占用返回 None。"""
    global _lock_handle
    if not _IS_WINDOWS:
        return None
    handle = _kernel32.CreateMutexW(None, False, _MUTEX_NAME)
    if not handle:
        return None
    if _kernel32.GetLastError() == _ERROR_ALREADY_EXISTS:
        _kernel32.CloseHandle(handle)
        return None
    _lock_handle = handle
    return _lock_handle


def create_show_event():
    """首实例创建“调出主窗口”命名事件，返回句柄（模块级持有）。"""
    global _show_event
    if not _IS_WINDOWS:
        return None
    _show_event = _kernel32.CreateEventW(None, True, False, _SHOW_EVENT_NAME)
    return _show_event


def wait_show_event(handle, timeout_ms: int = 200) -> bool:
    """等待事件；返回 True 表示收到调出信号。timeout_ms=0 为非阻塞查询。"""
    if handle is None or not _IS_WINDOWS:
        return False
    return _kernel32.WaitForSingleObject(handle, timeout_ms) == WAIT_OBJECT_0


def signal_show_window() -> bool:
    """第二实例通知首实例调出主窗口；成功返回 True。"""
    if not _IS_WINDOWS:
        return False
    handle = _kernel32.OpenEventW(EVENT_MODIFY_STATE, False, _SHOW_EVENT_NAME)
    if not handle:
        return False
    try:
        return bool(_kernel32.SetEvent(handle))
    finally:
        _kernel32.CloseHandle(handle)


def reset_show_event(handle) -> None:
    """手动重置事件，清除已置位状态。"""
    if handle is not None and _IS_WINDOWS:
        _kernel32.ResetEvent(handle)

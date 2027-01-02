# -*- coding: utf-8 -*-
"""Windows 默认麦克风切换/恢复（纯 ctypes + COM，无第三方依赖）。

用途：手机配对成功后，把系统默认麦克风切到虚拟声卡录音端（如 CABLE Output），
让语音输入法默认从虚拟声卡取音；手机断开后自动切回连接前的默认麦克风。

实现沿用 VibeMic 已验证的 Core Audio 调用链路：
- IMMDeviceEnumerator 枚举活跃捕获端点、读取当前默认捕获端点；
- IPolicyConfig::SetDefaultEndpoint 按三个 role 设置默认端点。
所有动作均带兜底：找不到设备或切换失败只返回状态文案，不打断连接。
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from ... import i18n

CLSID_MMDeviceEnumerator = "BCDE0395-E52F-467C-8E3D-C4579291692E"
IID_IMMDeviceEnumerator = "A95664D2-9614-4F35-A746-DE8DB63617E6"
CLSID_PolicyConfig = "870AF99C-171D-4F9E-AF0D-E63DF40C2BC9"
IID_IPolicyConfig = "F8679F50-850A-41CF-9C72-430F290290C8"
PKEY_FRIENDLY = ("a45c254e-df1c-4efd-8020-67d146a850e0", 2)

eCapture = 1
eConsole = 0
eMultimedia = 1
eCommunications = 2
ROLES = (eConsole, eMultimedia, eCommunications)
DEVICE_STATE_ACTIVE = 1
VT_LPWSTR = 31

ole32 = ctypes.WinDLL("ole32")


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _guid(s: str) -> _GUID:
    p = s.strip("{}").split("-")
    d4 = bytes.fromhex(p[3] + p[4])
    return _GUID(int(p[0], 16), int(p[1], 16), int(p[2], 16), (ctypes.c_ubyte * 8)(*d4))


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [
        ("vt", ctypes.c_ushort),
        ("r1", ctypes.c_ushort),
        ("r2", ctypes.c_ushort),
        ("r3", ctypes.c_ushort),
        ("p", ctypes.c_void_p),
    ]


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", wintypes.DWORD)]


def _addr(obj):
    return obj.value if isinstance(obj, ctypes.c_void_p) else obj


def _vtable(obj):
    return ctypes.cast(
        ctypes.cast(_addr(obj), ctypes.POINTER(ctypes.c_void_p)).contents.value,
        ctypes.POINTER(ctypes.c_void_p),
    )


def _call(obj, index, restype, argtypes, *args):
    fn = ctypes.cast(_vtable(obj)[index], ctypes.CFUNCTYPE(restype, ctypes.c_void_p, *argtypes))
    return fn(_addr(obj), *args)


def _dev_id(dev) -> str:
    pid = ctypes.c_wchar_p()
    _call(dev, 5, ctypes.HRESULT, [ctypes.POINTER(ctypes.c_wchar_p)], ctypes.byref(pid))
    return pid.value or ""


def _dev_name(dev) -> str:
    store = ctypes.c_void_p()
    hr = _call(dev, 4, ctypes.HRESULT, [wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)],
               0, ctypes.byref(store))
    if hr != 0 or not store:
        return "?"
    key = _PROPERTYKEY(_guid(PKEY_FRIENDLY[0]), PKEY_FRIENDLY[1])
    pv = _PROPVARIANT()
    _call(store, 5, ctypes.HRESULT, [_PROPERTYKEY, ctypes.POINTER(_PROPVARIANT)],
          key, ctypes.byref(pv))
    if pv.vt == VT_LPWSTR and pv.p:
        return ctypes.cast(pv.p, ctypes.c_wchar_p).value or "?"
    return "?"


class DefaultAudioInput:
    """管理默认麦克风在虚拟声卡与原设备之间的切换与恢复。"""

    def __init__(self, logger, input_keyword: str = "CABLE Output"):
        self._logger = logger
        self._keyword = (input_keyword or "").strip().lower()
        self._saved_id: str | None = None
        self._saved_name: str | None = None
        self._switched = False
        self._status = i18n.LocalizedText("msg.di.untouched")

    @property
    def switched(self) -> bool:
        return self._switched

    @property
    def status(self) -> str:
        return self._status

    def set_input_keyword(self, input_keyword: str) -> None:
        """更新匹配虚拟录音端的关键字；状态查询用空关键字创建的实例也可复用。"""
        keyword = (input_keyword or "").strip().lower()
        if keyword:
            self._keyword = keyword

    # ---- 内部 COM 枚举 ----
    def _enumerator(self):
        enum = ctypes.c_void_p()
        hr = ole32.CoCreateInstance(
            _guid(CLSID_MMDeviceEnumerator), None, 1,
            _guid(IID_IMMDeviceEnumerator), ctypes.byref(enum),
        )
        if hr != 0:
            raise OSError(f"CoCreateEnumerator hr={hr}")
        return enum

    def _enumerate(self, enum):
        coll = ctypes.c_void_p()
        _call(enum, 3, ctypes.HRESULT,
              [wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)],
              eCapture, DEVICE_STATE_ACTIVE, ctypes.byref(coll))
        count = wintypes.DWORD()
        _call(coll, 3, ctypes.HRESULT, [ctypes.POINTER(wintypes.DWORD)], ctypes.byref(count))
        devices = []
        for i in range(count.value):
            dev = ctypes.c_void_p()
            _call(coll, 4, ctypes.HRESULT, [wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)],
                  i, ctypes.byref(dev))
            devices.append((_dev_id(dev), _dev_name(dev)))
        return devices

    def _default(self, enum):
        dev = ctypes.c_void_p()
        hr = _call(enum, 4, ctypes.HRESULT,
                   [wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)],
                   eCapture, eConsole, ctypes.byref(dev))
        if hr != 0 or not dev:
            return "", ""
        return _dev_id(dev), _dev_name(dev)

    def _policy(self):
        p = ctypes.c_void_p()
        hr = ole32.CoCreateInstance(_guid(CLSID_PolicyConfig), None, 1,
                                    _guid(IID_IPolicyConfig), ctypes.byref(p))
        if hr != 0:
            raise OSError(f"CoCreatePolicyConfig hr={hr}")
        return p

    def _set_default(self, policy, device_id: str) -> None:
        # IPolicyConfig::SetDefaultEndpoint，vtable index 13，逐 role 写入。
        fn = ctypes.cast(
            _vtable(policy)[13],
            ctypes.CFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, ctypes.c_wchar_p, wintypes.DWORD),
        )
        for role in ROLES:
            hr = fn(_addr(policy), device_id, role)
            if hr != 0:
                raise OSError(f"SetDefaultEndpoint role={role} hr={hr}")

    # ---- 对外接口 ----
    def list_capture_devices(self) -> list[str]:
        """返回当前活跃的录音端点友好名，供状态接口排查。"""
        try:
            ole32.CoInitializeEx(None, 0x2)
            return [name for _, name in self._enumerate(self._enumerator())]
        except Exception:
            return []

    def current_default_device(self) -> str:
        """返回系统当前默认录音端友好名；失败时返回空串。"""
        try:
            ole32.CoInitializeEx(None, 0x2)
            _, name = self._default(self._enumerator())
            return name
        except Exception:
            return ""

    def switch_to_virtual(self) -> tuple[bool, str]:
        """记录当前默认麦克风并切到虚拟声卡录音端。返回 (是否成功, 状态文案)。"""
        if self._switched:
            return True, self._status
        if not self._keyword:
            self._status = i18n.LocalizedText("msg.di.no_virtual_keyword")
            return False, self._status
        try:
            ole32.CoInitializeEx(None, 0x2)
            enum = self._enumerator()
            default_id, default_name = self._default(enum)
            devices = self._enumerate(enum)
            virtual = next((d for d in devices if self._keyword in d[1].lower()), None)
            if virtual is None:
                preview = ", ".join(name for _, name in devices[:5]) or "-"
                self._status = i18n.LocalizedText(
                    "msg.di.not_found", {"keyword": self._keyword, "preview": preview}
                )
                i18n.log_event(
                    self._logger, "warning", "log.mic.not_found",
                    {"keyword": self._keyword},
                )
                return False, self._status

            if default_id == virtual[0]:
                # 当前默认已是虚拟声卡：未改动系统设置，无需记录原设备，断开时也不应“恢复”。
                self._switched = False
                self._status = i18n.LocalizedText("msg.di.already", {"device": virtual[1]})
                i18n.log_event(
                    self._logger, "info", "log.mic.already_virtual",
                    {"device": virtual[1]},
                )
                return True, self._status

            self._saved_id, self._saved_name = default_id, default_name
            policy = self._policy()
            self._set_default(policy, virtual[0])
            chk_id, _ = self._default(enum)
            if chk_id != virtual[0]:
                raise OSError("switch verification failed")
            self._switched = True
            self._status = i18n.LocalizedText("msg.di.switched", {"device": virtual[1]})
            i18n.log_event(
                self._logger, "info", "log.mic.switched",
                {"previous": default_name or "-", "device": virtual[1]},
            )
            return True, self._status
        except Exception as exc:
            i18n.log_event(
                self._logger, "error", "log.mic.switch_failed",
                {"detail": str(exc)}, exc_info=True,
            )
            self._status = i18n.LocalizedText("msg.di.switch_failed", {"detail": str(exc)})
            return False, self._status

    def restore(self) -> tuple[bool, str]:
        """切回连接前记录的默认麦克风。未发生过切换时保持现状。"""
        if not self._switched:
            self._status = i18n.LocalizedText("msg.di.untouched")
            return True, self._status
        if not self._saved_id:
            self._switched = False
            self._status = i18n.LocalizedText("msg.di.no_saved")
            return False, self._status
        try:
            ole32.CoInitializeEx(None, 0x2)
            policy = self._policy()
            self._set_default(policy, self._saved_id)
            self._switched = False
            restored = self._saved_name or self._saved_id
            self._status = i18n.LocalizedText("msg.di.restored", {"device": restored})
            i18n.log_event(self._logger, "info", "log.mic.restored", {"device": restored})
            return True, self._status
        except Exception as exc:
            i18n.log_event(
                self._logger, "error", "log.mic.restore_failed",
                {"detail": str(exc)}, exc_info=True,
            )
            self._status = i18n.LocalizedText("msg.di.restore_failed", {"detail": str(exc)})
            return False, self._status

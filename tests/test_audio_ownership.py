# -*- coding: utf-8 -*-
"""多连接语音会话归属、配对码轮换与音频状态同步测试。"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import unittest

from src import auth, i18n, server


class FakeWs:
    def __init__(self, name: str):
        self.name = name
        self.closed = False
        self.sent: list[dict] = []
        self.close_calls: list[tuple[int, bytes]] = []

    async def send_str(self, data: str) -> None:
        self.sent.append(json.loads(data))

    async def close(self, code: int = 1000, message: bytes = b"") -> None:
        self.closed = True
        self.close_calls.append((code, message))

    def last(self, mtype: str) -> dict:
        for item in reversed(self.sent):
            if item.get("type") == mtype:
                return item
        raise AssertionError(f"{self.name} 未收到 {mtype}: {self.sent}")


class FakeAudio:
    def __init__(self):
        self.start_count = 0
        self.stop_count = 0
        self.fed: list[bytes] = []

    def start(self):
        self.start_count += 1

    def stop(self):
        self.stop_count += 1

    def feed(self, data: bytes):
        self.fed.append(data)


class FakeRt:
    def __init__(self):
        self.start_count = 0
        self.stop_count = 0
        self.finish_count = 0
        self.finish_result = True
        self.finish_gate: threading.Event | None = None
        self.finish_started = threading.Event()
        self.events: list[str] = []
        self.session_id = 0

    def start(self):
        self.start_count += 1

    def stop(self):
        self.stop_count += 1
        self.events.append("rt_stop")

    def finish(self, timeout: float = 1.5):
        self.finish_count += 1
        self.finish_started.set()
        if self.finish_gate is not None:
            self.finish_gate.wait(timeout=2.0)
        self.events.append("rt_finish")
        if not self.finish_result:
            self.stop()
        return self.finish_result


class FakeBackend:
    def __init__(self):
        self.held: list[str] = []
        self.released: list[str] = []
        self.pressed: list[str] = []
        self.events: list[str] = []

    def hold_combo(self, combo: str):
        self.held.append(combo)

    def release_combo(self, combo: str):
        self.released.append(combo)
        self.events.append(f"release_combo:{combo}")

    def press_combo(self, combo: str):
        self.pressed.append(combo)


def make_server(rotate_codes: list[str] | None = None) -> server.VobeServer:
    s = server.VobeServer.__new__(server.VobeServer)
    s.cfg = {
        "pair_code": "111111",
        "host": "127.0.0.1",
        "port": 8080,
        "security": {"rotate_pair_code_after_pairing": True},
        "audio": {"save_enabled": False},
        "ime": {"voice_trigger": "custom", "voice_hotkey": "ctrl+win", "voice_mode": "hold"},
        "mouse": {},
        "web": {},
    }
    s.logger = logging.getLogger("vobe-test-ownership")
    s._clients = {}
    s._ws_conns = {}
    s.audio = FakeAudio()
    s.rt_output = FakeRt()
    s.backend = FakeBackend()
    s._ime_owner = None
    s._ime_held = False
    s._ime_active_hotkey = ""
    s._audio_owner = None
    s._audio_owner_peer = ""
    s._audio_recording_id = 0
    s._audio_started_at = None
    s._default_input_enabled = False
    s._default_input_switched = False
    s._default_input_message = ""
    s._last_instruction = ""
    s._last_instruction_time = ""
    codes = rotate_codes or ["222222", "333333"]

    def fake_rotate() -> str:
        new_code = codes.pop(0) if codes else "999999"
        s.cfg["pair_code"] = new_code
        return new_code

    s._rotate_pair_code_after_pairing = fake_rotate  # type: ignore[method-assign]
    return s


def add_conn(s: server.VobeServer, name: str, authed: bool = True) -> tuple[FakeWs, int]:
    ws = FakeWs(name)
    key = id(ws)
    s._ws_conns[key] = ws
    s._clients[key] = {"peer": name, "since": "", "authed": authed}
    return ws, key


def authed_session(s: server.VobeServer) -> auth.AuthSession:
    session = auth.AuthSession(s.cfg["pair_code"])
    assert session.authenticate(s.cfg["pair_code"], s.cfg["pair_code"])
    return session


async def send(s: server.VobeServer, ws: FakeWs, key: int, session: auth.AuthSession, payload: dict):
    await s._handle_text(ws, session, json.dumps(payload), key)


class AudioOwnershipTests(unittest.IsolatedAsyncioTestCase):
    async def test_non_owner_disconnect_and_requests_do_not_interrupt_recording(self):
        s = make_server()
        owner_ws, owner_key = add_conn(s, "owner")
        other_ws, other_key = add_conn(s, "other")
        owner_session = authed_session(s)
        other_session = authed_session(s)

        await send(s, owner_ws, owner_key, owner_session, {"type": "audio_start"})
        self.assertEqual(s._audio_owner, owner_key)
        self.assertEqual(s._audio_recording_id, 1)
        self.assertEqual(s.audio.start_count, 1)
        self.assertEqual(s.rt_output.start_count, 1)
        started = owner_ws.last("audio_started")
        self.assertEqual(started["recording_id"], 1)
        self.assertTrue(started["active"])
        state = other_ws.last("audio_state")
        self.assertTrue(state["active"])
        self.assertFalse(state["owner"])

        # 另一连接断开：不得停止当前持有者的录音
        self.assertFalse(
            await s._cleanup_connection_state(other_key, "disconnected")
        )
        self.assertEqual(s._audio_owner, owner_key)
        self.assertEqual(s.audio.stop_count, 0)
        self.assertEqual(s.rt_output.stop_count, 0)
        self.assertEqual(s.rt_output.finish_count, 0)
        state = s._audio_uplink_state(viewer_key=owner_key)
        self.assertTrue(state["active"])
        self.assertEqual(state["recording_id"], 1)
        self.assertTrue(state["owner"])

        # 非持有者发送结束/开始/热键释放：均被拒绝且不影响持有者
        await send(s, other_ws, other_key, other_session, {"type": "audio_end", "recording_id": 1})
        err = other_ws.last("error")
        self.assertEqual(err["code"], "audio_not_owner")
        self.assertEqual(s._audio_owner, owner_key)

        await send(s, other_ws, other_key, other_session, {"type": "audio_start"})
        err = other_ws.last("error")
        self.assertEqual(err["code"], "audio_busy")
        self.assertEqual(s._audio_owner, owner_key)
        self.assertEqual(s.audio.start_count, 1)

        await send(s, other_ws, other_key, other_session, {"type": "ime_voice_end"})
        err = other_ws.last("error")
        self.assertEqual(err["code"], "voice_not_owner")

        # 持有者仍可正常结束
        await send(s, owner_ws, owner_key, owner_session, {"type": "audio_end", "recording_id": 1})
        ended = owner_ws.last("audio_ended")
        self.assertEqual(ended["recording_id"], 1)
        self.assertFalse(ended["active"])
        self.assertIsNone(s._audio_owner)
        self.assertEqual(s.audio.stop_count, 1)
        # 正常结束走收尾 drain，而不是强制 stop
        self.assertEqual(s.rt_output.finish_count, 1)
        self.assertEqual(s.rt_output.stop_count, 0)

    async def test_owner_disconnect_releases_held_hotkey_and_audio_resources(self):
        s = make_server()
        owner_ws, owner_key = add_conn(s, "owner")
        owner_session = authed_session(s)

        await send(s, owner_ws, owner_key, owner_session, {"type": "ime_voice_start", "label": "语音热键"})
        self.assertEqual(s._ime_owner, owner_key)
        self.assertEqual(s.backend.held, ["ctrl+win"])
        self.assertTrue(s._ime_held)

        await send(s, owner_ws, owner_key, owner_session, {"type": "audio_start"})
        self.assertEqual(s._audio_owner, owner_key)

        # 持有者意外断线：清理录音资源并释放按住的热键
        self.assertTrue(
            await s._cleanup_connection_state(owner_key, "disconnected")
        )
        self.assertIsNone(s._audio_owner)
        self.assertIsNone(s._ime_owner)
        self.assertFalse(s._ime_held)
        self.assertEqual(s.backend.released, ["ctrl+win"])
        self.assertEqual(s.audio.stop_count, 1)
        self.assertEqual(s.rt_output.finish_count, 1)
        self.assertEqual(s.rt_output.stop_count, 0)
        state = s._audio_uplink_state(viewer_key=owner_key)
        self.assertFalse(state["active"])
        self.assertEqual(state["recording_id"], 0)
        self.assertFalse(state["owner"])

    async def test_audio_end_rejects_stale_recording_id(self):
        s = make_server()
        ws, key = add_conn(s, "owner")
        session = authed_session(s)
        await send(s, ws, key, session, {"type": "audio_start"})
        rid = ws.last("audio_started")["recording_id"]

        await send(s, ws, key, session, {"type": "audio_end", "recording_id": rid + 99})
        err = ws.last("error")
        self.assertEqual(err["code"], "audio_stale")
        self.assertEqual(s._audio_owner, key)
        self.assertEqual(s.audio.stop_count, 0)
        self.assertEqual(s.rt_output.finish_count, 0)

        await send(s, ws, key, session, {"type": "audio_end", "recording_id": rid})
        self.assertIsNone(s._audio_owner)
        self.assertEqual(s.audio.stop_count, 1)
        self.assertEqual(s.rt_output.finish_count, 1)

    async def test_new_pairing_rotates_code_and_evicts_old_owner(self):
        s = make_server(["222222", "333333"])
        old_ws, old_key = add_conn(s, "old", authed=True)
        old_session = authed_session(s)
        await send(s, old_ws, old_key, old_session, {"type": "ime_voice_start", "label": "语音热键"})
        await send(s, old_ws, old_key, old_session, {"type": "audio_start"})
        self.assertEqual(s._audio_owner, old_key)
        self.assertTrue(s._ime_held)

        new_ws, new_key = add_conn(s, "new", authed=False)
        new_session = auth.AuthSession("111111")
        await send(s, new_ws, new_key, new_session, {"type": "auth", "code": "111111"})

        result = new_ws.last("auth_result")
        self.assertTrue(result["ok"])
        self.assertEqual(result["pair_code"], "222222")
        self.assertFalse(result["audio_state"]["active"])
        self.assertFalse(result["audio_state"]["owner"])
        self.assertEqual(s.cfg["pair_code"], "222222")

        # 旧会话被接管：录音停止、热键释放、连接关闭
        self.assertIsNone(s._audio_owner)
        self.assertIsNone(s._ime_owner)
        self.assertFalse(s._ime_held)
        self.assertEqual(s.backend.released, ["ctrl+win"])
        self.assertEqual(s.audio.stop_count, 1)
        self.assertEqual(s.rt_output.stop_count, 1)
        self.assertTrue(old_ws.closed)
        self.assertEqual(old_ws.close_calls[0][0], 4001)

        # 旧码立即失效；新码可完成配对（并再次轮换）
        stale_session = auth.AuthSession("111111")
        stale_ws, stale_key = add_conn(s, "stale", authed=False)
        await send(s, stale_ws, stale_key, stale_session, {"type": "auth", "code": "111111"})
        self.assertFalse(stale_ws.last("auth_result")["ok"])

        ok_session = auth.AuthSession("222222")
        ok_ws, ok_key = add_conn(s, "second", authed=False)
        await send(s, ok_ws, ok_key, ok_session, {"type": "auth", "code": "222222"})
        self.assertTrue(ok_ws.last("auth_result")["ok"])
        self.assertEqual(s.cfg["pair_code"], "333333")
        # 新配对接管会关闭上一位已鉴权连接
        self.assertTrue(new_ws.closed)

    async def test_non_owner_audio_end_does_not_release_owner_ime(self):
        s = make_server()
        owner_ws, owner_key = add_conn(s, "owner")
        other_ws, other_key = add_conn(s, "other")
        owner_session = authed_session(s)
        other_session = authed_session(s)
        await send(s, owner_ws, owner_key, owner_session, {"type": "ime_voice_start"})
        await send(s, owner_ws, owner_key, owner_session, {"type": "audio_start"})
        await send(s, other_ws, other_key, other_session, {"type": "ime_voice_end"})
        self.assertEqual(other_ws.last("error")["code"], "voice_not_owner")
        self.assertEqual(s._ime_owner, owner_key)
        self.assertTrue(s._ime_held)
        self.assertEqual(s.backend.released, [])

    async def test_audio_end_waits_output_finish_before_releasing_hotkey(self):
        s = make_server()
        ws, key = add_conn(s, "owner")
        session = authed_session(s)
        s.rt_output.events = s.backend.events
        s.rt_output.finish_gate = threading.Event()

        await send(s, ws, key, session, {"type": "ime_voice_start", "label": "语音热键"})
        await send(s, ws, key, session, {"type": "audio_start"})
        self.assertTrue(s._ime_held)

        end_task = asyncio.create_task(
            send(s, ws, key, session, {"type": "audio_end", "recording_id": 1})
        )
        started = await asyncio.to_thread(s.rt_output.finish_started.wait, 1.0)
        self.assertTrue(started, "audio_end 应触发实时输出收尾")
        # 收尾期间仍持有录音归属与语音热键，尚未释放
        self.assertEqual(s._audio_owner, key)
        self.assertTrue(s._ime_held)
        self.assertEqual(s._ime_owner, key)
        self.assertEqual(s.backend.released, [])
        self.assertNotIn("release_combo:ctrl+win", s.backend.events)

        s.rt_output.finish_gate.set()
        await asyncio.wait_for(end_task, timeout=2.0)
        self.assertIsNone(s._audio_owner)
        self.assertIsNone(s._ime_owner)
        self.assertFalse(s._ime_held)
        self.assertEqual(s.backend.released, ["ctrl+win"])
        self.assertEqual(s.rt_output.finish_count, 1)
        events = s.backend.events
        self.assertLess(
            events.index("rt_finish"),
            events.index("release_combo:ctrl+win"),
            "应先完成实时输出收尾，再释放语音热键",
        )
        self.assertEqual(ws.last("audio_ended")["recording_id"], 1)

    async def test_owner_disconnect_finish_timeout_still_cleans_up(self):
        s = make_server()
        ws, key = add_conn(s, "owner")
        session = authed_session(s)
        s.rt_output.finish_result = False

        await send(s, ws, key, session, {"type": "ime_voice_start", "label": "语音热键"})
        await send(s, ws, key, session, {"type": "audio_start"})

        self.assertTrue(
            await s._cleanup_connection_state(key, "disconnected", drain=True)
        )
        self.assertEqual(s.rt_output.finish_count, 1)
        self.assertEqual(s.rt_output.stop_count, 1)
        self.assertIsNone(s._audio_owner)
        self.assertIsNone(s._ime_owner)
        self.assertFalse(s._ime_held)
        self.assertEqual(s.backend.released, ["ctrl+win"])
        self.assertFalse(s._audio_uplink_state()["active"])

    def test_audio_state_inactive_when_no_owner(self):
        s = make_server()
        state = s._audio_uplink_state()
        self.assertFalse(state["active"])
        self.assertEqual(state["recording_id"], 0)
        self.assertFalse(state["owner_connected"])
        self.assertFalse(s._audio_uplink_state(viewer_key=123)["owner"])

    async def test_audio_start_offloads_blocking_rt_start_from_event_loop(self):
        s = make_server()
        ws, key = add_conn(s, "owner")
        session = authed_session(s)
        entered = threading.Event()
        release = threading.Event()

        def slow_start():
            entered.set()
            release.wait(2.0)

        s.rt_output.start = slow_start  # type: ignore[method-assign]
        task = asyncio.create_task(send(s, ws, key, session, {"type": "audio_start"}))
        self.assertTrue(await asyncio.to_thread(entered.wait, 1.0), "start 应在工作线程中执行")
        # start 被阻塞期间事件循环仍可调度其他协程
        await asyncio.wait_for(asyncio.sleep(0.05), timeout=0.5)
        self.assertFalse(task.done())
        release.set()
        await asyncio.wait_for(task, timeout=1.5)
        self.assertEqual(ws.last("audio_started")["recording_id"], 1)

    async def test_rt_output_fatal_ends_session_releases_hotkey_and_notifies_owner(self):
        old_locale = i18n.get_locale()
        i18n.set_locale("zh-CN")
        self.addCleanup(i18n.set_locale, old_locale)

        s = make_server()
        # 服务端按 cfg["locale"] 解析文案（缺失时为 auto 跟随宿主系统语言），
        # 显式写入 zh-CN 使断言不受 CI/非中文系统默认 en-US 影响。
        s.cfg["locale"] = "zh-CN"
        ws, key = add_conn(s, "owner")
        other_ws, _other_key = add_conn(s, "other")
        session = authed_session(s)
        s.rt_output.session_id = 9
        await send(s, ws, key, session, {"type": "ime_voice_start", "label": "语音热键"})
        await send(s, ws, key, session, {"type": "audio_start"})
        self.assertEqual(s._audio_owner, key)
        self.assertTrue(s._ime_held)

        await s._handle_rt_output_fatal(9, "rt_overflow", "实时输出缓冲溢出")

        err = ws.last("rt_output_error")
        self.assertEqual(err["code"], "rt_overflow")
        self.assertEqual(err["message_code"], "rt.error.rt_overflow")
        self.assertIn("缓冲溢出", err["message"])
        ended = ws.last("audio_ended")
        self.assertEqual(ended["reason"], "rt_error")
        self.assertEqual(ended["output_result"], "error")
        self.assertFalse(ended["active"])
        self.assertIsNone(s._audio_owner)
        self.assertIsNone(s._ime_owner)
        self.assertFalse(s._ime_held)
        self.assertEqual(s.backend.released, ["ctrl+win"])
        self.assertEqual(s.audio.stop_count, 1)
        self.assertEqual(s.rt_output.stop_count, 1)
        self.assertFalse(s._audio_uplink_state()["active"])
        # 其他连接收到非活跃状态广播
        state = other_ws.last("audio_state")
        self.assertFalse(state["active"])
        self.assertEqual(state["event"], "rt_error")

        # 旧会话编号的迟到回调不得影响当前状态
        s.rt_output.session_id = 10
        s._audio_owner = key
        await s._handle_rt_output_fatal(9, "rt_decode_error", "stale")
        self.assertEqual(s._audio_owner, key)

    async def test_audio_end_reports_timeout_finish_result(self):
        s = make_server()
        ws, key = add_conn(s, "owner")
        session = authed_session(s)
        s.rt_output.finish_result = "timeout"
        await send(s, ws, key, session, {"type": "audio_start"})
        await send(s, ws, key, session, {"type": "audio_end", "recording_id": 1})
        ended = ws.last("audio_ended")
        self.assertEqual(ended["output_result"], "timeout")
        self.assertIsNone(s._audio_owner)


if __name__ == "__main__":
    unittest.main()

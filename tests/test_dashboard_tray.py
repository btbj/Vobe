# -*- coding: utf-8 -*-
"""看板主界面隐藏按钮、关闭退出与托盘菜单动态文本测试（不创建真实 Tk 窗口）。"""
from __future__ import annotations

import queue
import unittest

from src import dashboard, i18n


class FakeRoot:
    def __init__(self):
        self.state_value = "normal"
        self.after_calls: list[tuple[int, object]] = []
        self.calls: list[tuple] = []

    def withdraw(self):
        self.state_value = "withdrawn"
        self.calls.append(("withdraw",))

    def iconify(self):
        self.state_value = "iconic"
        self.calls.append(("iconify",))

    def deiconify(self):
        self.state_value = "normal"
        self.calls.append(("deiconify",))

    def state(self, value=None):
        if value is not None:
            self.state_value = value
            self.calls.append(("state", value))
            return None
        return self.state_value

    def lift(self):
        self.calls.append(("lift",))

    def attributes(self, *args):
        self.calls.append(("attributes",) + args)

    def focus_force(self):
        self.calls.append(("focus_force",))

    def after(self, delay, callback):
        self.after_calls.append((delay, callback))


class FakeTray:
    def __init__(self):
        self.update_menu_calls = 0
        self.notifications: list[tuple[str, str]] = []
        self.stopped = False

    def update_menu(self):
        self.update_menu_calls += 1

    def notify(self, message, title):
        self.notifications.append((message, title))

    def stop(self):
        self.stopped = True


def make_dashboard(tray=True) -> tuple[dashboard.VobeDashboard, list[str]]:
    d = dashboard.VobeDashboard.__new__(dashboard.VobeDashboard)
    logs: list[str] = []
    d._quitting = False
    d._main_window_visible = True
    d.root = FakeRoot()
    d._tray = FakeTray() if tray else None
    d._ui_events = queue.Queue()
    d._log_queue = queue.Queue()
    d._show_event = None
    d.append_log = logs.append
    return d, logs


class DashboardTrayTests(unittest.TestCase):
    def setUp(self):
        self._old_locale = i18n.get_locale()
        i18n.set_locale("zh-CN")

    def tearDown(self):
        i18n._set_effective(self._old_locale)

    def test_tray_menu_text_reflects_window_visibility(self):
        d, _logs = make_dashboard()
        self.assertEqual(d._tray_toggle_text(), "隐藏主界面")
        self.assertEqual(d._tray_toggle_text(None), "隐藏主界面")

        # 顶部隐藏：withdraw + 更新菜单为“显示主界面”
        d.hide_main_window()
        self.assertEqual(d.root.state_value, "withdrawn")
        self.assertFalse(d._main_window_visible)
        self.assertEqual(d._tray.update_menu_calls, 1)
        self.assertEqual(d._tray_toggle_text(), "显示主界面")
        self.assertTrue(d._tray.notifications)

        # 重复隐藏不重复刷新菜单
        d.hide_main_window()
        self.assertEqual(d._tray.update_menu_calls, 1)

        # 再次显示：恢复窗口 + 菜单回到“隐藏主界面”
        d.show_window()
        self.assertEqual(d.root.state_value, "normal")
        self.assertTrue(d._main_window_visible)
        self.assertEqual(d._tray.update_menu_calls, 2)
        self.assertEqual(d._tray_toggle_text(), "隐藏主界面")

    def test_toggle_action_from_tray_switches_hide_and_show(self):
        d, _logs = make_dashboard()
        d._tray_toggle_action()
        d._drain_ui_events()
        self.assertEqual(d.root.state_value, "withdrawn")
        self.assertFalse(d._main_window_visible)
        self.assertEqual(d._tray_toggle_text(), "显示主界面")

        d._tray_toggle_action()
        d._drain_ui_events()
        self.assertEqual(d.root.state_value, "normal")
        self.assertTrue(d._main_window_visible)
        self.assertEqual(d._tray_toggle_text(), "隐藏主界面")

    def test_titlebar_minimize_and_restore_sync_tray_label(self):
        d, _logs = make_dashboard()
        d.root.state_value = "iconic"
        d._drain_ui_events()
        self.assertFalse(d._main_window_visible)
        self.assertEqual(d._tray_toggle_text(), "显示主界面")

        d.root.state_value = "normal"
        d._drain_ui_events()
        self.assertTrue(d._main_window_visible)
        self.assertEqual(d._tray_toggle_text(), "隐藏主界面")

    def test_hide_button_without_tray_minimizes_instead_of_quitting(self):
        d, logs = make_dashboard(tray=False)
        d.hide_main_window()
        self.assertEqual(d.root.state_value, "iconic")
        self.assertFalse(d._main_window_visible)
        self.assertIn("log.tray.minimized_no_tray", logs)

    def test_window_close_button_always_quits(self):
        d, _logs = make_dashboard()
        calls: list[str] = []
        d.quit_app = lambda: calls.append("quit")
        d.on_close()
        self.assertEqual(calls, ["quit"])
        self.assertEqual(d.root.state_value, "normal")
        self.assertTrue(d._main_window_visible)
        self.assertEqual(d._tray.update_menu_calls, 0)


if __name__ == "__main__":
    unittest.main()

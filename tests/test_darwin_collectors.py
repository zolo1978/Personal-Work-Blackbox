"""macOS 采集后端：平台选择与不依赖 pyobjc 的行为"""

from __future__ import annotations

import inspect
import threading

from pynput import keyboard

from src.collector.clipboard_monitor import ClipboardMonitor
from src.collector.darwin_clipboard import DarwinClipboardMonitor
from src.collector.darwin_idle import DarwinIdleDetector
from src.collector import darwin_keyboard
from src.collector.darwin_keyboard import DarwinKeyboardHook
from src.collector.darwin_window import DarwinWindowTracker
from src.collector.idle_detector import IdleDetector, IdleState
from src.collector.keyboard_hook import KeyEventType, KeyboardHook
from src.collector.window_tracker import WindowContext, WindowTracker
from src.main import apply_platform_limits, load_collectors


def test_load_collectors_by_platform():
    win = load_collectors("win32")
    mac = load_collectors("darwin")
    assert win == (WindowTracker, IdleDetector, KeyboardHook, ClipboardMonitor)
    assert mac == (
        DarwinWindowTracker,
        DarwinIdleDetector,
        DarwinKeyboardHook,
        DarwinClipboardMonitor,
    )


def test_darwin_window_switch_uses_injected_reader():
    contexts = [
        WindowContext(hwnd=1, process_name="code", window_title="a.py"),
        WindowContext(hwnd=1, process_name="code", window_title="a.py"),
        WindowContext(hwnd=2, process_name="safari", window_title="Docs"),
    ]

    def read():
        return contexts.pop(0)

    switches = []
    tracker = DarwinWindowTracker(on_switch=lambda a, b, d: switches.append((a, b)), read_frontmost=read)
    tracker._consider(read())
    tracker._consider(read())
    tracker._consider(read())

    assert tracker.current_context.process_name == "safari"
    assert len(switches) == 1
    assert switches[0][0].process_name == "code"
    assert switches[0][1].process_name == "safari"


def test_darwin_idle_threshold():
    events = []
    detector = DarwinIdleDetector(
        on_state_change=lambda state, duration: events.append(state),
        threshold=10,
        read_idle=lambda: 12,
    )
    detector._observe(detector.idle_seconds)
    assert detector.state == IdleState.IDLE
    assert events == [IdleState.IDLE]

    detector._read_idle = lambda: 1
    detector._observe(detector.idle_seconds)
    assert detector.state == IdleState.ACTIVE
    assert events[-1] == IdleState.ACTIVE


def test_darwin_keyboard_records_committed_text_only():
    events = []
    ime = []
    hook = DarwinKeyboardHook(on_event=events.append, on_ime_text=ime.append)

    hook._on_press(keyboard.KeyCode.from_char("你"))
    hook._on_press(keyboard.KeyCode(char="你好"))
    hook._on_press(keyboard.Key.enter)

    assert events[0].char == "你"
    assert events[0].event_type == KeyEventType.PRESS
    assert events[0].is_ime_composition is False
    assert events[1].char == "你好"
    assert events[1].is_ime_composition is True
    assert ime == ["你好"]
    assert events[2].is_enter is True


def test_darwin_keyboard_skips_hotkeys_when_disabled():
    events = []
    hook = DarwinKeyboardHook(on_event=events.append, capture_hotkeys=False)
    hook._on_press(keyboard.Key.f1)
    hook._on_press(keyboard.Key.backspace)
    assert len(events) == 1
    assert events[0].is_backspace is True


def test_layout_resolve_from_worker_runs_on_main_runner():
    seen = []

    def read_layout():
        seen.append("read")
        return ("kbd", b"layout")

    def run_on_main(fn):
        seen.append("hop")
        return fn()

    result = darwin_keyboard.resolve_keyboard_layout(
        read_layout, run_on_main=run_on_main, on_main=False,
    )
    assert result == ("kbd", b"layout")
    assert seen == ["hop", "read"]


def test_layout_resolve_on_main_does_not_hop():
    def run_on_main(_fn):
        raise AssertionError("主线程不应该再派发")

    result = darwin_keyboard.resolve_keyboard_layout(
        lambda: ("kbd", b"layout"), run_on_main=run_on_main, on_main=True,
    )
    assert result == ("kbd", b"layout")


def test_layout_resolve_failure_does_not_raise():
    def read_layout():
        raise RuntimeError("TSM")

    assert darwin_keyboard.resolve_keyboard_layout(
        read_layout, run_on_main=lambda fn: fn(), on_main=False,
    ) is None


def test_listener_loop_failure_does_not_escape():
    darwin_keyboard.drive_listener(lambda: (_ for _ in ()).throw(RuntimeError("tap")))


def test_listener_run_keeps_tsm_off_its_thread(monkeypatch):
    """监听线程只复用已经取到的布局，不能再进 keycode_context。"""
    source = inspect.getsource(darwin_keyboard._DarwinListener._run)
    pump = inspect.getsource(darwin_keyboard._DarwinListener._pump)
    assert "keycode_context" not in source
    assert "keycode_context" not in pump
    assert "ListenerMixin._run" in pump

    monkeypatch.setattr(
        darwin_keyboard, "_read_keyboard_layout",
        lambda: (_ for _ in ()).throw(AssertionError("监听线程不能读布局")),
    )
    listener = darwin_keyboard._DarwinListener(
        on_press=lambda _key: None, layout_context=("cached", b"layout"),
    )

    def fail_pump():
        raise RuntimeError("辅助功能未授权")

    listener._pump = fail_pump
    listener._running = True
    listener._run()
    assert listener._context is None
    assert listener._running is False


def test_darwin_start_survives_listener_failure(monkeypatch):
    monkeypatch.setattr(darwin_keyboard.sys, "platform", "darwin")
    monkeypatch.setattr(darwin_keyboard, "resolve_keyboard_layout", lambda: ("kbd", b"layout"))

    class Boom:
        def __init__(self, *args, **kwargs):
            self.daemon = False
            self.running = False
            self.layout_context = kwargs.get("layout_context")

        def start(self):
            raise RuntimeError("监听线程启动失败")

    monkeypatch.setattr(darwin_keyboard, "_DarwinListener", Boom)
    hook = DarwinKeyboardHook(on_event=lambda _event: None)
    hook.start()
    assert hook._installed is False
    assert hook._listener is None
    assert hook.is_alive is False


def test_darwin_start_uses_main_thread_layout(monkeypatch):
    monkeypatch.setattr(darwin_keyboard.sys, "platform", "darwin")
    monkeypatch.setattr(darwin_keyboard, "resolve_keyboard_layout", lambda: ("kbd", b"layout"))
    monkeypatch.setattr(DarwinKeyboardHook, "_log_accessibility", lambda self: None)
    created = {}

    class FakeListener:
        def __init__(self, *args, **kwargs):
            created["layout"] = kwargs.get("layout_context")
            self.daemon = False
            self.running = True

        def start(self):
            created["started"] = True

    monkeypatch.setattr(darwin_keyboard, "_DarwinListener", FakeListener)
    hook = DarwinKeyboardHook(on_event=lambda _event: None)
    hook.start()
    assert created == {"layout": ("kbd", b"layout"), "started": True}
    assert hook._installed is True
    assert hook.is_alive is True


def test_worker_resolve_does_not_read_layout_on_worker_when_hop_fails():
    """主线程派发失败时，不能退回在调用线程里读布局。"""
    def read_layout():
        raise AssertionError("不能在工作线程读布局")

    def run_on_main(_fn):
        raise TimeoutError("主线程没有响应")

    box = []

    def worker():
        box.append(darwin_keyboard.resolve_keyboard_layout(
            read_layout, run_on_main=run_on_main, on_main=False,
        ))

    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()
    assert box == [None]


def test_darwin_clipboard_emits_on_change():
    values = iter(["", "alpha", "alpha", "beta"])
    records = []
    monitor = DarwinClipboardMonitor(
        on_change=records.append,
        read_text=lambda: next(values),
    )
    monitor._consider(monitor._read_text())
    monitor._consider(monitor._read_text())
    monitor._consider(monitor._read_text())
    monitor._consider(monitor._read_text())
    assert [r.content for r in records] == ["alpha", "beta"]


class _Settings:
    def __init__(self):
        self.collection = {
            "uia_capture_enabled": True,
            "com_capture_enabled": True,
            "accurate_mode": True,
        }
        self.config = {"screenshot": {"enabled": True, "ocr_enabled": True}}


def test_macos_turns_off_uia_com_screenshot_and_autostart(monkeypatch, caplog):
    import logging

    monkeypatch.setattr("src.main.sys.platform", "darwin")
    settings = _Settings()
    with caplog.at_level(logging.INFO):
        apply_platform_limits(settings)
    assert settings.collection["uia_capture_enabled"] is False
    assert settings.collection["com_capture_enabled"] is False
    assert settings.collection["accurate_mode"] is False
    assert settings.config["screenshot"]["enabled"] is False
    assert settings.config["screenshot"]["ocr_enabled"] is False
    assert "不注册开机自启" in caplog.text


def test_windows_limits_leave_features_enabled(monkeypatch):
    monkeypatch.setattr("src.main.sys.platform", "win32")
    settings = _Settings()
    apply_platform_limits(settings)
    assert settings.collection["uia_capture_enabled"] is True
    assert settings.config["screenshot"]["enabled"] is True

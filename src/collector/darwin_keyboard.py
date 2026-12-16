"""macOS 键盘采集 — pynput

中文输入法只记录已经上屏的字符。组字过程（拼音、候选窗）不会进入缓冲区。
pynput 若一次给出多字符上屏结果，则按 IME 片段整段写入。
"""

from __future__ import annotations

import logging
import sys
import threading
from typing import Callable

from pynput import keyboard

from src.collector.keyboard_hook import KeyEvent, KeyEventType

logger = logging.getLogger(__name__)

# 主线程执行器只注册一次。重复定义同名 NSObject 子类会在运行时冲突。
_MainRunner = None


def _keyset(*names: str) -> set:
    found = set()
    for name in names:
        key = getattr(keyboard.Key, name, None)
        if key is not None:
            found.add(key)
    return found


_CTRL_KEYS = _keyset("ctrl", "ctrl_l", "ctrl_r")
_ALT_KEYS = _keyset("alt", "alt_l", "alt_r", "alt_gr")
_SHIFT_KEYS = _keyset("shift", "shift_l", "shift_r")
_CMD_KEYS = _keyset("cmd", "cmd_l", "cmd_r")
# 与 Windows 钩子一致：这些键始终分发，其余功能键受 capture_hotkeys 控制
_ALWAYS_KEYS = {
    keyboard.Key.enter,
    keyboard.Key.backspace,
    keyboard.Key.delete,
    keyboard.Key.tab,
    keyboard.Key.space,
    keyboard.Key.esc,
    keyboard.Key.up,
    keyboard.Key.down,
    keyboard.Key.left,
    keyboard.Key.right,
}


def _read_keyboard_layout():
    """读取当前键盘布局。必须在主线程调用。

    pynput 的 ``keycode_context`` 会调用 ``TISCopyCurrentKeyboardInputSource``，
    该函数进入 ``TSMGetInputSourceProperty``。macOS 用
    ``dispatch_assert_queue`` 要求这次调用发生在主队列；放在监听线程上会
    ``SIGTRAP``（``EXC_BREAKPOINT``），进程直接退出，``try/except`` 接不住。
    """
    from pynput._util.darwin import keycode_context

    with keycode_context() as context:
        keyboard_type, layout_data = context
        if layout_data is not None and not isinstance(layout_data, bytes):
            layout_data = bytes(layout_data)
        return (keyboard_type, layout_data)


def _ensure_main_runner():
    global _MainRunner
    if _MainRunner is not None:
        return _MainRunner

    import objc
    from Foundation import NSObject

    class MainRunner(NSObject):
        def initWithCallback_(self, callback):
            self = objc.super(MainRunner, self).init()
            if self is None:
                return None
            self.callback = callback
            return self

        def run_(self, _arg):
            callback = self.callback
            self.callback = None
            if callback is not None:
                callback()

    _MainRunner = MainRunner
    return _MainRunner


def _run_on_main_thread(fn, timeout=2.0):
    """把 fn 派发到主线程执行。调用方不在主线程时不会在当前线程执行 fn。"""
    from Foundation import NSThread

    if NSThread.isMainThread():
        return fn()

    done = threading.Event()
    box: dict = {}

    def _invoke():
        try:
            box["value"] = fn()
        except Exception as exc:
            box["error"] = exc
        finally:
            done.set()

    runner = _ensure_main_runner().alloc().initWithCallback_(_invoke)
    runner.performSelectorOnMainThread_withObject_waitUntilDone_("run:", None, False)
    if not done.wait(timeout):
        raise TimeoutError("主线程未在限定时间内读取键盘布局")
    if "error" in box:
        raise box["error"]
    return box.get("value")


def resolve_keyboard_layout(read_layout=None, run_on_main=None, on_main=None):
    """在主线程读取键盘布局。失败时返回 None，不在后台线程补调 TSM。"""
    read = read_layout or _read_keyboard_layout
    hop = run_on_main or _run_on_main_thread
    if on_main is None:
        on_main = threading.current_thread() is threading.main_thread()
    try:
        if on_main:
            return read()
        return hop(read)
    except Exception:
        logger.exception("读取 macOS 键盘布局失败，监听仍会启动，且不会在后台线程调用 TSM")
        return None


def drive_listener(run_loop):
    """跑监听循环。任何 Python 异常都留下日志，不能冒泡到进程。"""
    try:
        run_loop()
    except Exception:
        logger.exception("macOS 键盘监听失败（需要辅助功能权限），进程继续运行")


class _DarwinListener(keyboard.Listener):
    """不在监听线程进入 keycode_context。

    pynput 的 ``Listener._run`` 会在自己的线程里调用 ``keycode_context``。
    这里改成复用主线程已经取到的布局，事件循环只走 ``ListenerMixin._run``。
    收键本身用 ``CGEventKeyboardGetUnicodeString``，不依赖这份布局。
    """

    def __init__(self, *args, layout_context=None, **kwargs):
        self._layout_context = layout_context
        super().__init__(*args, **kwargs)

    def run(self):
        try:
            super().run()
        except Exception:
            logger.exception("macOS 键盘监听线程异常退出")
            self._running = False

    def _run(self):
        self._context = self._layout_context
        try:
            drive_listener(self._pump)
        finally:
            self._context = None
            self._running = False

    def _pump(self):
        from pynput._util.darwin import ListenerMixin

        ListenerMixin._run(self)


class DarwinKeyboardHook:
    """键盘监听器（macOS，pynput）"""

    def __init__(
        self,
        on_event: Callable[[KeyEvent], None],
        capture_hotkeys: bool = True,
        on_ime_text: Callable[[str], None] | None = None,
    ):
        self._on_event = on_event
        self._capture_hotkeys = capture_hotkeys
        self._on_ime_text = on_ime_text
        self._listener: keyboard.Listener | None = None
        self._installed = False
        self._ctrl_pressed = False
        self._alt_pressed = False
        self._shift_pressed = False
        self._cmd_pressed = False

    def start(self):
        if self._installed:
            return
        # 中文输入只拿到上屏字符，这里每次启动说明一次，避免误以为组字过程被丢掉是故障
        logger.info("macOS 键盘采集使用 pynput：中文输入只记录已上屏字符，不记录组字过程")
        try:
            listener = self._open_listener()
        except Exception:
            logger.exception("macOS 键盘监听启动失败（需要辅助功能权限），进程继续运行")
            self._listener = None
            self._installed = False
            return
        self._listener = listener
        self._installed = True
        if sys.platform == "darwin":
            self._log_accessibility()

    def _open_listener(self):
        if sys.platform == "darwin":
            # 布局查询必须在监听线程启动之前完成，并且只发生在主线程
            layout = resolve_keyboard_layout()
            listener = _DarwinListener(
                on_press=self._on_press,
                on_release=self._on_release,
                layout_context=layout,
            )
        else:
            listener = keyboard.Listener(
                on_press=self._on_press,
                on_release=self._on_release,
            )
        listener.daemon = True
        listener.start()
        return listener

    def _log_accessibility(self):
        try:
            from pynput._util.darwin import HIServices

            trusted = bool(HIServices.AXIsProcessTrusted())
        except Exception:
            logger.debug("检查辅助功能权限失败", exc_info=True)
            return
        if not trusted:
            logger.warning(
                "未获得辅助功能权限，macOS 不会收到按键。"
                "请在系统设置 → 隐私与安全性 → 辅助功能中允许终端或 Python。"
                "这不会导致进程退出。"
            )

    def stop(self):
        listener = self._listener
        self._listener = None
        self._installed = False
        if listener is not None:
            try:
                listener.stop()
            except Exception:
                logger.debug("停止 macOS 键盘监听失败", exc_info=True)
        logger.info("DarwinKeyboardHook 已停止")

    @property
    def is_alive(self) -> bool:
        listener = self._listener
        if listener is None:
            return False
        running = getattr(listener, "running", None)
        if running is None:
            return self._installed
        return bool(running)

    @property
    def is_ctrl_held(self) -> bool:
        return self._ctrl_pressed

    @property
    def is_alt_held(self) -> bool:
        return self._alt_pressed

    @property
    def is_shift_held(self) -> bool:
        return self._shift_pressed

    def _on_press(self, key) -> None:
        if self._track_modifier(key, True):
            return
        if key in _ALWAYS_KEYS:
            self._emit(KeyEvent(
                KeyEventType.PRESS, key, ctrl_pressed=self._ctrl_pressed,
            ))
            return
        if isinstance(key, keyboard.Key):
            if self._capture_hotkeys:
                self._emit(KeyEvent(
                    KeyEventType.PRESS, key, ctrl_pressed=self._ctrl_pressed,
                ))
            return

        char = getattr(key, "char", None)
        if not char:
            return
        # 一次上屏多个字符（输入法提交整段）时整段写入，不再逐键猜拼音
        if len(char) > 1:
            self._emit(KeyEvent(
                KeyEventType.PRESS,
                key,
                char=char,
                ctrl_pressed=self._ctrl_pressed,
                is_ime_composition=True,
            ))
            if self._on_ime_text:
                try:
                    self._on_ime_text(char)
                except Exception:
                    logger.exception("on_ime_text 回调异常")
            return
        self._emit(KeyEvent(
            KeyEventType.PRESS,
            key,
            char=char,
            ctrl_pressed=self._ctrl_pressed,
        ))

    def _on_release(self, key) -> None:
        self._track_modifier(key, False)

    def _track_modifier(self, key, pressed: bool) -> bool:
        if key in _CTRL_KEYS:
            self._ctrl_pressed = pressed
            return True
        if key in _ALT_KEYS:
            self._alt_pressed = pressed
            return True
        if key in _SHIFT_KEYS:
            self._shift_pressed = pressed
            return True
        if key in _CMD_KEYS:
            self._cmd_pressed = pressed
            return True
        return False

    def _emit(self, event: KeyEvent) -> None:
        try:
            self._on_event(event)
        except Exception:
            logger.exception("键盘事件回调异常")

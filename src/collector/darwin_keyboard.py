"""macOS 键盘采集 — pynput

中文输入法只记录已经上屏的字符。组字过程（拼音、候选窗）不会进入缓冲区。
pynput 若一次给出多字符上屏结果，则按 IME 片段整段写入。
"""

from __future__ import annotations

import logging
from typing import Callable

from pynput import keyboard

from src.collector.keyboard_hook import KeyEvent, KeyEventType

logger = logging.getLogger(__name__)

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
            listener = keyboard.Listener(
                on_press=self._on_press,
                on_release=self._on_release,
            )
            listener.daemon = True
            listener.start()
        except Exception:
            logger.exception("macOS 键盘监听启动失败（需要辅助功能权限）")
            return
        self._listener = listener
        self._installed = True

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

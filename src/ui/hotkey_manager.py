"""全局快捷键管理"""

from __future__ import annotations

import logging
import sys
from typing import Callable

from pynput import keyboard

logger = logging.getLogger(__name__)


def _fix_to_unicode_ex_signature():
    """重新钉死 user32.ToUnicodeEx 的 ctypes 签名（pynput 建监听器的前置条件）

    坑点：`ctypes.windll.user32` 里的函数对象是**进程级缓存**。pynput 在 import
    时按 7 参数签名注册了 ToUnicodeEx，但其他采集模块（uiautomation/comtypes
    等）如果先按 6 参数注册过同一个符号，就会把签名覆盖掉，于是 pynput 建全局
    监听器时报 `TypeError: this function takes 6 arguments (7 given)`。

    这与管理员权限无关——普通权限启动同样会失败，所以旧版日志里那句
    "可能需要管理员权限"是误导。在此按 Win32 原型重新声明一次即可。
    """
    try:
        import ctypes
        from ctypes import wintypes

        to_unicode_ex = ctypes.windll.user32.ToUnicodeEx
        to_unicode_ex.argtypes = (
            wintypes.UINT,   # wVirtKey
            wintypes.UINT,   # wScanCode
            ctypes.c_voidp,  # lpKeyState
            ctypes.c_voidp,  # pwszBuff
            ctypes.c_int,    # cchBuff
            wintypes.UINT,   # wFlags
            wintypes.HKL,    # dwhkl
        )
        to_unicode_ex.restype = ctypes.c_int
    except Exception:
        logger.debug("修正 ToUnicodeEx 签名失败，继续尝试注册快捷键", exc_info=True)


def capture_note_hotkey(platform: str | None = None) -> str:
    """速记呼出快捷键。macOS 用 Command+Option+I，Windows 仍是 Ctrl+Alt+I。"""
    if (platform or sys.platform) == "darwin":
        return "<cmd>+<alt>+i"
    return "<ctrl>+<alt>+i"


def capture_note_hotkey_label(platform: str | None = None) -> str:
    """与 capture_note_hotkey 对应的界面文案。"""
    if (platform or sys.platform) == "darwin":
        return "⌘⌥I"
    return "Ctrl+Alt+I"


class HotkeyManager:
    """全局快捷键管理器

    Ctrl+Alt+P: 暂停/恢复采集
    Ctrl+Alt+R: 导出今日日志
    Ctrl+Alt+N: 隐私模式
    速记：Windows 为 Ctrl+Alt+I；macOS 为 ⌘⌥I（Command+Option+I）
    """

    def __init__(
        self,
        on_toggle_pause: Callable[[], None],
        on_export: Callable[[], None],
        on_privacy_mode: Callable[[], None],
        on_capture_note: Callable[[], None] | None = None,
    ):
        self._on_toggle_pause = on_toggle_pause
        self._on_export = on_export
        self._on_privacy_mode = on_privacy_mode
        self._on_capture_note = on_capture_note or (lambda: None)
        self._listener: keyboard.GlobalHotKeys | None = None

    def start(self):
        """注册全局快捷键"""
        _fix_to_unicode_ex_signature()
        try:
            note_hotkey = capture_note_hotkey()
            self._listener = keyboard.GlobalHotKeys({
                '<ctrl>+<alt>+p': self._on_toggle_pause,
                '<ctrl>+<alt>+r': self._on_export,
                '<ctrl>+<alt>+n': self._on_privacy_mode,
                note_hotkey: self._on_capture_note,
            })
            self._listener.start()
            logger.info("全局快捷键已注册（Ctrl+Alt+P/R/N，速记 %s）", capture_note_hotkey_label())
        except Exception:
            logger.exception("注册全局快捷键失败（不影响采集，仅快捷键不可用）")

    def stop(self):
        """注销快捷键"""
        if self._listener:
            self._listener.stop()
            self._listener = None

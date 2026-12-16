"""macOS 前台窗口追踪 — NSWorkspace + Quartz 窗口列表

只提供与 Windows WindowTracker 相同的 start/stop/current_context 接口。
窗口标题依赖「屏幕录制」权限；没有权限时仍记录前台应用名。
"""

from __future__ import annotations

import logging
import time
from threading import Event, Thread
from typing import Callable

from src.collector.window_tracker import WindowContext

logger = logging.getLogger(__name__)


def read_frontmost() -> WindowContext:
    """读取当前前台应用。pyobjc 不可用或没有前台应用时返回空上下文。"""
    try:
        from AppKit import NSWorkspace
    except Exception:
        if not getattr(read_frontmost, "_warned", False):
            logger.warning("未安装 pyobjc-framework-Cocoa，macOS 窗口追踪不可用")
            setattr(read_frontmost, "_warned", True)
        return WindowContext()

    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    if app is None:
        return WindowContext()

    try:
        pid = int(app.processIdentifier() or 0)
    except Exception:
        pid = 0
    if pid <= 0:
        return WindowContext()

    exe = ""
    try:
        url = app.executableURL()
        if url is not None:
            exe = str(url.lastPathComponent() or "")
    except Exception:
        exe = ""
    name = str(app.localizedName() or "")
    process_name = (exe or name).strip().lower()
    title, number = _front_window(pid)
    return WindowContext(
        hwnd=int(number or pid),
        process_name=process_name,
        window_title=(title or name).strip(),
        timestamp=time.time(),
    )


def _front_window(pid: int) -> tuple[str, int]:
    """前台应用的一层窗口标题与窗口号。失败时标题为空。"""
    try:
        from Quartz import (
            CGWindowListCopyWindowInfo,
            kCGNullWindowID,
            kCGWindowLayer,
            kCGWindowListOptionOnScreenOnly,
            kCGWindowName,
            kCGWindowNumber,
            kCGWindowOwnerPID,
        )
    except Exception:
        return "", 0
    try:
        windows = CGWindowListCopyWindowInfo(
            kCGWindowListOptionOnScreenOnly, kCGNullWindowID,
        ) or []
    except Exception:
        logger.debug("读取 macOS 窗口标题失败", exc_info=True)
        return "", 0

    for win in windows:
        try:
            if int(win.get(kCGWindowOwnerPID, -1)) != pid:
                continue
            if int(win.get(kCGWindowLayer, 0) or 0) != 0:
                continue
            title = str(win.get(kCGWindowName) or "")
            number = int(win.get(kCGWindowNumber) or 0)
            return title, number
        except Exception:
            continue
    return "", 0


class DarwinWindowTracker:
    """前台窗口追踪器（macOS）"""

    def __init__(
        self,
        on_switch: Callable[[WindowContext, WindowContext, float], None],
        poll_interval: float = 1.0,
        read_frontmost: Callable[[], WindowContext] | None = None,
    ):
        self._on_switch = on_switch
        self._poll_interval = poll_interval
        self._read_frontmost = read_frontmost or read_frontmost_window
        self._stop_event = Event()
        self._thread: Thread | None = None
        self._last_ctx = WindowContext()
        self._last_switch_time = time.time()

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = Thread(target=self._poll_loop, daemon=True, name="DarwinWindowTracker")
        self._thread.start()
        logger.info("DarwinWindowTracker 已启动，轮询间隔 %.1f 秒", self._poll_interval)

    def stop(self):
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=3)
        logger.info("DarwinWindowTracker 已停止")

    @property
    def current_context(self) -> WindowContext:
        return self._last_ctx

    def _poll_loop(self):
        while not self._stop_event.is_set():
            try:
                self._consider(self._read_frontmost())
            except Exception:
                logger.exception("macOS 窗口轮询异常")
            self._stop_event.wait(self._poll_interval)

    def _consider(self, ctx: WindowContext) -> None:
        signature = (ctx.hwnd, ctx.process_name, ctx.window_title)
        last = (
            self._last_ctx.hwnd,
            self._last_ctx.process_name,
            self._last_ctx.window_title,
        )
        if signature == last:
            return
        now = time.time()
        duration = now - self._last_switch_time
        if self._last_ctx.is_valid:
            self._on_switch(self._last_ctx, ctx, duration)
        self._last_ctx = ctx
        self._last_switch_time = now


def read_frontmost_window() -> WindowContext:
    """供追踪器默认调用的模块级入口（测试可替换实例上的回调）。"""
    return read_frontmost()

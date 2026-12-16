"""macOS 剪贴板监控 — NSPasteboard 轮询"""

from __future__ import annotations

import logging
import time
from threading import Event, Thread
from typing import Callable

from src.collector.clipboard_monitor import ClipboardRecord

logger = logging.getLogger(__name__)


def read_pasteboard() -> str | None:
    """读取通用剪贴板的纯文本。pyobjc 不可用时返回 None。"""
    try:
        from AppKit import NSPasteboard, NSPasteboardTypeString
    except Exception:
        if not getattr(read_pasteboard, "_warned", False):
            logger.warning("未安装 pyobjc-framework-Cocoa，macOS 剪贴板监控不可用")
            setattr(read_pasteboard, "_warned", True)
        return None
    try:
        text = NSPasteboard.generalPasteboard().stringForType_(NSPasteboardTypeString)
    except Exception:
        logger.debug("读取 macOS 剪贴板失败", exc_info=True)
        return None
    if not text:
        return None
    return str(text)


class DarwinClipboardMonitor:
    """剪贴板变化监控器（macOS）"""

    def __init__(
        self,
        on_change: Callable[[ClipboardRecord], None],
        max_length: int = 10240,
        poll_interval: float = 0.5,
        read_text: Callable[[], str | None] | None = None,
    ):
        self._on_change = on_change
        self._max_length = max_length
        self._poll_interval = poll_interval
        self._read_text = read_text or read_pasteboard
        self._stop_event = Event()
        self._thread: Thread | None = None
        self._last_content = ""

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._last_content = self._read_text() or ""
        self._thread = Thread(
            target=self._poll_loop, daemon=True, name="DarwinClipboardMonitor",
        )
        self._thread.start()
        logger.info("DarwinClipboardMonitor 已启动")

    def stop(self):
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=3)
        logger.info("DarwinClipboardMonitor 已停止")

    def _poll_loop(self):
        while not self._stop_event.is_set():
            try:
                self._consider(self._read_text())
            except Exception:
                logger.exception("macOS 剪贴板监控异常")
            self._stop_event.wait(self._poll_interval)

    def _consider(self, content: str | None) -> None:
        if not content or content == self._last_content:
            return
        self._last_content = content
        if len(content) > self._max_length:
            content = content[: self._max_length]
        self._on_change(ClipboardRecord(content=content, timestamp=time.time()))

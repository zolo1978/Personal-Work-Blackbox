"""macOS 空闲检测 — Quartz 上次输入事件距今秒数"""

from __future__ import annotations

import logging
import time
from threading import Event, Thread
from typing import Callable

from src.collector.idle_detector import IdleState

logger = logging.getLogger(__name__)


def quartz_idle_seconds() -> float:
    """系统级空闲秒数。pyobjc 不可用时抛出 ImportError，由调用方降级为 0。"""
    from Quartz import (
        CGEventSourceSecondsSinceLastEventType,
        kCGAnyInputEventType,
        kCGEventSourceStateHIDSystemState,
    )

    value = CGEventSourceSecondsSinceLastEventType(
        kCGEventSourceStateHIDSystemState,
        kCGAnyInputEventType,
    )
    return float(value)


class DarwinIdleDetector:
    """空闲状态检测器（macOS）"""

    def __init__(
        self,
        on_state_change: Callable[[IdleState, float], None],
        threshold: float = 300.0,
        poll_interval: float = 5.0,
        read_idle: Callable[[], float] | None = None,
    ):
        self._on_state_change = on_state_change
        self._threshold = threshold
        self._poll_interval = poll_interval
        self._read_idle = read_idle or quartz_idle_seconds
        self._stop_event = Event()
        self._thread: Thread | None = None
        self._state = IdleState.ACTIVE
        self._idle_start_time: float | None = None
        self._warned = False

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = Thread(target=self._poll_loop, daemon=True, name="DarwinIdleDetector")
        self._thread.start()
        logger.info("DarwinIdleDetector 已启动，阈值 %.0f 秒", self._threshold)

    def stop(self):
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=3)
        logger.info("DarwinIdleDetector 已停止")

    @property
    def state(self) -> IdleState:
        return self._state

    @property
    def idle_seconds(self) -> float:
        try:
            return max(0.0, float(self._read_idle()))
        except Exception:
            if not self._warned:
                logger.warning("macOS 空闲时间不可用（需要 pyobjc-framework-Quartz）")
                self._warned = True
            return 0.0

    def _poll_loop(self):
        while not self._stop_event.is_set():
            try:
                self._observe(self.idle_seconds)
            except Exception:
                logger.exception("macOS 空闲检测异常")
            self._stop_event.wait(self._poll_interval)

    def _observe(self, idle_time: float) -> None:
        if self._state == IdleState.ACTIVE and idle_time >= self._threshold:
            self._state = IdleState.IDLE
            self._idle_start_time = time.time() - idle_time
            self._on_state_change(IdleState.IDLE, idle_time)
        elif self._state == IdleState.IDLE and idle_time < self._threshold:
            idle_duration = (
                time.time() - self._idle_start_time if self._idle_start_time else 0
            )
            self._state = IdleState.ACTIVE
            self._idle_start_time = None
            self._on_state_change(IdleState.ACTIVE, idle_duration)

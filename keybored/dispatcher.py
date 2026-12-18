"""Background dispatch so browser startup never blocks the keyboard hook."""

from __future__ import annotations

import logging
import queue
import threading
from typing import Callable

from .browsers import launch_url
from .config import Shortcut

log = logging.getLogger(__name__)


class LaunchDispatcher:
    """A single worker thread that opens browser links in order."""

    def __init__(
        self,
        get_shortcut: Callable[[int], Shortcut | None],
        launcher: Callable[[str, str, str], object] = launch_url,
        on_error: Callable[[int, str], None] | None = None,
        on_success: Callable[[int], None] | None = None,
        max_queue: int = 64,
    ) -> None:
        self._get_shortcut = get_shortcut
        self._launcher = launcher
        self._on_error = on_error
        self._on_success = on_success
        self._queue: queue.Queue[int | None] = queue.Queue(maxsize=max_queue)
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._stopping = False

    @property
    def is_running(self) -> bool:
        with self._lock:
            return bool(self._thread and self._thread.is_alive() and not self._stopping)

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stopping = False
            self._thread = threading.Thread(
                target=self._run, name="KeyBoredLauncher", daemon=True
            )
            self._thread.start()

    def submit(self, key: int) -> bool:
        """Queue a key press without waiting. Returns False when it cannot be queued."""
        with self._lock:
            if self._stopping or not (self._thread and self._thread.is_alive()):
                return False
        try:
            self._queue.put_nowait(key)
        except queue.Full:
            log.warning("Launch queue is full; key %s was dropped", key)
            return False
        return True

    def stop(self, timeout: float = 3.0) -> None:
        with self._lock:
            thread = self._thread
            if thread is None:
                return
            self._stopping = True
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(None)
            except queue.Full:
                pass
        thread.join(timeout=timeout)
        with self._lock:
            if self._thread is thread and not thread.is_alive():
                self._thread = None

    def _run(self) -> None:
        while True:
            key = self._queue.get()
            if key is None:
                return
            try:
                self._handle(key)
            except Exception:
                log.exception("Unexpected launcher error for key %s", key)

    def _handle(self, key: int) -> None:
        try:
            shortcut = self._get_shortcut(key)
        except Exception as exc:
            log.exception("Could not read shortcut %s", key)
            self._report_error(key, f"KeyBored could not read this shortcut. Details: {exc}")
            return

        if shortcut is None:
            log.info("Numpad %s skipped: no shortcut configuration", key)
            return
        if not shortcut.enabled:
            log.info("Numpad %s skipped: shortcut is disabled", key)
            return
        if not shortcut.url:
            log.info("Numpad %s skipped: shortcut has no URL", key)
            return

        log.info(
            "Launching Numpad %s: %r in browser=%s path=%r url=%r",
            key,
            shortcut.name,
            shortcut.browser,
            shortcut.browser_path,
            shortcut.url,
        )
        try:
            self._launcher(shortcut.url, shortcut.browser, shortcut.browser_path)
        except Exception as exc:
            message = str(exc).strip() or "The selected browser could not be opened."
            log.warning(
                "Numpad %s launch failed (browser=%s): %s",
                key,
                shortcut.browser,
                message,
            )
            self._report_error(key, message)
            return

        if self._on_success is not None:
            try:
                self._on_success(key)
            except Exception:
                log.exception("Launch success callback failed")

    def _report_error(self, key: int, message: str) -> None:
        if self._on_error is None:
            return
        try:
            self._on_error(key, message)
        except Exception:
            log.exception("Launch error callback failed")

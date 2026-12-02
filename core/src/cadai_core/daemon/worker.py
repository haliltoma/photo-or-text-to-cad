"""Line work runs here, never on the event loop.

One run has at most one job in flight. The slot is *claimed* before a job is queued, so two
racing requests cannot both start (the loser gets 409), and released when the job ends.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import TypeVar

log = logging.getLogger("cadai_core.daemon")

T = TypeVar("T")


class LineWorker:
    def __init__(self, max_workers: int = 8) -> None:
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="line")
        self._busy: set[str] = set()
        self._lock = threading.Lock()

    def claim(self, run_id: str) -> bool:
        with self._lock:
            if run_id in self._busy:
                return False
            self._busy.add(run_id)
            return True

    def release(self, run_id: str) -> None:
        with self._lock:
            self._busy.discard(run_id)

    def is_busy(self, run_id: str) -> bool:
        with self._lock:
            return run_id in self._busy

    def busy_runs(self) -> frozenset[str]:
        with self._lock:
            return frozenset(self._busy)

    def submit_claimed(self, run_id: str, fn: Callable[[], T]) -> Future[T]:
        """Run ``fn`` on a worker thread; the claim on ``run_id`` is released when it ends."""

        def job() -> T:
            try:
                return fn()
            finally:
                self.release(run_id)

        try:
            future = self._pool.submit(job)
        except BaseException:
            self.release(run_id)
            raise
        future.add_done_callback(self._log_failure)
        return future

    @staticmethod
    def _log_failure(future: Future[object]) -> None:
        exc = future.exception()
        if exc is not None:
            log.error("line job failed: %s: %s", type(exc).__name__, exc)

    def shutdown(self) -> None:
        """Stop accepting work. Does not wait: a station in flight is recovered on restart."""
        self._pool.shutdown(wait=False, cancel_futures=True)

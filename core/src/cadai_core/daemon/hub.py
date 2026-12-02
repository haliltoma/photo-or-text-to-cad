"""Fan-out of engine events to async consumers (SSE streams, the 202 hand-shake).

The engine calls its sinks from worker threads while holding a lock, so ``_on_event`` only
copies the event into each subscriber's asyncio queue via ``call_soon_threadsafe``.
Because the engine persists before it publishes, a consumer that subscribes first and
replays the log second sees every event at least once (the stream de-duplicates by ``seq``).
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable
from typing import Any, Self

from cadai_core.contracts import Event

log = logging.getLogger("cadai_core.daemon")

QUEUE_LIMIT = 10_000
_CLOSED = object()


class Subscription:
    def __init__(self, hub: EventHub, run_id: str, loop: asyncio.AbstractEventLoop) -> None:
        self._hub, self.run_id, self._loop = hub, run_id, loop
        self.queue: asyncio.Queue[Any] = asyncio.Queue()
        #: Set when the consumer fell too far behind; it must reconnect with Last-Event-ID.
        self.overflowed = False

    def _push(self, item: Any) -> None:  # runs on the loop
        if self.overflowed:
            return
        if self.queue.qsize() >= QUEUE_LIMIT:
            self.overflowed = True
            self.queue.put_nowait(_CLOSED)
            self._hub._remove(self)
        else:
            self.queue.put_nowait(item)

    def _deliver(self, item: Any) -> bool:  # any thread
        try:
            self._loop.call_soon_threadsafe(self._push, item)
        except RuntimeError:  # the loop is gone
            return False
        return True

    @staticmethod
    def is_closed(item: object) -> bool:
        return item is _CLOSED

    def close(self) -> None:
        self._hub._remove(self)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class EventHub:
    def __init__(self, subscribe_engine: Callable[[Callable[[Event], None]], Callable[[], None]]):
        self._subs: set[Subscription] = set()
        self._lock = threading.Lock()
        self._closed = False
        self._unsubscribe = subscribe_engine(self._on_event)

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subs)

    def subscribe(self, run_id: str) -> Subscription:
        """Must be called from the event loop thread."""
        sub = Subscription(self, run_id, asyncio.get_running_loop())
        with self._lock:
            if self._closed:
                sub.queue.put_nowait(_CLOSED)
            else:
                self._subs.add(sub)
        return sub

    def _remove(self, sub: Subscription) -> None:
        with self._lock:
            self._subs.discard(sub)

    def _on_event(self, event: Event) -> None:
        with self._lock:
            targets = [s for s in self._subs if s.run_id == event.run_id]
        dead = [s for s in targets if not s._deliver(event)]
        for sub in dead:
            self._remove(sub)

    def close(self) -> None:
        """End every stream (daemon shutdown) and stop listening to the engine."""
        with self._lock:
            self._closed = True
            subs = list(self._subs)
            self._subs.clear()
        for sub in subs:
            sub._deliver(_CLOSED)
        self._unsubscribe()

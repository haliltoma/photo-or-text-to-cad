"""The ``ready`` flag of /v1/health: heavy libraries are imported off the serving path."""

from __future__ import annotations

import importlib
import logging
import threading
from collections.abc import Callable, Sequence

log = logging.getLogger("cadai_core.daemon")


class Readiness:
    """``start()`` loads ``modules`` on a background thread; ``ready`` flips when all loaded.

    With no modules the daemon is ready immediately. If a module fails to import the flag
    stays false and ``error`` says why (an honest "not ready" beats a daemon that fails later).
    """

    def __init__(
        self,
        modules: Sequence[str] = (),
        loader: Callable[[str], object] = importlib.import_module,
    ) -> None:
        self._modules = tuple(modules)
        self._loader = loader
        self._done = threading.Event()
        self._started = False
        self._lock = threading.Lock()
        self.error: str | None = None
        if not self._modules:
            self._done.set()

    @property
    def ready(self) -> bool:
        return self._done.is_set() and self.error is None

    def start(self) -> None:
        with self._lock:
            if self._started or self._done.is_set():
                return
            self._started = True
        threading.Thread(target=self._load, name="warmup", daemon=True).start()

    def wait(self, timeout: float | None = None) -> bool:
        self._done.wait(timeout)
        return self.ready

    def _load(self) -> None:
        try:
            for name in self._modules:
                self._loader(name)
        except Exception as exc:  # noqa: BLE001 - reported through ``error``
            self.error = f"{type(exc).__name__}: {exc}"
            log.error("warm-up failed: %s", self.error)
        finally:
            self._done.set()

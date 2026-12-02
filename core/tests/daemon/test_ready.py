"""The ``ready`` flag: heavy modules load off the serving path."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from cadai_core.daemon.ready import Readiness

from .conftest import Rig


def test_no_modules_means_ready_at_once() -> None:
    r = Readiness()
    assert r.ready and r.wait(0)


def test_health_flips_to_ready_when_the_loader_finishes(make_rig: Callable[..., Rig]) -> None:
    gate = threading.Event()
    loaded: list[str] = []

    def slow_loader(name: str) -> None:
        gate.wait(5)
        loaded.append(name)

    readiness = Readiness(["heavy_a", "heavy_b"], loader=slow_loader)
    rig = make_rig(readiness=readiness)  # entering the client runs the app lifespan
    assert rig.client.get("/v1/health").json()["ready"] is False
    # Serving works while the libraries are still loading.
    assert rig.client.get("/v1/projects").status_code == 200
    gate.set()
    assert readiness.wait(5)
    assert loaded == ["heavy_a", "heavy_b"]
    assert rig.client.get("/v1/health").json()["ready"] is True


def test_a_failing_import_keeps_ready_false_and_records_why() -> None:
    def loader(name: str) -> None:
        raise ImportError(f"no {name}")

    r = Readiness(["missing"], loader=loader)
    r.start()
    assert r.wait(5) is False
    assert r.ready is False and r.error is not None and "missing" in r.error


def test_start_is_idempotent() -> None:
    calls: list[str] = []
    r = Readiness(["m"], loader=calls.append)
    r.start()
    r.start()
    assert r.wait(5)
    time.sleep(0.05)
    assert calls == ["m"]


def test_default_loader_imports_real_modules() -> None:
    r = Readiness(["json", "decimal"])
    r.start()
    assert r.wait(5) is True

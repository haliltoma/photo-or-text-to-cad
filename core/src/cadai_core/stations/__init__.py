"""The real stations of the factory line and the registry that wires them together.

``build_real_line`` returns the eleven stations the engine needs. Stations 1 to 3 (INTAKE,
ANALYSIS, ROUTE) live in their own modules; they are imported when the line is built, so that
importing this package stays cheap (the daemon starts before any heavy library loads).
"""

from __future__ import annotations

import importlib
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from cadai_core.backends.api import (
    BuildResult,
    Feature,
    GeometryBackend,
    Measurements,
    RenderRequest,
)
from cadai_core.contracts import STATION_ORDER, StationId
from cadai_core.line.api import Station

__all__ = ["LazyGeometryBackend", "PrintEnv", "StationsUnavailable", "build_real_line", "print_env"]

_FRONT: tuple[tuple[StationId, str, str], ...] = (
    (StationId.INTAKE, "cadai_core.stations.intake", "IntakeStation"),
    (StationId.ANALYSIS, "cadai_core.stations.analysis", "AnalysisStation"),
    (StationId.ROUTE, "cadai_core.stations.route", "RouteStation"),
)


class StationsUnavailable(RuntimeError):
    """A station of the real line could not be imported."""


class PrintEnv:
    """What the print stations (8 to 10) and the daemon's print endpoints share.

    ``store`` holds the print setup and the calibrations under ``<data_dir>/print``;
    ``manager()`` is the slicer manager (``slicer_home``, default ``data_dir``), created on
    first use so the daemon starts without importing the slicer; ``slicer_provider()`` returns
    the active backend or raises ``SlicerNotReady``; ``analyzer`` is the printability library's
    ``analyze`` (None: imported from ``cadai_core.printability`` when first used).
    """

    def __init__(
        self,
        data_dir: Path,
        *,
        slicer_home: Path | None = None,
        analyzer: Callable[..., Any] | None = None,
        manager: Any = None,
        slice_timeout_s: float = 600.0,
    ) -> None:
        from .print_store import PrintStore

        self.data_dir = Path(data_dir)
        self.store = PrintStore(self.data_dir)
        self.analyzer = analyzer
        self.slice_timeout_s = slice_timeout_s
        self._home = Path(slicer_home) if slicer_home else self.data_dir
        self._manager = manager
        self._lock = threading.Lock()

    def manager(self) -> Any:
        with self._lock:
            if self._manager is None:
                from cadai_core.slicer import SlicerManager

                self._manager = SlicerManager(self._home)
            return self._manager

    def slicer_provider(self) -> Any:
        from ._print_io import manager_provider

        return manager_provider(self.manager())()


def print_env(data_dir: Path, **options: Any) -> PrintEnv:
    return PrintEnv(data_dir, **options)


class LazyGeometryBackend(GeometryBackend):
    """Builds the real backend on first use, so the daemon starts without importing it."""

    name = "build123d"
    capabilities: Mapping[str, bool] = {
        "step": True,
        "stl": True,
        "glb": True,
        "fillet": True,
        "shell": True,
        "features": True,
        "section_render": True,
    }

    def __init__(self, **backend_options: Any) -> None:
        self._options = backend_options
        self._backend: GeometryBackend | None = None

    @property
    def backend(self) -> GeometryBackend:
        if self._backend is None:
            from cadai_core.backends.build123d_backend import Build123dBackend

            self._backend = Build123dBackend(**self._options)
        return self._backend

    @property
    def sandbox(self) -> Any:
        return getattr(self.backend, "sandbox", None)

    @property
    def limited_acknowledged(self) -> bool:
        return bool(getattr(self.backend, "limited_acknowledged", False))

    def build(
        self,
        source: str,
        out_dir: Path,
        params: Mapping[str, float] | None = None,
        timeout_s: float = 120.0,
    ) -> BuildResult:
        return self.backend.build(source, out_dir, params, timeout_s)

    def measure(self, model: Path) -> Measurements:
        return self.backend.measure(model)

    def features(self, model: Path) -> tuple[Feature, ...]:
        return self.backend.features(model)

    def render(self, model: Path, out_png: Path, request: RenderRequest) -> Path:
        return self.backend.render(model, out_png, request)

    def render_sheet(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self.backend.render_sheet(*args, **kwargs)

    def to_glb(self, model: Path, out_glb: Path) -> Path:
        return self.backend.to_glb(model, out_glb)


def _front_stations(require_approval: bool) -> dict[StationId, Station]:
    out: dict[StationId, Station] = {}
    for sid, module, cls in _FRONT:
        try:
            klass = getattr(importlib.import_module(module), cls)
        except (ImportError, AttributeError) as exc:
            raise StationsUnavailable(
                f"station {sid.value!r} is not available: cannot import {cls} from {module} "
                f"({type(exc).__name__}: {exc})"
            ) from exc
        out[sid] = (
            klass(require_approval=require_approval) if sid is StationId.ANALYSIS else klass()
        )
    return out


def build_real_line(
    backend: GeometryBackend | None = None,
    *,
    require_approval: bool = True,
    timeout_s: float = 120.0,
    memory_mb: int | None = None,
    front: Mapping[StationId, Station] | None = None,
    print_env: PrintEnv | None = None,
) -> dict[StationId, Station]:
    """All eleven stations, in line order.

    ``backend``: the geometry backend. Without one a ``build123d`` backend is created on first
    use (``memory_mb`` is its sandbox memory limit; it cannot be combined with ``backend``).
    ``require_approval``: ANALYSIS asks the user to confirm the brief. ``timeout_s``: one script
    run. ``front``: replacement stations 1 to 3 (tests and tools); the default imports the real
    ones and raises ``StationsUnavailable`` if that fails.
    """
    from .build import BuildStation
    from .deliver import DeliverStation
    from .feedback import FeedbackStation
    from .numeric import NumericVerifyStation
    from .placeholders import NotYetStation, SkipUnlessMeshRoute
    from .printability import PrintabilityStation
    from .slice import SliceStation
    from .visual import VisualVerifyStation

    if backend is not None and memory_mb is not None:
        raise ValueError("memory_mb configures the default backend; pass it to your own instead")
    if backend is None:
        backend = LazyGeometryBackend(**({"memory_mb": memory_mb} if memory_mb else {}))
    stations: dict[StationId, Station] = (
        dict(front) if front is not None else _front_stations(require_approval)
    )
    stations |= {
        StationId.BUILD: BuildStation(backend, timeout_s=timeout_s),
        StationId.NUMERIC_VERIFY: NumericVerifyStation(),
        StationId.VISUAL_VERIFY: VisualVerifyStation(backend),
        StationId.MESH_PREP: SkipUnlessMeshRoute(),
        StationId.DELIVER: DeliverStation(),
    }
    if print_env is None:
        stations |= {
            sid: NotYetStation(sid)
            for sid in (StationId.PRINTABILITY, StationId.SLICE, StationId.FEEDBACK)
        }
    else:
        stations |= {
            StationId.PRINTABILITY: PrintabilityStation(
                print_env.slicer_provider, print_env.analyzer, store=print_env.store
            ),
            StationId.SLICE: SliceStation(
                print_env.slicer_provider, timeout_s=print_env.slice_timeout_s
            ),
            StationId.FEEDBACK: FeedbackStation(print_env.slicer_provider),
        }
    missing = [s.value for s in STATION_ORDER if s not in stations]
    if missing:
        raise StationsUnavailable(f"the line has no station for: {', '.join(missing)}")
    return {sid: stations[sid] for sid in STATION_ORDER}

"""The station registry, the placeholders and the lazy backend."""

from __future__ import annotations

import pytest

from cadai_core.backends.api import RenderRequest
from cadai_core.contracts import STATION_ORDER, Route, StationId
from cadai_core.stations import (
    LazyGeometryBackend,
    StationsUnavailable,
    build_real_line,
)
from cadai_core.stations.build import BuildStation
from cadai_core.stations.deliver import DeliverStation
from cadai_core.stations.numeric import NumericVerifyStation
from cadai_core.stations.placeholders import NotYetStation, SkipUnlessMeshRoute
from cadai_core.stations.visual import VisualVerifyStation

from ._y_support import GOLDEN, Rig, standin_front

S = StationId


def test_the_real_line_has_eleven_stations_in_order_each_with_its_own_id() -> None:
    line = build_real_line(front=standin_front())
    assert list(line) == list(STATION_ORDER)
    assert all(station.id is sid for sid, station in line.items())
    assert isinstance(line[S.BUILD], BuildStation)
    assert isinstance(line[S.NUMERIC_VERIFY], NumericVerifyStation)
    assert isinstance(line[S.VISUAL_VERIFY], VisualVerifyStation)
    assert isinstance(line[S.MESH_PREP], SkipUnlessMeshRoute)
    assert all(isinstance(line[s], NotYetStation) for s in (S.PRINTABILITY, S.SLICE, S.FEEDBACK))
    assert isinstance(line[S.DELIVER], DeliverStation)


def test_the_default_front_is_the_real_intake_analysis_and_route() -> None:
    line = build_real_line(require_approval=False)
    assert type(line[S.INTAKE]).__name__ == "IntakeStation"
    assert type(line[S.ANALYSIS]).__name__ == "AnalysisStation"
    assert line[S.ANALYSIS].require_approval is False
    assert type(line[S.ROUTE]).__name__ == "RouteStation"
    assert build_real_line()[S.ANALYSIS].require_approval is True


def test_a_missing_front_station_is_an_understandable_error(monkeypatch) -> None:
    import importlib

    real = importlib.import_module

    def broken(name: str, *a, **kw):
        if name == "cadai_core.stations.route":
            raise ImportError("No module named 'cadai_core.stations.route'")
        return real(name, *a, **kw)

    monkeypatch.setattr("cadai_core.stations.importlib.import_module", broken)
    with pytest.raises(
        StationsUnavailable, match=r"station 'route' is not available.*RouteStation"
    ):
        build_real_line()


def test_a_replacement_front_must_cover_the_first_three_stations() -> None:
    front = standin_front()
    del front[S.ROUTE]
    with pytest.raises(StationsUnavailable, match="route"):
        build_real_line(front=front)


def test_memory_limit_configures_only_the_default_backend(backend) -> None:
    with pytest.raises(ValueError, match="memory_mb"):
        build_real_line(backend, memory_mb=512, front=standin_front())
    line = build_real_line(memory_mb=512, front=standin_front())
    assert isinstance(line[S.BUILD]._backend, LazyGeometryBackend)
    assert line[S.BUILD]._backend._options == {"memory_mb": 512}


def test_the_backend_is_created_on_first_use_not_when_the_line_is_built() -> None:
    line = build_real_line(front=standin_front())
    lazy = line[S.BUILD]._backend
    assert lazy._backend is None
    assert lazy.sandbox is not None or lazy._backend is not None
    assert lazy._backend is not None  # touching the sandbox attribute created it, once
    first = lazy._backend
    assert lazy.backend is first


def test_building_the_line_does_not_import_the_geometry_kernel() -> None:
    import subprocess
    import sys

    code = (
        "import sys; from cadai_core.stations import build_real_line; "
        "from cadai_core.stations import build_real_line as b; "
        "from tests.stations._y_support import standin_front; b(front=standin_front()); "
        "print('build123d' in sys.modules)"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


def test_the_lazy_backend_really_builds_and_renders(tmp_path) -> None:
    lazy = LazyGeometryBackend()
    result = lazy.build(GOLDEN, tmp_path / "out", params={"hole_d": 5.0})
    assert result.ok, result.error
    png = lazy.render(
        __import__("pathlib").Path(result.files["stl"]),
        tmp_path / "v.png",
        RenderRequest(max_side_px=512),
    )
    assert png.stat().st_size > 1000
    assert lazy.measure(__import__("pathlib").Path(result.files["step"])).solids == 1


# --------------------------------------------------------------------------- placeholders


def test_mesh_prep_is_skipped_on_the_parametric_route_with_a_visible_reason(rig: Rig) -> None:
    rig.submit_source(GOLDEN)
    rig.advance()
    rig.submit_verdict()
    rig.advance()
    latest = rig.latest(S.MESH_PREP)
    assert rig.status(S.MESH_PREP) == "skipped"
    assert latest.skipped_reason == "Yalnızca mesh yolunda çalışır"
    for sid in (S.PRINTABILITY, S.SLICE, S.FEEDBACK):
        assert rig.status(sid) == "skipped"
        assert rig.latest(sid).skipped_reason == "Baskı ortamı yapılandırılmamış"


@pytest.mark.parametrize("route", [Route.IMAGE_TO_3D, Route.PHOTOGRAMMETRY, Route.EXISTING_FILE])
def test_mesh_prep_stops_the_line_on_mesh_routes_that_are_not_supported_yet(
    store, clock, backend, brief, route
) -> None:
    from cadai_core.line.engine import Engine  # noqa: F401
    from cadai_core.stations.placeholders import SkipUnlessMeshRoute

    class Ctx:
        class run:
            pass

    Ctx.run.route = route  # type: ignore[attr-defined]
    outcome = SkipUnlessMeshRoute().run(Ctx())  # type: ignore[arg-type]
    assert outcome.skipped_reason is None and outcome.gate is not None and not outcome.gate.passed
    check = outcome.gate.blocking[0]
    assert check.id == "mesh_prep.supported" and not check.waivable
    assert "henüz desteklenmiyor" in check.message and route.value in check.message


def test_an_undecided_route_does_not_slip_through_mesh_prep() -> None:
    class Ctx:
        class run:
            route = None

    outcome = SkipUnlessMeshRoute().run(Ctx())  # type: ignore[arg-type]
    assert outcome.gate is not None and not outcome.gate.passed

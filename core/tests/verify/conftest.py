"""Shared fixtures: real build123d builds, cached for the whole session and built in parallel."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import pytest

from cadai_core.backends.api import BuildResult
from cadai_core.backends.build123d_backend import Build123dBackend
from cadai_core.brief import (
    DesignBrief,
    Dim,
    Expectations,
    Hole,
    Parameter,
    Placement,
    PrintIntent,
    Section,
    Source,
    Wall,
)
from cadai_core.contracts import Route
from cadai_core.verify import suggest_expectations

from .families import FAMILIES, Family


@dataclass(frozen=True)
class Built:
    result: BuildResult
    stl: Path


class Models:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.backend = Build123dBackend()
        self._cache: dict[tuple, Built] = {}
        self._lock = threading.Lock()

    def build(self, key: str, source: str, params: dict | None = None) -> Built:
        k = (key, source, tuple(sorted((params or {}).items())))
        with self._lock:
            hit = self._cache.get(k)
        if hit is not None:
            return hit
        out = self.root / f"m{abs(hash(k)) % 10**10}"
        r = self.backend.build(source, out, params=params or None)
        assert r.ok, f"{key}: {r.error}"
        built = Built(r, Path(r.files["stl"]))
        with self._lock:
            self._cache[k] = built
        return built

    def family(self, fam: Family, mutation: str | None = None) -> Built:
        if mutation is None:
            return self.build(fam.name, fam.source)
        m = fam.mutations[mutation]
        return self.build(f"{fam.name}/{mutation}", fam.source + m.suffix, m.params)

    def prefetch(self) -> None:
        jobs = [(f, None) for f in FAMILIES.values()]
        jobs += [(f, name) for f in FAMILIES.values() for name in f.mutations]
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda j: self.family(*j), jobs))


@pytest.fixture(scope="session")
def models(tmp_path_factory) -> Models:
    return Models(tmp_path_factory.mktemp("verify-models"))


@pytest.fixture(scope="session")
def all_models(models: Models) -> Models:
    models.prefetch()
    return models


def _user(v: float, tol: float = 0.2) -> Dim:
    return Dim(value=v, tol=tol, source=Source.USER)


def make_brief(fam: Family, ref: Built, *, with_suggested: bool = True, **over) -> DesignBrief:
    """The brief of the CORRECT part: hand-written size/holes/walls, volume from the reference
    build, probe points and sections from ``suggest_expectations``."""
    r = ref.result
    assert r.measurements is not None
    sug = suggest_expectations(r.measurements, r.features, ref.stl) if with_suggested else {}
    values = {}
    import ast

    src = fam.source
    start = src.index("PARAMS = ")
    values = ast.literal_eval(src[start + len("PARAMS = ") : src.index("}", start) + 1])
    holes = tuple(
        Hole(
            id=h.id,
            diameter=_user(h.d),
            position=h.pos,
            axis=h.axis,
            through=h.depth is None,
            depth=_user(h.depth) if h.depth is not None else None,
        )
        for h in fam.holes
    )
    walls = tuple(Wall(id=i, origin=o, direction=d, thickness=_user(t)) for i, o, d, t in fam.walls)
    sections = tuple(Section(**s) for s in sug.get("sections", []))
    ex = Expectations(
        size=tuple(_user(v) for v in fam.size),  # type: ignore[arg-type]
        bbox_min=fam.bbox_min,
        volume_mm3=r.measurements.volume_mm3,
        holes=holes,
        solid_points=tuple(tuple(p) for p in sug.get("solid_points", [])),
        void_points=tuple(tuple(p) for p in sug.get("void_points", [])),
        sections=sections,
        walls=walls,
        min_wall_mm=fam.min_wall,
        **{"features_exhaustive": True, **over},  # the family briefs list every hole
    )
    return DesignBrief(
        title=fam.name,
        summary="Test parçası.",
        route=Route.PARAMETRIC,
        placement=Placement(description="alt köşe orijinde, Z yukarı"),
        parameters=tuple(
            Parameter(name=n, label=n, dim=_user(float(values[n]))) for n in fam.params_in_brief
        ),
        expectations=ex,
        intent=PrintIntent(purpose="test"),
    )


def failing_ids(gate) -> set[str]:
    from cadai_core.contracts import CheckStatus

    return {c.id for c in gate.checks if c.status is not CheckStatus.PASSED}


# ------------------------------------------------------------------ re-tessellation

#: (linear tolerance mm, angular tolerance rad) for the three STL fineness levels
TESS = {"coarse": (0.1, 0.35), "medium": (0.02, 0.15), "fine": (0.002, 0.05)}
_TESS_LOCK = threading.Lock()


def retessellate(built: Built, level: str, out_dir: Path) -> Path:
    """STL of the same STEP at another fineness (build123d in the test process)."""
    from build123d import export_stl, import_step

    tol, ang = TESS[level]
    out = out_dir / f"{Path(built.result.files['step']).parent.name}-{level}.stl"
    with _TESS_LOCK:
        if not out.exists():
            assert export_stl(import_step(built.result.files["step"]), str(out), tol, ang)
    return out


def status_map(gate) -> dict[str, str]:
    return {c.id: c.status.value for c in gate.checks}

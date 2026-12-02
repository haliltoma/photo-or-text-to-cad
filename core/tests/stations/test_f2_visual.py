"""The visual gate on the four parts of the line evaluation that it wrongly failed (11, 14, 20,
23): every mandatory checklist item is shown in a view that really sees its feature, and an
honest verdict (every item ok) completes the line. Real backend, real renders."""

from __future__ import annotations

import math
import os
import re
from pathlib import Path

import numpy as np
import pytest
import trimesh

from cadai_core.backends.api import BuildResult
from cadai_core.brief import (
    DesignBrief,
    Dim,
    Expectations,
    Hole,
    Placement,
    PrintIntent,
    Source,
)
from cadai_core.contracts import ArtifactKind, RunStatus, StationId
from cadai_core.stations import _views as V
from cadai_core.stations.visual import VisualVerifyStation, build_checklist, build_targets
from cadai_core.verify import suggest_expectations
from cadai_core.verify._mesh import load_clean, ray_hits

from ..backends import sources_f2 as F
from ._y_support import CachedBackend, Rig

S = StationId
#: Where the render sheets of the completed lines are copied for a human to look at (optional).
RENDER_DIR = os.environ.get("CADAI_F2_RENDER_DIR")


def _hole(i: str, pos, axis, d: float, *, through=True, depth=None) -> Hole:
    return Hole(
        id=i,
        diameter=Dim(value=d, source=Source.USER),
        position=pos,
        axis=axis,
        through=through,
        depth=Dim(value=depth, source=Source.USER) if depth else None,
    )


def _tilt(theta: float, phi: float):
    t, f = math.radians(theta), math.radians(phi)
    return (math.sin(t) * math.cos(f), math.sin(t) * math.sin(f), -math.cos(t))


_EL, _AZ = math.radians(-30), math.radians(15)

#: part -> (source, the holes an AI would write in the brief)
PARTS = {
    "11": (
        F.PIPE_ADAPTER,
        lambda: (
            _hole("bore", (0, 0, 34), (0, 0, -1), 12, through=False, depth=26),
            _hole("counterbore", (0, 0, 0), (0, 0, 1), 18, through=False, depth=8),
        ),
    ),
    "14": (
        F.FLUTED_KNOB,
        lambda: (_hole("dbore", (0, 0, 0), (0, 0, 1), 8, through=False, depth=12),),
    ),
    "20": (
        F.PIN_IN_PLACE,
        lambda: (
            _hole("mount1", (-15, 0, 10), (0, 0, -1), 3.4),
            _hole("mount2", (15, 0, 10), (0, 0, -1), 3.4),
            _hole("bore", (0, 0, 10), (0, 0, -1), 8.6),
        ),
    ),
    "23": (
        F.COMPOUND_ANGLE,
        lambda: (
            _hole("h1", (-16, -14, 30), _tilt(22, 40), 5),
            _hole("h2", (18, -16, 30), _tilt(28, 145), 5),
            _hole("h3", (-10, 15, 30), _tilt(16, -80), 5),
            _hole(
                "h4",
                (-25, -4, 24),
                (math.cos(_EL) * math.cos(_AZ), math.cos(_EL) * math.sin(_AZ), math.sin(_EL)),
                5,
            ),
        ),
    ),
}


@pytest.fixture(scope="module")
def backend_module(tmp_path_factory) -> CachedBackend:
    from cadai_core.backends.build123d_backend import Build123dBackend

    return CachedBackend(Build123dBackend(), tmp_path_factory.mktemp("f2-cache"))


@pytest.fixture(scope="module")
def built(backend_module, tmp_path_factory) -> dict[str, tuple[BuildResult, Path]]:
    out: dict[str, tuple[BuildResult, Path]] = {}
    for key, (source, _) in PARTS.items():
        r = backend_module.build(source, tmp_path_factory.mktemp(f"part{key}"))
        assert r.ok, (key, r.error)
        out[key] = (r, Path(r.files["stl"]))
    return out


def brief_of(key: str, built) -> DesignBrief:
    r, stl = built[key]
    ex = Expectations.model_validate(suggest_expectations(r.measurements, r.features, stl))
    ex = ex.model_copy(update={"holes": PARTS[key][1](), "void_points": (), "walls": ()})
    return DesignBrief(
        title=f"parca {key}",
        summary="Degerlendirme parcasi: ozet.",
        route="parametric",
        placement=Placement(description="on Z=0"),
        expectations=ex,
        intent=PrintIntent(purpose="deneme"),
    )


# --------------------------------------------------------------------------- independent sight


def _sees_mouth(mesh: trimesh.Trimesh, t: V.Target, toward) -> bool:
    """Geometry, not pixels: can a camera on the ``toward`` side see the opening of ``t``?
    Its mouth points (in the air) are free when no surface lies between them and the camera."""
    d = np.array(V.unit(toward))
    facing = V.dot(tuple(-c for c in (t.inward or (0, 0, 0))), tuple(d))
    if facing < V.MIN_FACING_COS:
        return False
    pts = np.array(t.mouth_probe()["points"], float)
    hits = ray_hits(mesh, pts + d * 1e-3, np.tile(d, (len(pts), 1)))
    return sum(1 for h in hits if len(h) == 0) / len(pts) >= V.MIN_SEEN_FRACTION


def _toward(name: str, targets: dict[str, V.Target]):
    if name in V.STANDARD:
        return V.STANDARD[name]
    if name.startswith("axis "):
        return targets[name.split()[1]].axis_view().toward  # type: ignore[union-attr]
    return None  # a cut


@pytest.mark.parametrize("key", list(PARTS))
def test_every_mandatory_item_is_shown_in_a_view_that_sees_it(key, built, backend_module) -> None:
    _, stl = built[key]
    brief = brief_of(key, built)
    clean = load_clean(stl)
    assert clean.usable
    targets = {t.key: t for t in build_targets(brief, clean.mesh)}
    plan = VisualVerifyStation(backend_module)._plan(stl, "sha-" + key, tuple(targets.values()))
    assert not plan.legacy
    checklist = build_checklist(brief, mesh=clean.mesh, plan=plan)
    by_view = {v.name: v for s in plan.sheets for v in s.views}
    print(f"\npart {key}: sheets {[[v.name for v in s.views] for s in plan.sheets]}")
    mandatory = 0
    for item in checklist:
        print(f"  {item.id}: required={item.required} where={item.where!r}")
        if not item.targets or not item.required:
            continue
        mandatory += 1
        for k in item.targets:
            names = [n for _, n in plan.refs[k]]
            assert names, f"{item.id}: target {k} has no view"
            seen = False
            for n in names:
                toward = _toward(n, targets)
                if toward is not None:
                    seen = seen or _sees_mouth(clean.mesh, targets[k], toward)
                else:  # a cut: its plane must contain the axis of the feature
                    normal = by_view[n].section[1]  # type: ignore[index]
                    axis = targets[k].inward
                    seen = seen or axis is None or abs(V.dot(normal, axis)) < 0.05
            assert seen, f"{item.id}/{k}: none of {names} shows it"
    assert mandatory >= 1


@pytest.mark.parametrize("key", list(PARTS))
def test_the_line_completes_on_an_honest_verdict(key, built, backend_module, store, clock) -> None:
    brief = brief_of(key, built)
    rig = Rig(store, clock, backend_module)
    rig.start(brief)
    run = rig.advance()
    while run.status.value == "waiting_user":
        run = rig.answer_questions()
    assert run.halted_at is S.BUILD, (run.halted_at, rig.latest(run.halted_at).gate)
    rig.submit_source(PARTS[key][0])
    run = rig.advance()
    assert run.halted_at is S.VISUAL_VERIFY and run.status is RunStatus.WAITING_AGENT, (
        run.halted_at,
        rig.latest(run.halted_at).gate if run.halted_at else None,
    )
    work = rig.latest(S.VISUAL_VERIFY).work[0]
    assert len(work.instructions) <= 1200
    renders = rig.artifacts(ArtifactKind.RENDER, S.VISUAL_VERIFY)
    for art in renders:
        assert max(art.meta["width"], art.meta["height"]) <= 1092
        assert art.id in work.instructions
    assert "…" not in work.instructions
    checklist = next(
        a
        for a in rig.artifacts(ArtifactKind.REPORT, S.VISUAL_VERIFY)
        if a.meta.get("role") == "visual_checklist"
    )
    assert checklist.id in work.instructions
    body = rig.read(checklist)
    for section in body.split("\n## ")[1:]:  # every mandatory feature item says where to look
        head = section.splitlines()[0]
        if re.match(r"(hole_count|holes_\w+|cavity)$", head):
            assert re.search(r"where: s\d+:", section), section
    rig.submit_verdict()
    run = rig.advance()
    assert run.status is RunStatus.COMPLETED, (run.halted_at, rig.latest(run.halted_at).gate)
    delivered = rig.store.run_dir(rig.rid) / "deliverables"
    assert any(p.suffix == ".stl" for p in delivered.iterdir())
    print(f"\npart {key} sheets: {[(a.meta['index'], a.meta['views']) for a in renders]}")
    if RENDER_DIR:
        out = Path(RENDER_DIR)
        out.mkdir(parents=True, exist_ok=True)
        for art in renders:
            (out / f"part{key}_sheet{art.meta['index']}_{art.meta['sheet']}.png").write_bytes(
                rig.store.artifact_path(rig.rid, art).read_bytes()
            )


# --------------------------------------------------------------------------- the delivered file

BENCH = Path(__file__).resolve().parents[3] / "bench"
#: (source, bench part id): parts whose delivered STL the independent referee judges
DELIVERED = {
    "28": (F.DIMPLED_SLEEVE, "28-dimpled-sleeve"),
    "14": (F.FLUTED_KNOB, "14-fluted-knob"),
}


@pytest.mark.parametrize("key", list(DELIVERED))
def test_the_delivered_stl_is_the_verified_one_and_the_referee_finds_it_watertight(
    key, backend_module, store, clock, tmp_path
) -> None:
    import hashlib
    import json
    import subprocess

    source, part_id = DELIVERED[key]
    r = backend_module.build(source, tmp_path / "b")
    assert r.ok, r.error
    stl = Path(r.files["stl"])
    ex = Expectations.model_validate(suggest_expectations(r.measurements, r.features, stl))
    ex = ex.model_copy(update={"holes": (), "void_points": (), "walls": ()})
    brief = DesignBrief(
        title=f"parca {key}",
        summary="Degerlendirme parcasi: ozet.",
        route="parametric",
        placement=Placement(description="on Z=0"),
        expectations=ex,
        intent=PrintIntent(purpose="deneme"),
    )
    rig = Rig(store, clock, backend_module)
    rig.start(brief)
    run = rig.advance()
    while run.status.value == "waiting_user":
        run = rig.answer_questions()
    rig.submit_source(source)
    run = rig.advance()
    assert run.halted_at is S.VISUAL_VERIFY, (run.halted_at, rig.latest(run.halted_at).gate)
    rig.submit_verdict()
    run = rig.advance()
    assert run.status is RunStatus.COMPLETED, (run.halted_at, rig.latest(run.halted_at).gate)
    checks = rig.checks(S.DELIVER)
    assert checks["deliver.mesh"].status.value == "passed"
    assert checks["deliver.traceable"].status.value == "passed"
    delivered = next((rig.store.run_dir(rig.rid) / "deliverables").glob("*.stl"))
    verified = next(a for a in rig.artifacts(ArtifactKind.STL, S.BUILD))
    assert hashlib.sha256(delivered.read_bytes()).hexdigest() == verified.sha256
    geometry = next(
        a for a in rig.artifacts(ArtifactKind.REPORT, S.BUILD) if a.meta.get("role") == "geometry"
    )
    clean = json.loads(rig.read(geometry))["mesh_clean"]
    assert clean["strict"] is True
    proc = subprocess.run(
        ["uv", "run", str(BENCH / "validate.py"), part_id, str(delivered)],
        capture_output=True,
        text=True,
        check=False,
    )
    verdict = json.loads(proc.stdout.strip().splitlines()[-1])
    print(f"\nreferee on the delivered STL of part {key}: {verdict['checks']}")
    assert verdict["checks"]["watertight"] == "pass", verdict
    if key == "28":
        assert clean["degenerate_dropped"] >= 30

"""Support code of the BUILD..DELIVER station tests: sources, briefs, stand-ins, a rig.

Kept out of conftest.py so that the daemon can import the stand-in line by name
(``--stations-factory tests.stations._y_support:standin_line``).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import threading
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from cadai_core.backends.api import (
    BuildResult,
    Feature,
    GeometryBackend,
    Measurements,
    RenderRequest,
)
from cadai_core.brief import (
    DesignBrief,
    Dim,
    Expectations,
    Parameter,
    Placement,
    PrintIntent,
    Source,
)
from cadai_core.contracts import (
    ArtifactKind,
    Check,
    CheckStatus,
    GateResult,
    Question,
    Route,
    Run,
    StationId,
    StationOutcome,
    WorkKind,
    WorkRequest,
)
from cadai_core.line.api import Station, StationContext
from cadai_core.line.engine import Engine
from cadai_core.stations import build_real_line
from cadai_core.stations.visual import build_checklist
from cadai_core.store import ProjectStore
from cadai_core.verify import suggest_expectations

S = StationId
GUIDES = Path(__file__).resolve().parents[2] / "src" / "cadai_core" / "guides"
APPROVE = "Onayla"


def guide_example() -> str:
    """The Python example of the model_source guide (it must build, see test_guides)."""
    text = (GUIDES / "model_source.md").read_text("utf-8")
    return re.search(r"```python\n(.*?)```", text, re.DOTALL).group(1)  # type: ignore[union-attr]


GOLDEN = guide_example()
#: The same part with one base hole 2.6 mm off in X.
SHIFTED = GOLDEN.replace("Pos(25, y, -1)", "Pos(27.6, y, -1)")
assert SHIFTED != GOLDEN
GOLDEN_PARAMS = {"base": 40.0, "depth": 30.0, "height": 40.0, "t": 3.0, "hole_d": 5.0}
#: Volume of the golden part: two boxes minus the shared corner minus two 5 mm base holes.
GOLDEN_VOLUME = 40 * 30 * 3 + 3 * 30 * 40 - 3 * 3 * 30 - 2 * math.pi * 2.5**2 * 3


# --------------------------------------------------------------------------- a cached real backend


class CachedBackend(GeometryBackend):
    """The real backend, with results cached across tests (the sandboxed builds are slow).

    A hit copies the files of the first run into the caller's directory; nothing is faked.
    """

    name = "build123d"
    capabilities: Mapping[str, bool] = {"step": True}

    def __init__(self, real: GeometryBackend, root: Path) -> None:
        self.real, self.root = real, root
        self._builds: dict[Any, BuildResult] = {}
        self._renders: dict[Any, Path] = {}
        self._sheets: dict[Any, Any] = {}
        self._lock = threading.Lock()
        self.build_calls = 0
        self.render_calls = 0

    @property
    def sandbox(self) -> Any:
        return getattr(self.real, "sandbox", None)

    @property
    def limited_acknowledged(self) -> bool:
        return bool(getattr(self.real, "limited_acknowledged", False))

    def build(self, source, out_dir, params=None, timeout_s=120.0) -> BuildResult:
        key = (source, tuple(sorted((params or {}).items())))
        with self._lock:
            self.build_calls += 1
            hit = self._builds.get(key)
            if hit is None:
                home = self.root / f"build-{len(self._builds)}"
                hit = self.real.build(source, home, params=params, timeout_s=timeout_s)
                self._builds[key] = hit
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        files = {}
        for k, v in hit.files.items():
            if Path(v).is_file():
                shutil.copyfile(v, out / Path(v).name)
                files[k] = str(out / Path(v).name)
        return hit.model_copy(update={"files": files})

    def measure(self, model: Path) -> Measurements:
        return self.real.measure(model)

    def features(self, model: Path) -> tuple[Feature, ...]:
        return self.real.features(model)

    def render(self, model: Path, out_png: Path, request: RenderRequest) -> Path:
        key = (Path(model).read_bytes().__hash__(), request.model_dump_json())
        with self._lock:
            self.render_calls += 1
            if key not in self._renders:
                home = self.root / f"render-{len(self._renders)}.png"
                self.real.render(model, home, request)
                self._renders[key] = home
            src = self._renders[key]
        Path(out_png).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, out_png)
        return Path(out_png)

    def render_sheet(self, model, out_png, views, **kw):
        """Cached custom-view render (probe answers and, when asked for, the picture)."""
        key = (
            hashlib.sha256(Path(model).read_bytes()).hexdigest(),
            json.dumps(
                [views, kw.get("probes"), kw.get("max_side_px"), kw.get("report_cell")],
                default=str,
                sort_keys=True,
            ),
            out_png is None,
        )
        with self._lock:
            self.render_calls += 1
            if key not in self._sheets:
                home = self.root / f"sheet-{len(self._sheets)}.png"
                data = self.real.render_sheet(model, None if out_png is None else home, views, **kw)
                self._sheets[key] = (data, home)
            data, src = self._sheets[key]
        if out_png is not None:
            Path(out_png).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, out_png)
        return data

    def to_glb(self, model: Path, out_glb: Path) -> Path:
        return self.real.to_glb(model, out_glb)


# --------------------------------------------------------------------------- the brief


def _user(v: float) -> Dim:
    return Dim(value=v, source=Source.USER)


def make_brief(built: BuildResult, stl: Path, *, title: str = "L braket") -> DesignBrief:
    """The brief of the golden part: parameters from PARAMS, expectations measured from the
    correct build (so the correct source passes and a deviating one is caught)."""
    assert built.ok and built.measurements is not None
    sug = suggest_expectations(built.measurements, built.features, stl)
    return DesignBrief(
        title=title,
        summary="40x30x40 mm L braket: 3 mm kalinlik, tabanda iki adet 5 mm delik.",
        route="parametric",
        placement=Placement(description="base on Z=0, min corner at the origin, wing along +Z"),
        parameters=tuple(
            Parameter(name=n, label=n, dim=_user(v)) for n, v in GOLDEN_PARAMS.items()
        ),
        expectations=Expectations.model_validate(sug),
        intent=PrintIntent(purpose="Duvara vidalanan L braket"),
    )


# --------------------------------------------------------------------------- stand-ins for 1 to 3


class StandInIntake(Station):
    id = S.INTAKE

    def run(self, ctx: StationContext) -> StationOutcome:
        ok = bool(ctx.inputs())
        check = Check(
            id="inputs.present",
            label="Girdi var",
            status=CheckStatus.PASSED if ok else CheckStatus.FAILED,
            message=None if ok else "girdi yok",
        )
        return StationOutcome(gate=GateResult(checks=(check,), summary="girdi"))


class StandInAnalysis(Station):
    """Asks for the brief, validates it, optionally asks the user to approve it."""

    id = S.ANALYSIS

    def __init__(self, require_approval: bool = False) -> None:
        self.require_approval = require_approval

    def run(self, ctx: StationContext) -> StationOutcome:
        sub = ctx.submission("design_brief")
        if sub is None:
            return StationOutcome(
                work=(
                    WorkRequest(
                        id="design_brief", kind=WorkKind.DESIGN_BRIEF, instructions="brief json"
                    ),
                )
            )
        text = ctx.artifact_path(sub).read_text("utf-8")
        brief = DesignBrief.model_validate_json(text)
        if self.require_approval and "standin_approve" not in ctx.answers:
            q = Question(id="standin_approve", text="Özet doğru mu?", options=(APPROVE,))
            return StationOutcome(questions=(q,))
        path = ctx.attempt_dir / "brief.json"
        path.write_text(brief.model_dump_json(indent=2), encoding="utf-8")
        art = ctx.add_artifact(path, ArtifactKind.DESIGN_BRIEF)
        check = Check(id="brief.ok", label="Özet", status=CheckStatus.PASSED)
        return StationOutcome(gate=GateResult(checks=(check,), summary="özet"), artifacts=(art,))


class StandInRoute(Station):
    id = S.ROUTE

    def run(self, ctx: StationContext) -> StationOutcome:
        ctx.set_route(Route.PARAMETRIC)
        check = Check(id="route.ok", label="Yol", status=CheckStatus.PASSED)
        return StationOutcome(gate=GateResult(checks=(check,), summary="yol"))


def standin_front(require_approval: bool = False) -> dict[StationId, Station]:
    return {
        S.INTAKE: StandInIntake(),
        S.ANALYSIS: StandInAnalysis(require_approval),
        S.ROUTE: StandInRoute(),
    }


def standin_line() -> dict[StationId, Station]:
    """Daemon factory: the real stations 4..11 behind stand-ins for 1..3 (needs no AI)."""
    return build_real_line(front=standin_front(require_approval=True))


# --------------------------------------------------------------------------- the rig


class Rig:
    """An engine with the real line (stations 4..11) on a temporary store."""

    def __init__(
        self,
        store: ProjectStore,
        clock: Any,
        backend: GeometryBackend,
        *,
        front: Mapping[StationId, Station] | None = None,
        require_approval: bool = False,
        timeout_s: float = 120.0,
        override: Mapping[StationId, Station] | None = None,
        real_front: bool = False,
    ) -> None:
        self.store = store
        if real_front:  # the INTAKE / ANALYSIS / ROUTE stations of the other agent
            self.stations = build_real_line(
                backend, timeout_s=timeout_s, require_approval=require_approval
            )
        else:
            self.stations = build_real_line(
                backend,
                timeout_s=timeout_s,
                front=front if front is not None else standin_front(require_approval),
            )
        self.stations.update(override or {})
        self.engine = Engine(store, self.stations, clock=clock)
        self.rid = self.engine.create_run(store.create_project("p").id).id
        self.brief: DesignBrief | None = None

    # -- inputs and AI work

    def add_text(self, text: str = "40 mm genişliğinde L braket, iki delikli") -> str:
        folder = self.store.run_dir(self.rid) / "inputs" / uuid.uuid4().hex[:12]
        folder.mkdir(parents=True)
        target = folder / "input.txt"
        target.write_text(text, encoding="utf-8")
        art = self.store.register_artifact(
            self.rid,
            target,
            ArtifactKind.INPUT_TEXT,
            S.INTAKE,
            1,
            {"input": True, "original_name": "input.txt"},
        )
        return art.id

    def add_image(self) -> str:
        import io

        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (64, 48), (180, 40, 40)).save(buf, "PNG")
        folder = self.store.run_dir(self.rid) / "inputs" / uuid.uuid4().hex[:12]
        folder.mkdir(parents=True)
        target = folder / "photo.png"
        target.write_bytes(buf.getvalue())
        art = self.store.register_artifact(
            self.rid,
            target,
            ArtifactKind.INPUT_IMAGE,
            S.INTAKE,
            1,
            {"input": True, "original_name": "photo.png"},
        )
        return art.id

    def start(self, brief: DesignBrief) -> None:
        """Text input and the brief, both before the first advance (R12 allows that)."""
        self.brief = brief
        self.add_text()
        self.engine.submit(self.rid, S.ANALYSIS, "design_brief", brief.model_dump_json())

    def submit_source(self, source: str) -> None:
        self.engine.submit(self.rid, S.BUILD, "model_source", source)

    def render_ids(self) -> list[str]:
        ids = []
        for a in self.store.get_artifacts(self.rid).values():
            if a.kind is ArtifactKind.RENDER and a.station is S.VISUAL_VERIFY:
                ids.append(a.meta["render_id"])
        return ids

    def verdict(
        self,
        *,
        bad: Mapping[str, str] | None = None,
        skip: tuple[str, ...] = (),
        matches: bool = True,
        issues: tuple[dict, ...] = (),
        render_id: str | None = None,
    ) -> str:
        """A JSON verdict for the latest render: every checklist item ok except ``bad``."""
        assert self.brief is not None
        bad = bad or {}
        ids = self._requested_ids() or [c.id for c in build_checklist(self.brief)]
        items = [
            {"item": i, "ok": i not in bad, "note": bad.get(i, "görüldü")}
            for i in ids
            if i not in skip
        ]
        return json.dumps(
            {
                "render_id": render_id or self.render_ids()[-1],
                "matches": matches,
                "items": items,
                "issues": list(issues),
            }
        )

    def _requested_ids(self) -> list[str]:
        """The item ids the visual station asked for in its last verdict request (the checklist
        it really built, with the model's own features), required ones first."""
        latest = self.latest(S.VISUAL_VERIFY)
        work = latest.work[0] if latest is not None and latest.work else None
        if work is None or work.id != "visual_verdict":
            return []
        out: list[str] = []
        for pattern in (r"Item ids[^:]*: ([^.]*)\.", r"Optional[^:]*: ([^.]*)\."):
            found = re.search(pattern, work.instructions)
            if found:
                out += [x.strip() for x in found.group(1).split(",") if x.strip()]
        return out

    def submit_verdict(self, **kw: Any) -> None:
        self.engine.submit(self.rid, S.VISUAL_VERIFY, "visual_verdict", self.verdict(**kw))

    # -- driving and reading

    def advance(self) -> Run:
        return self.engine.advance(self.rid)

    def answer_questions(self) -> Run:
        """Answer every open question with its first option (what 'Onayla' is for)."""
        qs = self.latest(self.run.halted_at).questions  # type: ignore[arg-type]
        return self.engine.answer(self.rid, {q.id: q.options[0] for q in qs})

    def drive_to_visual(self, source: str = GOLDEN) -> Run:
        """Brief approval, then the source: stops at the visual station's request."""
        run = self.advance()
        while run.status.value == "waiting_user":
            run = self.answer_questions()
        assert run.halted_at is S.BUILD and run.status.value == "waiting_agent", run.halted_at
        self.submit_source(source)
        return self.advance()

    @property
    def run(self) -> Run:
        return self.engine.get(self.rid)

    def status(self, sid: StationId) -> str:
        return self.run.station(sid).status.value

    def latest(self, sid: StationId):
        latest = self.run.station(sid).latest
        assert latest is not None
        return latest

    def checks(self, sid: StationId) -> dict[str, Check]:
        gate = self.latest(sid).gate
        assert gate is not None, f"{sid.value} has no gate: {self.latest(sid)}"
        return {c.id: c for c in gate.checks}

    def artifacts(self, kind: ArtifactKind, station: StationId | None = None):
        return [
            a
            for a in self.store.get_artifacts(self.rid).values()
            if a.kind is kind and (station is None or a.station is station)
        ]

    def read(self, art) -> str:
        return self.store.artifact_path(self.rid, art).read_text("utf-8")

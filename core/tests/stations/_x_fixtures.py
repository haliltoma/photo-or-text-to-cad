"""Fixtures and builders of the INTAKE / ANALYSIS / ROUTE tests (kept out of conftest.py)."""

from __future__ import annotations

import copy
import io
import json
import struct
import uuid
import zlib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from PIL import Image

from cadai_core.contracts import (
    ArtifactKind,
    Question,
    Run,
    StationId,
    StationStatus,
)
from cadai_core.line.engine import Engine
from cadai_core.line.fakes import build_line
from cadai_core.stations.analysis import AnalysisStation
from cadai_core.stations.intake import IntakeStation
from cadai_core.stations.route import RouteStation
from cadai_core.store import ProjectStore

S = StationId
WORK = "design_brief"


# --------------------------------------------------------------------------- brief builders


def dim(value: float, source: str = "user", **extra: Any) -> dict[str, Any]:
    return {"value": value, "source": source, **extra}


def plate(*, hole_source: str = "user", holes: int = 2) -> dict[str, Any]:
    """A valid, consistent 40x20x5 plate with ``holes`` through holes (as plain JSON)."""
    xs = (8, 32, 20, 14, 26)[:holes]
    hole_list = [
        {
            "id": f"h{i}",
            "diameter": dim(4.5, hole_source),
            "position": [x, 10, 5],
        }
        for i, x in enumerate(xs, 1)
    ]
    volume = 40 * 20 * 5 - holes * 3.141592653589793 * 2.25**2 * 5
    return {
        "schema_version": 1,
        "title": "Plaka 40x20x5",
        "summary": "40x20x5 mm plaka, boydan boya delikli.",
        "route": "parametric",
        "placement": {"description": "Plate on Z=0, min corner at the origin"},
        "expectations": {
            "size": [dim(40), dim(20), dim(5)],
            "bbox_min": [0, 0, 0],
            "volume_mm3": round(volume, 2),
            "holes": hole_list,
            "solid_points": [[20, 16, 2.5]],
            "void_points": [[x, 10, 2.5] for x in xs],
        },
        "intent": {"purpose": "Duvara vidalanan düz plaka"},
        "assumptions": ["Malzeme PLA"],
    }


def edit(brief: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """Deep copy with dotted-path changes: edit(b, **{"expectations.holes.0.diameter": dim(5)})."""
    out = copy.deepcopy(brief)
    for path, value in changes.items():
        node: Any = out
        parts = path.split(".")
        for part in parts[:-1]:
            node = node[int(part)] if isinstance(node, list) else node[part]
        last = parts[-1]
        if isinstance(node, list):
            node[int(last)] = value
        else:
            node[last] = value
    return out


def derived(brief: dict[str, Any]) -> dict[str, Any]:
    """The same brief with every ``user`` value marked ``derived`` (nothing to ask the user)."""
    import json

    return json.loads(json.dumps(brief).replace('"source": "user"', '"source": "derived"'))


def many_estimates(n: int) -> dict[str, Any]:
    """A plate whose ``n`` critical values are unconfirmed estimates (parameters)."""
    brief = plate()
    brief["parameters"] = [
        {"name": f"p{i}", "label": f"Parametre {i}", "dim": dim(1 + i, "inferred")}
        for i in range(n)
    ]
    return brief


# --------------------------------------------------------------------------- input builders


def png_bytes(width: int, height: int, fmt: str = "PNG") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), (200, 30, 30)).save(buf, fmt)
    return buf.getvalue()


def huge_png_header(width: int, height: int) -> bytes:
    """A PNG whose header claims a gigantic image; there is no pixel data at all."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")


class Rig:
    """An engine with the three real stations and fake neighbours, on a temporary store."""

    def __init__(self, store: ProjectStore, clock: Any, *, require_approval: bool = True) -> None:
        self.store = store
        stations = build_line()
        self.analysis = AnalysisStation(require_approval=require_approval)
        stations[S.INTAKE] = IntakeStation()  # type: ignore[assignment]
        stations[S.ANALYSIS] = self.analysis  # type: ignore[assignment]
        stations[S.ROUTE] = RouteStation()  # type: ignore[assignment]
        self.fakes = stations
        self.engine = Engine(store, stations, clock=clock)
        self.rid = self.engine.create_run(store.create_project("p").id).id

    # -- inputs

    def _add(self, name: str, data: bytes, kind: ArtifactKind) -> str:
        folder = self.store.run_dir(self.rid) / "inputs" / uuid.uuid4().hex[:12]
        folder.mkdir(parents=True)
        target = folder / name
        target.write_bytes(data)
        art = self.store.register_artifact(
            self.rid, target, kind, S.INTAKE, 1, {"input": True, "original_name": name}
        )
        return art.id

    def text(self, text: str = "Duvara asılan 40x20x5 mm plaka, iki adet Ø4,5 mm delikli") -> str:
        return self._add("input.txt", text.encode(), ArtifactKind.INPUT_TEXT)

    def image(self, name: str = "photo.png", data: bytes | None = None) -> str:
        return self._add(
            name, data if data is not None else png_bytes(400, 300), ArtifactKind.INPUT_IMAGE
        )

    def file(self, name: str, data: bytes) -> str:
        return self._add(name, data, ArtifactKind.INPUT_FILE)

    # -- driving

    def advance(self) -> Run:
        return self.engine.advance(self.rid)

    def submit(self, brief: Mapping[str, Any] | str) -> Run:
        content = brief if isinstance(brief, str) else json.dumps(brief)
        return self.engine.submit(self.rid, S.ANALYSIS, WORK, content)

    def submit_and_advance(self, brief: Mapping[str, Any] | str) -> Run:
        self.submit(brief)
        return self.advance()

    def answer(self, answers: Mapping[str, str]) -> Run:
        return self.engine.answer(self.rid, answers)

    # -- reading

    @property
    def run(self) -> Run:
        return self.engine.get(self.rid)

    def status(self, sid: StationId = S.ANALYSIS) -> StationStatus:
        return self.run.station(sid).status

    def questions(self) -> tuple[Question, ...]:
        latest = self.run.station(S.ANALYSIS).latest
        return latest.questions if latest else ()

    def instructions(self) -> str:
        latest = self.run.station(S.ANALYSIS).latest
        assert latest is not None and latest.work
        return latest.work[0].instructions

    def checks(self, sid: StationId = S.ANALYSIS) -> dict[str, Any]:
        latest = self.run.station(sid).latest
        assert latest is not None and latest.gate is not None
        return {c.id: c for c in latest.gate.checks}

    def brief_artifact(self) -> dict[str, Any]:
        arts = [
            a
            for a in self.store.get_artifacts(self.rid).values()
            if a.kind is ArtifactKind.DESIGN_BRIEF
        ]
        assert arts, "no design brief artifact"
        return json.loads(self.store.artifact_path(self.rid, arts[-1]).read_text())

    def read(self, path: Path) -> str:
        return path.read_text()


# --------------------------------------------------------------------------- engine-free context


class FakeCtx:
    """Just enough of ``StationContext`` to call ``Station.run`` directly (property tests)."""

    def __init__(self, root: Path, inputs: tuple[Any, ...] = ()) -> None:
        self.root = root
        self.answers: dict[str, str] = {}
        self.attempt = 1
        self._subs: dict[str, Any] = {}
        self._inputs = inputs
        self._count = 0
        self.routes: list[Any] = []
        self.added: list[Any] = []
        self.run = None  # the stations under test never read it

    @property
    def attempt_dir(self) -> Path:
        d = self.root / f"attempt{self.attempt}"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def next_attempt(self) -> None:
        self.attempt += 1

    def put_submission(self, work_id: str, content: str) -> None:
        self._count += 1
        path = self.root / f"sub-{work_id}-{self._count}.json"
        path.write_text(content)
        self._subs[work_id] = self._artifact(path, ArtifactKind.SUBMISSION)

    def put_text_input(self, text: str) -> None:
        """A text input the user wrote (what ``source: "user"`` values are checked against)."""
        self._count += 1
        path = self.root / f"input-{self._count}.txt"
        path.write_text(text, encoding="utf-8")
        self._inputs = (*self._inputs, self._artifact(path, ArtifactKind.INPUT_TEXT))

    def _artifact(self, path: Path, kind: ArtifactKind) -> Any:
        import hashlib

        from cadai_core.contracts import Artifact

        data = path.read_bytes()
        self._count += 1
        return Artifact(
            id=f"a_{self._count}",
            kind=kind,
            path=path.relative_to(self.root).as_posix(),
            sha256=hashlib.sha256(data).hexdigest(),
            size_bytes=len(data),
            station=S.ANALYSIS,
            attempt=self.attempt,
        )

    def submission(self, work_id: str) -> Any:
        return self._subs.get(work_id)

    def inputs(self) -> tuple[Any, ...]:
        return self._inputs

    def artifacts(self, kind: Any = None, station: Any = None) -> tuple[Any, ...]:
        return tuple(a for a in self.added if kind is None or a.kind is kind)

    def artifact_path(self, artifact: Any) -> Path:
        return self.root / artifact.path

    def add_artifact(self, path: Path, kind: ArtifactKind, meta: Any = None) -> Any:
        art = self._artifact(path, kind)
        self.added.append(art)
        return art

    def progress(self, message: str, fraction: float | None = None) -> None:
        return None

    def set_route(self, route: Any) -> None:
        self.routes.append(route)

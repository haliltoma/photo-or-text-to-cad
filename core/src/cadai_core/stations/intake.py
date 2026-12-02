"""Station 1, INTAKE: are the inputs there and readable?

It looks at what the user supplied (``ctx.inputs()``), never at what it means. Images are
judged by their header only (format and pixel size); nothing is decoded in full.
"""

from __future__ import annotations

import codecs
import json
import warnings
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image

from cadai_core.contracts import (
    Artifact,
    ArtifactKind,
    Check,
    CheckStatus,
    GateResult,
    Route,
    StationId,
    StationOutcome,
)
from cadai_core.line.api import Station, StationContext
from cadai_core.stations._text import CONFLICT_MSG
from cadai_core.stations._text import INTAKE_LABEL as L
from cadai_core.stations._text import INTAKE_MSG as M
from cadai_core.store import NotFoundError

MIN_IMAGE_SIDE = 256
TEXT_PROBE_BYTES = 1 << 20
TEXT_SUFFIXES = frozenset({".txt", ".md", ".json", ".csv"})
MESH_SUFFIXES = frozenset({".stl", ".obj", ".ply", ".3mf", ".glb"})
CAD_SUFFIXES = frozenset({".step", ".stp"})
DRAWING_SUFFIXES = frozenset({".dxf", ".svg", ".pdf"})
IMAGE_FORMATS = frozenset({"PNG", "JPEG", "WEBP", "GIF", "BMP", "TIFF", "MPO"})
_HEIF_BRANDS = frozenset(
    {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"hevm", b"hevs", b"mif1", b"msf1"}
)


@dataclass
class InputInfo:
    """What INTAKE learned about one input."""

    artifact: Artifact
    name: str
    category: str
    problem: str | None = None
    image_problem: str | None = None
    props: dict[str, Any] = field(default_factory=dict)

    @property
    def short_side(self) -> int | None:
        w, h = self.props.get("width"), self.props.get("height")
        return min(w, h) if isinstance(w, int) and isinstance(h, int) else None

    def report(self) -> dict[str, Any]:
        return {
            "id": self.artifact.id,
            "kind": self.artifact.kind.value,
            "name": self.name,
            "category": self.category,
            "size_bytes": self.artifact.size_bytes,
            "problem": self.problem or self.image_problem,
            **self.props,
        }


def _name(art: Artifact) -> str:
    return str(art.meta.get("original_name") or Path(art.path).name)


def category_of(art: Artifact) -> str:
    """text / image / mesh / cad / drawing / document."""
    if art.kind is ArtifactKind.INPUT_TEXT:
        return "text"
    if art.kind is ArtifactKind.INPUT_IMAGE:
        return "image"
    suffix = Path(_name(art)).suffix.lower()
    if suffix in MESH_SUFFIXES:
        return "mesh"
    if suffix in CAD_SUFFIXES:
        return "cad"
    if suffix in DRAWING_SUFFIXES:
        return "drawing"
    return "document"


def _read_text_problem(path: Path) -> tuple[str | None, dict[str, Any]]:
    """Check the first megabyte: UTF-8 and not blank. Returns (problem, props)."""
    decoder = codecs.getincrementaldecoder("utf-8")("strict")
    with path.open("rb") as fh:
        raw = fh.read(TEXT_PROBE_BYTES)
        more = bool(fh.read(1))
    try:
        text = decoder.decode(raw, final=not more)
    except UnicodeDecodeError:
        return M["why_not_utf8"], {}
    if not text.strip():
        return M["why_blank"], {}
    return None, {"chars": len(text.strip()) if not more else None}


def _image_header(path: Path) -> tuple[dict[str, Any], str | None]:
    """Format and size from the header only. Returns (props, problem)."""
    try:
        with path.open("rb") as fh:
            head = fh.read(16)
        if head[4:8] == b"ftyp" and head[8:12] in _HEIF_BRANDS:
            return {"format": "HEIC"}, None  # Pillow cannot open it; size stays unknown
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(path) as img:  # lazy: reads the header only
                fmt, (w, h) = img.format or "?", img.size
    except Image.DecompressionBombError:
        return {}, M["image_huge"]
    except Exception:  # noqa: BLE001 - any parser failure means "not a usable image"
        return {}, M["image_unreadable"]
    if fmt not in IMAGE_FORMATS:
        return {"format": fmt}, M["image_format"].format(format=fmt)
    if w < 1 or h < 1:
        return {"format": fmt}, M["image_dims"]
    return {"format": fmt, "width": w, "height": h}, None


def inspect_input(ctx: StationContext, art: Artifact) -> InputInfo:
    info = InputInfo(art, _name(art), category_of(art))
    try:
        path = ctx.artifact_path(art)
        size = path.stat().st_size
    except (FileNotFoundError, NotFoundError):
        info.problem = M["why_missing"]
        return info
    except Exception as exc:  # noqa: BLE001 - store or OS error: report, do not crash
        info.problem = M["why_io"].format(error=type(exc).__name__)
        return info
    if size == 0:
        info.problem = M["why_empty"]
        return info
    try:
        if info.category == "image":
            info.props, info.image_problem = _image_header(path)
        elif art.kind is ArtifactKind.INPUT_TEXT or path.suffix.lower() in TEXT_SUFFIXES:
            info.problem, info.props = _read_text_problem(path)
    except OSError as exc:
        info.problem = M["why_io"].format(error=type(exc).__name__)
    return info


def inspect_inputs(ctx: StationContext) -> tuple[InputInfo, ...]:
    return tuple(inspect_input(ctx, a) for a in ctx.inputs())


def category_counts(categories: Sequence[str]) -> dict[str, int]:
    return dict(Counter(categories))


@dataclass(frozen=True)
class RouteInputProblem:
    message: str
    #: True when the route cannot work with these inputs at all (not just a doubtful choice).
    blocking: bool


def route_input_problem(route: Route, categories: Sequence[str]) -> RouteInputProblem | None:
    """Does the route contradict the kind of inputs? None means they fit."""
    images = sum(1 for c in categories if c == "image")
    models = sum(1 for c in categories if c in ("mesh", "cad"))
    if route is Route.PARAMETRIC:
        if categories and all(c in ("mesh", "cad") for c in categories):
            return RouteInputProblem(CONFLICT_MSG["model_only"], blocking=False)
    elif route is Route.IMAGE_TO_3D and images < 1:
        return RouteInputProblem(CONFLICT_MSG["need_image"], blocking=True)
    elif route is Route.PHOTOGRAMMETRY and images < 2:
        return RouteInputProblem(CONFLICT_MSG["need_images"], blocking=True)
    elif route is Route.EXISTING_FILE and models < 1:
        return RouteInputProblem(CONFLICT_MSG["need_file"], blocking=True)
    return None


def _failed(cid: str, label: str, message: str, hint: str, *, required: bool = True) -> Check:
    return Check(
        id=cid,
        label=label,
        status=CheckStatus.FAILED,
        required=required,
        message=message,
        fix_hint=hint,
        fix_station=StationId.INTAKE,
    )


class IntakeStation(Station):
    id = StationId.INTAKE

    def run(self, ctx: StationContext) -> StationOutcome:
        infos = inspect_inputs(ctx)
        if not infos:
            gate = GateResult(
                checks=(_failed("inputs.present", L["present"], M["none"], M["none_hint"]),),
                summary=M["summary_fail"].format(n=1),
            )
            return StationOutcome(gate=gate)

        checks = [
            Check(
                id="inputs.present",
                label=L["present"],
                status=CheckStatus.PASSED,
                message=M["present_ok"].format(n=len(infos)),
            )
        ]
        bad = [i for i in infos if i.problem]
        if bad:
            checks.append(
                _failed(
                    "inputs.readable",
                    L["readable"],
                    "; ".join(M["unreadable"].format(name=i.name, why=i.problem) for i in bad),
                    M["unreadable_hint"],
                )
            )
        else:
            checks.append(
                Check(id="inputs.readable", label=L["readable"], status=CheckStatus.PASSED)
            )

        images = [i for i in infos if i.category == "image" and not i.problem]
        checks += self._image_checks(images)

        report = ctx.attempt_dir / "inputs.json"
        report.write_text(
            json.dumps({"inputs": [i.report() for i in infos]}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        artifact = ctx.add_artifact(report, ArtifactKind.REPORT, {"report": "inputs"})
        gate = GateResult(checks=tuple(checks), summary="")
        blocking = len(gate.blocking)
        summary = (
            M["summary_ok"].format(n=len(infos))
            if not blocking
            else M["summary_fail"].format(n=blocking)
        )
        return StationOutcome(
            gate=GateResult(checks=tuple(checks), summary=summary), artifacts=(artifact,)
        )

    @staticmethod
    def _image_checks(images: list[InputInfo]) -> list[Check]:
        if not images:
            return [
                Check(
                    id="inputs.images",
                    label=L["images"],
                    status=CheckStatus.PASSED,
                    message=M["images_none"],
                )
            ]
        broken = [i for i in images if i.image_problem]
        checks: list[Check] = []
        if broken:
            checks.append(
                _failed(
                    "inputs.images",
                    L["images"],
                    "; ".join(
                        M["image_bad"].format(name=i.name, why=i.image_problem) for i in broken
                    ),
                    M["image_hint"],
                )
            )
        else:
            checks.append(
                Check(
                    id="inputs.images",
                    label=L["images"],
                    status=CheckStatus.PASSED,
                    message=M["images_ok"].format(n=len(images)),
                )
            )
        usable = [i for i in images if not i.image_problem]
        small = [i for i in usable if i.short_side is not None and i.short_side < MIN_IMAGE_SIDE]
        unknown = [i for i in usable if i.short_side is None]
        if small:
            checks.append(
                _failed(
                    "inputs.images.small",
                    L["small"],
                    "; ".join(
                        M["small"].format(
                            name=i.name, short_side=i.short_side, minimum=MIN_IMAGE_SIDE
                        )
                        for i in small
                    ),
                    M["small_hint"],
                    required=False,
                )
            )
        elif unknown:
            checks.append(
                Check(
                    id="inputs.images.small",
                    label=L["small"],
                    status=CheckStatus.NOT_CHECKED,
                    required=False,
                    message="; ".join(M["small_unknown"].format(name=i.name) for i in unknown),
                )
            )
        elif usable:
            checks.append(
                Check(
                    id="inputs.images.small",
                    label=L["small"],
                    status=CheckStatus.PASSED,
                    required=False,
                    message=M["small_ok"],
                )
            )
        return checks

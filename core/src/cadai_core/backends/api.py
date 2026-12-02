"""Replaceable backends: geometry kernel, slicer, image-to-3D provider.

Stations talk to these interfaces only. Nothing printer-specific, slicer-specific or
provider-specific may leak past them (PRD K4, K9).

Conventions: millimetres, Z up, right-handed. Files are passed by path, never inline.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


Vec3 = tuple[float, float, float]


# --------------------------------------------------------------------------- geometry


class Measurements(_Model):
    volume_mm3: float
    area_mm2: float
    bbox_min: Vec3
    bbox_max: Vec3
    solids: int = Field(ge=0, description="Number of separate solid bodies")
    #: Result of meshing the solid and testing the mesh; None if not tested.
    mesh_watertight: bool | None = None
    center_of_mass: Vec3 | None = None


class Feature(_Model):
    """A recognisable feature for position checks (holes, bosses)."""

    kind: str  # "cylinder_hole", "cylinder_boss", "plane", ...
    origin: Vec3
    axis: Vec3 | None = None
    radius_mm: float | None = None
    depth_mm: float | None = None
    # --- compound-hole and slot facts (all optional; absent for older workers) ---------------
    #: Where the axis meets the OUTER surface the hole opens on (mouth chamfer, countersink or
    #: fillet ignored); for a step cylinder, where it meets the step it starts at.
    entry: Vec3 | None = None
    #: Unit axis direction from ``entry`` into the material.
    inward: Vec3 | None = None
    #: "none" | "chamfer" | "countersink" | "counterbore" | "fillet"; None: not analysed.
    mouth: str | None = None
    mouth_diameter: float | None = None
    mouth_depth: float | None = None
    #: Included cone angle of a chamfer / countersink, degrees.
    mouth_angle_deg: float | None = None
    #: Does the far end open on an outer surface (True), end in a floor or step (False)? None
    #: when the B-rep does not show it.
    through: bool | None = None
    #: Depth from ``entry`` to the far end of THIS bore (``depth_mm`` is only its cylinder part).
    hole_depth_mm: float | None = None
    #: Angular coverage of a cylinder in degrees (360 for a hole, about 180 for a slot end).
    span_deg: float | None = None
    #: How ``entry`` was found when that needed a choice, e.g. an oblique hole that leaves two
    #: faces at a corner ("the entry is on the face with the largest share of the rim").
    entry_note: str | None = None
    #: kind "slot": overall end-to-end length and the long direction (unit, in the entry plane).
    length_mm: float | None = None
    direction: Vec3 | None = None
    #: kind "rect_slot": ``"rect"``; the width is ``2 * radius_mm`` and ``corner_radius_mm`` is the
    #: radius of its quarter-round corners (0 for sharp ones). ``entry`` / ``inward`` /
    #: ``through`` / ``hole_depth_mm`` are None for a cut whose ends the B-rep does not show.
    shape: str | None = None
    corner_radius_mm: float | None = None


class BuildResult(_Model):
    ok: bool
    error: str | None = Field(default=None, description="Kernel or script error, trimmed")
    error_line: int | None = None
    measurements: Measurements | None = None
    features: tuple[Feature, ...] = ()
    #: Files written into out_dir, keyed by "source", "step", "stl", "glb", "3mf".
    files: dict[str, str] = Field(default_factory=dict)
    stdout_tail: str = ""
    duration_s: float = 0.0


class View(StrEnum):
    ISO = "iso"
    ISO_BACK = "iso_back"
    FRONT = "front"
    BACK = "back"
    LEFT = "left"
    RIGHT = "right"
    TOP = "top"
    BOTTOM = "bottom"


class CustomView(_Model):
    """A view that is not one of the named ``View``s: along an axis, a cut, a close-up."""

    #: Label drawn on the tile (and the key of the render report).
    name: str = Field(min_length=1, max_length=40)
    #: Direction from the model towards the camera (need not be a unit vector).
    direction: Vec3
    #: Screen-up hint; defaults to Z (or Y when looking along Z).
    up: Vec3 | None = None
    #: ``(point, normal)``: the half the normal points into is cut away and the cut is capped.
    section: tuple[Vec3, Vec3] | None = None
    #: ``(centre, half_extent_mm)``: frame this region instead of the whole model (close-up).
    focus: tuple[Vec3, float] | None = None


class RenderRequest(_Model):
    views: tuple[View, ...] = (View.ISO, View.FRONT, View.TOP, View.RIGHT)
    #: Views beyond the named ones; drawn after ``views`` on the same sheet. Backwards
    #: compatible: an old caller leaves it empty.
    custom_views: tuple[CustomView, ...] = ()
    #: Longest side of the single contact sheet image, in pixels (token budget, PRD 9.4).
    max_side_px: int = Field(default=1568, ge=256, le=2576)
    section_plane: tuple[Vec3, Vec3] | None = Field(
        default=None, description="(point, normal) for a cut view"
    )
    show_dimensions: bool = False


class GeometryBackend(ABC):
    """A CAD kernel that turns source into a verified solid."""

    name: str
    #: e.g. {"step": True, "fillet": True, "shell": True}
    capabilities: Mapping[str, bool]

    @abstractmethod
    def build(
        self,
        source: str,
        out_dir: Path,
        params: Mapping[str, float] | None = None,
        timeout_s: float = 120.0,
    ) -> BuildResult:
        """Run model source in a sandbox (no network, killable), export files, measure.

        Never raises for script errors: returns ok=False with the error. Raises only for
        infrastructure failures (sandbox could not start).
        """

    @abstractmethod
    def measure(self, model: Path) -> Measurements:
        """Measure an existing STEP/STL/3MF file."""

    @abstractmethod
    def features(self, model: Path) -> tuple[Feature, ...]:
        """Recognised features of a B-rep model. Empty for meshes."""

    @abstractmethod
    def render(self, model: Path, out_png: Path, request: RenderRequest) -> Path:
        """Render all requested views into ONE contact-sheet PNG, headless."""

    def render_sheet(
        self,
        model: Path,
        out_png: Path | None,
        views: Sequence[str | Mapping[str, Any]],
        *,
        max_side_px: int = 1092,
        probes: Sequence[Mapping[str, Any]] = (),
        report_cell: int | None = None,
        annotate: bool = True,
    ) -> dict[str, Any]:
        """Render named or custom views into one sheet and answer visibility ``probes``.

        A view is a name of ``View`` or ``{"label", "toward", "up"?, "section"?: [point,
        normal], "focus"?: [centre, half_extent]}``. A probe is ``{"id", "kind": "mouth" |
        "surface", "points": [[x, y, z], ...]}``; the answer is ``{"size", "visible", "ppm",
        "failed"}`` (``visible``: view -> probe -> ``[seen, total]``). With ``out_png=None``
        only the probes are answered.

        Optional: a backend that cannot probe leaves this as it is (it raises
        ``NotImplementedError``); callers use ``supports_render_sheet`` to find out and fall
        back to ``render`` with ``RenderRequest.custom_views``.
        """
        raise NotImplementedError(f"{type(self).__name__} does not implement render_sheet")

    @property
    def supports_render_sheet(self) -> bool:
        return type(self).render_sheet is not GeometryBackend.render_sheet

    @abstractmethod
    def to_glb(self, model: Path, out_glb: Path) -> Path:
        """Tessellate for the UI viewer."""


# --------------------------------------------------------------------------- slicer


class ProfileKind(StrEnum):
    MACHINE = "machine"
    FILAMENT = "filament"
    PROCESS = "process"


class ProfileRef(_Model):
    kind: ProfileKind
    vendor: str
    name: str


class ResolvedProfile(_Model):
    """A profile with its inheritance chain fully resolved to concrete values."""

    ref: ProfileRef
    values: dict[str, Any]
    chain: tuple[str, ...] = Field(description="Names from root ancestor to this profile")


class PrinterLimits(_Model):
    """Printer facts the printability station needs. Derived from profiles only."""

    build_volume_mm: Vec3
    nozzle_diameter_mm: float
    line_width_mm: float
    layer_height_mm: float
    bed_type: str


class SliceRequest(_Model):
    model: str = Field(description="Absolute path to STL/3MF/STEP")
    machine: ProfileRef
    filament: ProfileRef
    process: ProfileRef
    bed_type: str = Field(description="Slicer enum name; always explicit")
    #: Small, validated set of process overrides (PRD K12), e.g. {"brim_width": 5}.
    overrides: dict[str, Any] = Field(default_factory=dict)
    orientation_rpy_deg: Vec3 | None = None


class SliceReport(_Model):
    print_time_s: float
    filament_mm: float
    filament_g: float | None = None
    layers: int
    support_used: bool
    support_filament_mm: float | None = None
    warnings: tuple[str, ...] = ()
    #: Settings read back from the produced G-code itself.
    effective: dict[str, Any] = Field(default_factory=dict)


class SliceResult(_Model):
    ok: bool
    error: str | None = None
    gcode: str | None = None
    project_3mf: str | None = None
    report: SliceReport | None = None
    slicer_version: str = ""


class SettingMismatch(_Model):
    key: str
    expected: Any
    actual: Any


class SlicerBackend(ABC):
    name: str

    @abstractmethod
    def version(self) -> str: ...

    @abstractmethod
    def search_profiles(
        self, kind: ProfileKind, query: str = "", vendor: str | None = None, limit: int = 20
    ) -> tuple[ProfileRef, ...]: ...

    @abstractmethod
    def resolve(self, ref: ProfileRef) -> ResolvedProfile: ...

    @abstractmethod
    def compatible(
        self, machine: ProfileRef, filament: ProfileRef, process: ProfileRef
    ) -> bool: ...

    @abstractmethod
    def limits(self, machine: ProfileRef, process: ProfileRef) -> PrinterLimits: ...

    @abstractmethod
    def slice(self, request: SliceRequest, out_dir: Path, timeout_s: float = 600.0) -> SliceResult:
        """Slice headless. Never raises for slicer errors: returns ok=False."""

    @abstractmethod
    def verify(self, request: SliceRequest, result: SliceResult) -> tuple[SettingMismatch, ...]:
        """Compare G-code's effective settings with the resolved profiles + overrides.

        An empty tuple means the output matches. Exit code 0 alone proves nothing.
        """


# --------------------------------------------------------------------------- image to 3D


class ProviderTier(StrEnum):
    LOCAL_DRAFT = "local_draft"
    REMOTE_WORKER = "remote_worker"
    PHOTOGRAMMETRY = "photogrammetry"


class ProviderInfo(_Model):
    name: str
    tier: ProviderTier
    model: str
    license: str
    min_images: int = 1
    max_images: int = 1
    available: bool
    unavailable_reason: str | None = None
    typical_duration_s: float | None = None


class Image3DJob(_Model):
    images: tuple[str, ...] = Field(min_length=1, description="Absolute image paths")
    remove_background: bool = True
    quality: str = "default"
    seed: int | None = None


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Image3DStatus(_Model):
    job_id: str
    state: JobState
    progress: float | None = Field(default=None, ge=0, le=1)
    message: str | None = None
    poll_after_s: float = 5.0
    #: Set when SUCCEEDED. The mesh is unitless: scaling happens in MESH_PREP.
    mesh: str | None = None
    peak_memory_mb: float | None = None
    duration_s: float | None = None


class ImageTo3DProvider(ABC):
    @abstractmethod
    def info(self) -> ProviderInfo: ...

    @abstractmethod
    def submit(self, job: Image3DJob, out_dir: Path) -> str:
        """Start a job and return its id immediately."""

    @abstractmethod
    def status(self, job_id: str) -> Image3DStatus: ...

    @abstractmethod
    def cancel(self, job_id: str) -> None: ...


def pick_provider(
    providers: Sequence[ImageTo3DProvider], n_images: int, prefer: ProviderTier | None = None
) -> ImageTo3DProvider | None:
    """First available provider that accepts ``n_images``; ``prefer`` wins ties."""
    usable = [
        p
        for p in providers
        if (i := p.info()).available and i.min_images <= n_images <= i.max_images
    ]
    if prefer is not None:
        for p in usable:
            if p.info().tier is prefer:
                return p
    return usable[0] if usable else None

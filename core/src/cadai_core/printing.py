"""Print setup and printability contracts (phase 3).

Shared by the PRINTABILITY, SLICE and FEEDBACK stations, the MCP layer and the UI.

Design rules:

* Nothing here names a printer. The printer, material and process come only from slicer
  profiles (``ProfileRef``); every threshold a check uses is derived from the resolved
  profiles (``PrinterLimits``) or from the user's calibration values.
* A printability finding is a measured fact with a location, not an opinion. Whether it
  blocks the line is decided by its severity and is stated per finding.
* Setting changes are picked from a small closed set (``Suggestion``); nobody, human or
  AI, edits arbitrary slicer keys through the line (PRD K12).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cadai_core.backends.api import PrinterLimits, ProfileRef

PRINTING_SCHEMA_VERSION = 1

Vec3 = tuple[float, float, float]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# --------------------------------------------------------------------------- setup


class PrintSetup(_Model):
    """Which printer, material and process this run is sliced for.

    Chosen by the user (in the app) or proposed by the AI and confirmed by the user. The
    line never invents one: without a setup PRINTABILITY asks for it.
    """

    schema_version: int = PRINTING_SCHEMA_VERSION
    machine: ProfileRef
    filament: ProfileRef
    process: ProfileRef
    bed_type: str = Field(description="Slicer enum name, e.g. 'Textured PEI Plate'")
    #: True once the user has confirmed this setup for this run.
    confirmed: bool = False
    note: str | None = None


#: The conservative limits used until the user has MEASURED their own (and for any value an
#: unmeasured calibration carries: those are ignored).
CALIBRATION_DEFAULTS: dict[str, float] = {
    "max_overhang_deg": 45.0,
    "max_bridge_mm": 10.0,
    "min_clearance_mm": 0.3,
    "hole_shrink_mm": 0.0,
}
#: Sensible bounds for a measured value: a "calibration" of 85 degrees or a 200 mm bridge
#: would silence the checks that exist to catch exactly those prints.
OVERHANG_RANGE = (30.0, 60.0)
BRIDGE_RANGE = (5.0, 50.0)
CLEARANCE_RANGE = (0.1, 1.0)
SHRINK_RANGE = (-0.5, 0.5)


class Calibration(_Model):
    """User-measured limits of one printer + material; overrides the generic defaults.

    Bridging, overhang and clearance have no universal thresholds (research 05): these
    values come from calibration prints and are stored per (machine, filament). Only values
    marked ``measured`` count; an unmeasured calibration always carries the conservative
    defaults, whatever it was given, so a loose number never hides a finding.
    """

    machine: ProfileRef
    filament: ProfileRef
    max_overhang_deg: float = Field(
        default=45.0, ge=OVERHANG_RANGE[0], le=OVERHANG_RANGE[1], description="From vertical"
    )
    max_bridge_mm: float = Field(default=10.0, ge=BRIDGE_RANGE[0], le=BRIDGE_RANGE[1])
    min_clearance_mm: float = Field(default=0.3, ge=CLEARANCE_RANGE[0], le=CLEARANCE_RANGE[1])
    hole_shrink_mm: float = Field(default=0.0, ge=SHRINK_RANGE[0], le=SHRINK_RANGE[1])
    measured: bool = Field(default=False, description="False = generic defaults, not measured")

    @model_validator(mode="after")
    def _unmeasured_means_defaults(self) -> Calibration:
        if not self.measured:
            for name, default in CALIBRATION_DEFAULTS.items():
                if getattr(self, name) != default:
                    object.__setattr__(self, name, default)
        return self


# --------------------------------------------------------------------------- findings


class Severity(StrEnum):
    BLOCKING = "blocking"  # cannot be printed as is (does not fit, wall thinner than a line)
    NEEDS_SETTING = "needs_setting"  # printable if a listed setting is applied (support, brim)
    WARNING = "warning"  # will print, quality or strength may suffer
    INFO = "info"


class FindingKind(StrEnum):
    BUILD_VOLUME = "build_volume"
    THIN_WALL = "thin_wall"
    SMALL_FEATURE = "small_feature"
    OVERHANG = "overhang"
    BRIDGE = "bridge"
    FLOATING = "floating"  # island that starts in mid-air
    BED_CONTACT = "bed_contact"  # small or uneven first layer
    STABILITY = "stability"  # tall and narrow, likely to tip or wobble
    SMALL_HOLE = "small_hole"
    CLEARANCE = "clearance"
    LAYER_HEIGHT = "layer_height"
    WARPING = "warping"
    MESH = "mesh"


class Region(_Model):
    """Where a finding is, in the oriented model's coordinates (mm)."""

    center: Vec3
    size: Vec3
    #: Area (mm2) or length (mm) the finding measured, with its unit in ``measure_unit``.
    measure: float | None = None
    measure_unit: str | None = None


class Finding(_Model):
    id: str = Field(description="Stable id, e.g. 'overhang.2'")
    kind: FindingKind
    severity: Severity
    #: Measured value and the threshold it was compared with (same unit).
    value: float | None = None
    threshold: float | None = None
    unit: str | None = None
    regions: tuple[Region, ...] = Field(default=(), description="At most 8, largest first")
    message: str = Field(description="One sentence, numbers included, user's language")
    #: Ids of suggestions that would resolve or reduce this finding.
    suggestion_ids: tuple[str, ...] = ()
    #: Which method produced the number, for honesty about approximations.
    method: str = Field(description="e.g. 'mesh normals', 'ray thickness sampling'")
    approximate: bool = False


# --------------------------------------------------------------------------- orientation


class Orientation(_Model):
    """A rigid rotation that puts a chosen face on the bed (then the part is dropped to Z=0)."""

    rpy_deg: Vec3 = (0.0, 0.0, 0.0)
    label: str = Field(description="e.g. 'as modelled', 'large flat face down'")
    support_volume_mm3: float = Field(ge=0)
    overhang_area_mm2: float = Field(ge=0)
    bed_contact_mm2: float = Field(ge=0)
    height_mm: float = Field(gt=0)
    fits: bool
    #: Lower is better; comparable only within one report.
    score: float
    reason: str = Field(description="Why this rank, in one sentence")


# --------------------------------------------------------------------------- suggestions


class SuggestionKind(StrEnum):
    SETTING = "setting"  # one allowed slicer override
    ORIENTATION = "orientation"
    DESIGN = "design"  # a change to the model; goes back to BUILD (or ANALYSIS)
    CALIBRATE = "calibrate"


class Suggestion(_Model):
    id: str
    kind: SuggestionKind
    title: str
    why: str = Field(description="The measured finding(s) this answers")
    #: SETTING: {"key": allowed override key, "value": ...}. ORIENTATION: {"rpy_deg": [...]}.
    #: DESIGN: {"hint": text for the modeller, "station": "build" | "analysis"}.
    change: dict[str, Any] = Field(default_factory=dict)
    #: Expected effect, measured where possible ("support volume 2.1 cm3 -> 0").
    effect: str | None = None
    applied: bool = False


# --------------------------------------------------------------------------- reports


class PrintabilityReport(_Model):
    schema_version: int = PRINTING_SCHEMA_VERSION
    setup: PrintSetup
    limits: PrinterLimits
    calibration: Calibration
    orientations: tuple[Orientation, ...] = Field(description="Best first; at most 6")
    chosen: Orientation
    findings: tuple[Finding, ...] = ()
    suggestions: tuple[Suggestion, ...] = ()
    #: Overrides the line will hand to the slicer (only allowed keys), with their reasons.
    overrides: dict[str, Any] = Field(default_factory=dict)
    override_reasons: dict[str, str] = Field(default_factory=dict)

    @property
    def blocking(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.severity is Severity.BLOCKING)


class FeedbackDecision(StrEnum):
    ACCEPT = "accept"  # print as sliced
    APPLY = "apply"  # apply chosen suggestions and re-run from the right station
    STOP = "stop"


class FeedbackReport(_Model):
    """What the slice told us, turned into choices for the user."""

    schema_version: int = PRINTING_SCHEMA_VERSION
    print_time_s: float
    filament_g: float | None
    support_fraction: float = Field(ge=0, le=1, description="Support filament / total filament")
    suggestions: tuple[Suggestion, ...] = ()
    #: One paragraph the user can read at a glance.
    summary: str

"""The design brief: what the part must be, in numbers.

The ANALYSIS station turns the user's text, photos and files into a ``DesignBrief``.
Every later station works from it: BUILD models it, NUMERIC_VERIFY measures the result
against it, PRINTABILITY reads its print intent.

Two rules make the line trustworthy:

1. **Provenance.** Every number records where it came from. A value the AI inferred from
   a photo or guessed from context is not a fact: if it is ``critical`` and not
   ``confirmed``, the brief is not ready and ANALYSIS must ask the user.
2. **Verifiability.** A brief states expectations in a form a machine can check without
   knowing how the model was built: overall size, volume, features with positions, and
   probe points that must be solid or empty.

Conventions: millimetres, degrees, Z up, right-handed. The brief also fixes where the
part sits (``placement``) so absolute positions mean something.
"""

from __future__ import annotations

import math
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cadai_core.contracts import Question, Route

BRIEF_SCHEMA_VERSION = 1

Vec3 = tuple[float, float, float]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Source(StrEnum):
    USER = "user"  # the user stated it
    STANDARD = "standard"  # looked up from a named standard (e.g. ISO 273 clearance hole)
    DERIVED = "derived"  # computed from other values in the brief
    INFERRED = "inferred"  # estimated by the AI from a photo, sketch or context


class Dim(_Model):
    """A length (or angle) with tolerance and provenance."""

    value: float
    tol: float = Field(default=0.2, ge=0, description="Symmetric tolerance, same unit")
    #: "count" is a unitless whole number (pieces, teeth, repeats).
    unit: Literal["mm", "deg", "count"] = "mm"
    source: Source
    #: True once the user has seen and accepted the value. USER values are confirmed by
    #: definition; INFERRED values never are until the user says so.
    confirmed: bool = False
    #: Critical values decide fit or function; uncritical ones are cosmetic.
    critical: bool = True
    note: str | None = None

    @model_validator(mode="after")
    def _count_is_whole(self) -> Dim:
        if self.unit == "count" and (not float(self.value).is_integer() or self.value < 0):
            raise ValueError(f"a count must be a whole number >= 0, got {self.value}")
        return self

    @model_validator(mode="after")
    def _user_values_are_confirmed(self) -> Dim:
        if self.source is Source.USER and not self.confirmed:
            object.__setattr__(self, "confirmed", True)
        return self

    @property
    def needs_confirmation(self) -> bool:
        return self.critical and self.source is Source.INFERRED and not self.confirmed


class Parameter(_Model):
    """A named driving dimension, exposed as PARAMS[name] in the model source."""

    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    label: str
    dim: Dim


class Placement(_Model):
    """How the part sits in the world frame. Positions below are absolute in this frame."""

    description: str = Field(
        description="e.g. 'base plate on Z=0, centred on the origin in X and Y, long side along X'"
    )


class Mouth(_Model):
    """How a hole or slot opens on its entry face. The bore position is measured on the plane of
    the face the hole opens on (outer or inner, e.g. a screw-post top inside a tray): the mouth
    is described here and never moves the position."""

    kind: Literal["chamfer", "countersink", "counterbore", "fillet"]
    diameter: Dim | None = Field(
        default=None, description="Diameter of the opening at the surface (counterbore: its bore)"
    )
    depth: Dim | None = Field(default=None, description="Axial depth of the mouth")
    angle_deg: float | None = Field(
        default=None, gt=0, lt=180, description="Included cone angle (countersink, chamfer)"
    )

    @model_validator(mode="after")
    def _enough_to_check(self) -> Mouth:
        if self.kind == "counterbore" and (self.diameter is None or self.depth is None):
            raise ValueError("a counterbore mouth needs diameter and depth")
        if self.diameter is None and self.depth is None:
            raise ValueError(f"a {self.kind} mouth needs a diameter or a depth")
        return self


class Hole(_Model):
    id: str
    diameter: Dim
    position: Vec3 = Field(description="Centre of the hole at its entry face")
    #: Names of the parameters this position is computed from (optional, backward compatible).
    #: When the user changes one of them, ANALYSIS tells the AI to move this hole too.
    position_from: tuple[str, ...] = ()
    axis: Vec3 = (0.0, 0.0, -1.0)
    position_tol: float = Field(default=0.2, ge=0)
    through: bool = True
    depth: Dim | None = None
    #: Free text for countersink / counterbore / thread details the modeller needs.
    detail: str | None = None
    #: Chamfer / countersink / counterbore / rim fillet at the entry. Optional.
    mouth: Mouth | None = None

    @model_validator(mode="after")
    def _blind_needs_depth(self) -> Hole:
        if not self.through and self.depth is None:
            raise ValueError(f"hole {self.id!r}: a blind hole needs a depth")
        return self


class Slot(_Model):
    """A slot or window. ``shape`` "oblong" (default): two half circles joined by flats. Give
    EITHER ``centers`` (the two arc centres at the entry face) OR ``position`` + ``direction`` +
    ``length``. ``shape`` "rect": a rectangular cut (vent window, pocket) bounded by plane faces;
    always ``position`` + ``direction`` + ``length``; ``corner_radius`` rounds its corners."""

    id: str
    #: "oblong" (round ends, the default) or "rect" (flat ends; sharp or rounded corners).
    shape: Literal["oblong", "rect"] = "oblong"
    width: Dim
    #: Overall end-to-end length (both rounded ends included).
    length: Dim | None = None
    centers: tuple[Vec3, Vec3] | None = None
    position: Vec3 | None = Field(default=None, description="Slot centre at the entry face")
    direction: Vec3 | None = Field(default=None, description="Long direction in the entry plane")
    axis: Vec3 = (0.0, 0.0, -1.0)
    position_tol: float = Field(default=0.2, ge=0)
    through: bool = True
    depth: Dim | None = None
    mouth: Mouth | None = None
    position_from: tuple[str, ...] = ()
    #: Radius of the rounded corners of a rect slot (None: sharp). Rect only.
    corner_radius: Dim | None = None

    @model_validator(mode="after")
    def _complete(self) -> Slot:
        if not self.through and self.depth is None:
            raise ValueError(f"slot {self.id!r}: a blind slot needs a depth")
        if self.shape == "rect":
            if self.centers is not None:
                raise ValueError(
                    f"slot {self.id!r}: a rect slot takes position + direction + length, not centers"
                )
            if self.length is not None and self.length.value < self.width.value - 1e-9:
                raise ValueError(
                    f"slot {self.id!r}: length is the long side, so it cannot be less than the "
                    "width; swap them and turn the direction"
                )
            if self.corner_radius is not None and (
                self.corner_radius.value * 2 >= self.width.value - 1e-9
            ):
                raise ValueError(
                    f"slot {self.id!r}: corner_radius must be less than half the width "
                    "(otherwise the ends are round: use shape 'oblong')"
                )
        elif self.corner_radius is not None:
            raise ValueError(f"slot {self.id!r}: corner_radius belongs to shape 'rect'")
        if self.centers is not None:
            if math.dist(*self.centers) < 1e-6:
                raise ValueError(f"slot {self.id!r}: the two centres coincide; use a hole")
            return self
        if self.position is None or self.direction is None or self.length is None:
            raise ValueError(f"slot {self.id!r}: give centers, or position + direction + length")
        if math.hypot(*self.direction) < 1e-9:
            raise ValueError(f"slot {self.id!r}: direction is a zero vector")
        return self

    @property
    def centre_point(self) -> Vec3:
        if self.centers is not None:
            a, b = self.centers
            return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2)
        assert self.position is not None
        return self.position

    @property
    def long_direction(self) -> Vec3:
        if self.centers is not None:
            a, b = self.centers
            v = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        else:
            assert self.direction is not None
            v = self.direction
        n = math.hypot(*v)
        return (v[0] / n, v[1] / n, v[2] / n)

    @property
    def overall_length(self) -> float:
        if self.length is not None:
            return self.length.value
        assert self.centers is not None
        return math.dist(*self.centers) + self.width.value


class Section(_Model):
    """Cross-section area at a plane: catches wrong wall thickness, radii, diameters."""

    id: str
    point: Vec3
    normal: Vec3
    area_mm2: float = Field(gt=0)
    tol_rel: float = Field(default=0.03, gt=0, le=0.5)


class Wall(_Model):
    """Material thickness along a ray from a surface point."""

    id: str
    origin: Vec3
    direction: Vec3
    thickness: Dim


class Expectations(_Model):
    """Machine-checkable facts about the finished solid. All optional except size."""

    size: tuple[Dim, Dim, Dim] = Field(description="Overall extent along X, Y, Z")
    bbox_min: Vec3 | None = Field(default=None, description="Absolute, if placement fixes it")
    volume_mm3: float | None = Field(default=None, gt=0)
    volume_tol_rel: float = Field(default=0.02, gt=0, le=0.5)
    solids: int = Field(default=1, ge=1, description="Separate bodies in the result")
    holes: tuple[Hole, ...] = ()
    slots: tuple[Slot, ...] = ()
    #: True: the holes[] and slots[] list EVERY full round hole of the part, so an unlisted
    #: one is a defect (blocking). False: an unlisted hole is only a warning.
    features_exhaustive: bool = False
    #: Points that must be inside material / in empty space (holes, pockets, cavities).
    #: Keep them at least 0.5 mm from any surface.
    solid_points: tuple[Vec3, ...] = ()
    void_points: tuple[Vec3, ...] = ()
    sections: tuple[Section, ...] = ()
    walls: tuple[Wall, ...] = ()
    min_wall_mm: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _unique_ids(self) -> Expectations:
        ids = (
            [h.id for h in self.holes]
            + [s.id for s in self.slots]
            + [s.id for s in self.sections]
            + [w.id for w in self.walls]
        )
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate feature ids in expectations")
        return self


class FitKind(StrEnum):
    NONE = "none"
    CLEARANCE = "clearance"  # parts slide or drop in
    SNAP = "snap"
    PRESS = "press"


class PrintIntent(_Model):
    """What the part is for, as far as printing choices depend on it."""

    purpose: str = Field(description="One sentence: what the part does")
    load: str | None = Field(default=None, description="Direction and kind of load, if any")
    fit: FitKind = FitKind.NONE
    mates_with: str | None = Field(default=None, description="What it attaches to or holds")
    material_hint: str | None = None
    appearance_matters: bool = False
    #: Faces that must be flat on the bed or must stay support-free, in the user's words.
    orientation_notes: str | None = None


def mouth_dims(m: Mouth | None) -> list[tuple[str, Dim]]:
    if m is None:
        return []
    return [(k, d) for k, d in (("diameter", m.diameter), ("depth", m.depth)) if d is not None]


class DesignBrief(_Model):
    schema_version: int = BRIEF_SCHEMA_VERSION
    title: str
    summary: str = Field(description="Two or three sentences a person can check at a glance")
    route: Route
    placement: Placement
    parameters: tuple[Parameter, ...] = ()
    expectations: Expectations
    intent: PrintIntent
    #: Things assumed without asking; shown to the user, never hidden.
    assumptions: tuple[str, ...] = ()
    #: Questions still open. A brief with open questions is not ready.
    open_questions: tuple[Question, ...] = ()

    @model_validator(mode="after")
    def _parameters_are_consistent(self) -> DesignBrief:
        names = [p.name for p in self.parameters]
        if len(names) != len(set(names)):
            raise ValueError("duplicate parameter names")
        known = set(names)
        for h in (*self.expectations.holes, *self.expectations.slots):
            unknown = [n for n in h.position_from if n not in known]
            if unknown:
                raise ValueError(
                    f"hole/slot {h.id!r}: position_from names unknown parameter(s) {unknown}; "
                    "use names from parameters[]"
                )
        return self

    def unconfirmed(self) -> tuple[str, ...]:
        """Paths of critical values the AI inferred and the user has not confirmed."""
        out: list[str] = []
        for p in self.parameters:
            if p.dim.needs_confirmation:
                out.append(f"parameters.{p.name}")
        for axis, d in zip("xyz", self.expectations.size, strict=True):
            if d.needs_confirmation:
                out.append(f"size.{axis}")
        for h in self.expectations.holes:
            if h.diameter.needs_confirmation:
                out.append(f"holes.{h.id}.diameter")
            if h.depth is not None and h.depth.needs_confirmation:
                out.append(f"holes.{h.id}.depth")
            for k, d in mouth_dims(h.mouth):
                if d.needs_confirmation:
                    out.append(f"holes.{h.id}.mouth.{k}")
        for sl in self.expectations.slots:
            if sl.width.needs_confirmation:
                out.append(f"slots.{sl.id}.width")
            if sl.length is not None and sl.length.needs_confirmation:
                out.append(f"slots.{sl.id}.length")
            if sl.depth is not None and sl.depth.needs_confirmation:
                out.append(f"slots.{sl.id}.depth")
            if sl.corner_radius is not None and sl.corner_radius.needs_confirmation:
                out.append(f"slots.{sl.id}.corner_radius")
        for w in self.expectations.walls:
            if w.thickness.needs_confirmation:
                out.append(f"walls.{w.id}.thickness")
        return tuple(out)

    @property
    def ready(self) -> bool:
        """True when BUILD may start: nothing open, nothing critical left unconfirmed."""
        return not self.open_questions and not self.unconfirmed()

"""Part families for the numeric-verification tests: parametric build123d sources, the brief
that describes the correct part, and the corruptions ("bozma") a wrong model would show.

Every family is chiral (asymmetric holes) so a mirrored model is a real error. Coordinates
are millimetres, Z up, the part's lower corner at the origin unless stated.
"""

from __future__ import annotations

from dataclasses import dataclass, field

HEAD = """
from build123d import *
MIN3 = (Align.MIN, Align.MIN, Align.MIN)
CC = (Align.CENTER, Align.CENTER, Align.CENTER)
"""

PLATE = (
    HEAD
    + """
PARAMS = {"length": 60.0, "width": 40.0, "thick": 5.0, "d1": 6.0, "d2": 5.0, "d3": 4.0,
          "h1_dx": 0.0, "skip3": 0, "extra": 0}
def drill(part, x, y, d):
    return part - Pos(x, y, 0) * Cylinder(d / 2, 100)
p = Box(PARAMS["length"], PARAMS["width"], PARAMS["thick"], align=MIN3)
p = drill(p, 10 + PARAMS["h1_dx"], 10, PARAMS["d1"])
p = drill(p, 50, 10, PARAMS["d2"])
if not PARAMS["skip3"]:
    p = drill(p, 15, 30, PARAMS["d3"])
if PARAMS["extra"]:
    p = drill(p, 30, 20, 3.0)
result = p
"""
)

L_BRACKET = (
    HEAD
    + """
PARAMS = {"base": 40.0, "depth": 30.0, "height": 40.0, "t": 3.0, "d_base": 5.0, "d_wall": 4.0,
          "hb_dx": 0.0, "skip_wall": 0, "extra": 0}
t = PARAMS["t"]
p = Box(PARAMS["base"], PARAMS["depth"], t, align=MIN3) + Box(t, PARAMS["depth"], PARAMS["height"], align=MIN3)
p -= Pos(25 + PARAMS["hb_dx"], 8, 0) * Cylinder(PARAMS["d_base"] / 2, 50)
if not PARAMS["skip_wall"]:
    p -= Pos(0, 15, 25) * Rot(0, 90, 0) * Cylinder(PARAMS["d_wall"] / 2, 20)
if PARAMS["extra"]:
    p -= Pos(32, 22, 0) * Cylinder(1.5, 50)
result = p
"""
)

SHELL_BOX = (
    HEAD
    + """
PARAMS = {"w": 40.0, "d": 30.0, "h": 20.0, "wall": 1.2, "hole_d": 4.0, "hole_dx": 0.0, "extra": 0}
b = Box(PARAMS["w"], PARAMS["d"], PARAMS["h"], align=MIN3)
top = b.faces().sort_by(Axis.Z)[-1]
p = offset(b, amount=-PARAMS["wall"], openings=top)
p -= Pos(12 + PARAMS["hole_dx"], 0, 10) * Rot(90, 0, 0) * Cylinder(PARAMS["hole_d"] / 2, 10)
if PARAMS["extra"]:
    p -= Pos(28, 30, 10) * Rot(90, 0, 0) * Cylinder(1.5, 10)
result = p
"""
)

REVOLVED = (
    HEAD
    + """
PARAMS = {"r_out": 15.0, "r_neck": 8.0, "r_bore": 4.0, "h1": 10.0, "h2": 22.0,
          "hole_d": 3.0, "hole_depth": 3.0, "hole_z": 16.0, "extra": 0}
pts = [(PARAMS["r_bore"], 0), (PARAMS["r_out"], 0), (PARAMS["r_out"], PARAMS["h1"]),
       (PARAMS["r_neck"], PARAMS["h1"]), (PARAMS["r_neck"], PARAMS["h2"]), (PARAMS["r_bore"], PARAMS["h2"])]
with BuildPart() as bp:
    with BuildSketch(Plane.XZ):
        Polygon(*pts, align=None)
    revolve(axis=Axis.Z)
p = bp.part
p -= Pos(PARAMS["r_neck"] - PARAMS["hole_depth"] + 4, 0, PARAMS["hole_z"]) * Rot(0, 90, 0) * Cylinder(PARAMS["hole_d"] / 2, 8)
if PARAMS["extra"]:
    p -= Pos(0, PARAMS["r_out"] - 3 + 4, 5) * Rot(90, 0, 0) * Cylinder(1.5, 8)
result = p
"""
)

FILLETED = (
    HEAD
    + """
PARAMS = {"w": 20.0, "d": 16.0, "h": 10.0, "r": 1.0, "d1": 4.0, "d2": 3.0, "h1_dx": 0.0, "extra": 0}
b = Box(PARAMS["w"], PARAMS["d"], PARAMS["h"], align=MIN3)
p = fillet(b.edges().filter_by(Axis.Z), PARAMS["r"])
p -= Pos(6 + PARAMS["h1_dx"], 5, 0) * Cylinder(PARAMS["d1"] / 2, 50)
p -= Pos(14, 11, 0) * Cylinder(PARAMS["d2"] / 2, 50)
if PARAMS["extra"]:
    p -= Pos(10, 8, 0) * Cylinder(1.0, 50)
result = p
"""
)

POCKET = (
    HEAD
    + """
PARAMS = {"l": 40.0, "w": 30.0, "h": 15.0, "pocket_d": 6.0, "d1": 5.0, "d2": 4.0, "h1_dx": 0.0, "extra": 0}
h = PARAMS["h"]
p = Box(PARAMS["l"], PARAMS["w"], h, align=MIN3)
p -= Pos(10, 10, h - PARAMS["pocket_d"]) * Box(20, 10, PARAMS["pocket_d"] + 1, align=MIN3)
p -= Pos(6 + PARAMS["h1_dx"], 24, 0) * Cylinder(PARAMS["d1"] / 2, 50)
p -= Pos(34, 6, 0) * Cylinder(PARAMS["d2"] / 2, 50)
if PARAMS["extra"]:
    p -= Pos(20, 25, 0) * Cylinder(1.5, 50)
result = p
"""
)

BLIND = (
    HEAD
    + """
PARAMS = {"a": 30.0, "b": 30.0, "c": 20.0, "d1": 5.0, "depth1": 12.0, "d2": 4.0, "depth2": 8.0,
          "h1_dx": 0.0, "extra": 0}
c = PARAMS["c"]
p = Box(PARAMS["a"], PARAMS["b"], c, align=MIN3)
p -= Pos(10 + PARAMS["h1_dx"], 10, c - PARAMS["depth1"]) * Cylinder(PARAMS["d1"] / 2, PARAMS["depth1"] + 5, align=(Align.CENTER, Align.CENTER, Align.MIN))
p -= Pos(PARAMS["a"] - PARAMS["depth2"], 22, 10) * Rot(0, 90, 0) * Cylinder(PARAMS["d2"] / 2, PARAMS["depth2"] + 5, align=(Align.CENTER, Align.CENTER, Align.MIN))
if PARAMS["extra"]:
    p -= Pos(20, 20, c - 5) * Cylinder(1.5, 10, align=(Align.CENTER, Align.CENTER, Align.MIN))
result = p
"""
)

SPHERE = (
    HEAD
    + """
PARAMS = {"l": 30.0, "w": 20.0, "h": 10.0, "r": 8.0, "d1": 4.0, "d2": 3.0, "h1_dx": 0.0, "extra": 0}
p = Box(PARAMS["l"], PARAMS["w"], PARAMS["h"], align=MIN3) + Pos(10, 10, PARAMS["h"]) * Sphere(PARAMS["r"])
p -= Pos(24 + PARAMS["h1_dx"], 5, 0) * Cylinder(PARAMS["d1"] / 2, 50)
p -= Pos(24, 15, 0) * Cylinder(PARAMS["d2"] / 2, 50)
if PARAMS["extra"]:
    p -= Pos(27, 10, 0) * Cylinder(1.0, 50)
result = p
"""
)

# generic corruptions applied to the source after the model is built
SUFFIX_SHIFT = "\nresult = Pos(5, 0, 0) * result\n"
SUFFIX_MIRROR = "\nresult = mirror(result, Plane.YZ.offset(result.bounding_box().center().X))\n"
SUFFIX_TWO_SOLIDS = "\nresult = Compound([result, Pos(-30, -30, 0) * Box(4, 4, 4)])\n"


@dataclass(frozen=True)
class HoleSpec:
    id: str
    d: float
    pos: tuple[float, float, float]
    axis: tuple[float, float, float] = (0.0, 0.0, -1.0)
    depth: float | None = None  # None: through


@dataclass(frozen=True)
class Mut:
    """One corruption: parameter overrides and/or a source suffix, and which checks must fail.

    ``expect`` lists id prefixes; the cell is caught if any failing check id starts with one.
    """

    expect: tuple[str, ...]
    params: dict[str, float] = field(default_factory=dict)
    suffix: str = ""
    #: Set when the corruption is known to slip through: the test is xfail(strict=True).
    blind: str | None = None


@dataclass(frozen=True)
class Family:
    name: str
    source: str
    size: tuple[float, float, float]
    bbox_min: tuple[float, float, float]
    holes: tuple[HoleSpec, ...]
    mutations: dict[str, Mut]
    params_in_brief: tuple[str, ...] = ()
    walls: tuple[tuple[str, tuple, tuple, float], ...] = ()
    min_wall: float | None = None


def _generic(size_param: str, size_value: float, hole_ids: tuple[str, ...], *, shift_param: str):
    return {
        "size_2pct": Mut(("size.x",), {size_param: round(size_value * 1.02, 4)}),
        "shifted_5mm": Mut(("bbox.min",), suffix=SUFFIX_SHIFT),
        "mirrored": Mut(("hole.", "solid.", "void.", "section."), suffix=SUFFIX_MIRROR),
        "two_solids": Mut(("solids",), suffix=SUFFIX_TWO_SOLIDS),
        "hole_shifted_0.5": Mut((f"hole.{hole_ids[0]}.position",), {shift_param: 0.5}),
        "extra_hole": Mut(("holes.extra",), {"extra": 1}),
    }


def _d(first_hole: str, param: str, value: float) -> Mut:
    return Mut((f"hole.{first_hole}.diameter",), {param: value})


FAMILIES: dict[str, Family] = {}


def _add(f: Family) -> None:
    FAMILIES[f.name] = f


_add(
    Family(
        "plate",
        PLATE,
        (60, 40, 5),
        (0, 0, 0),
        (
            HoleSpec("1", 6, (10, 10, 5)),
            HoleSpec("2", 5, (50, 10, 5)),
            HoleSpec("3", 4, (15, 30, 5)),
        ),
        {
            **_generic("length", 60.0, ("1",), shift_param="h1_dx"),
            "hole_d_plus_0.4": _d("1", "d1", 6.4),
            "hole_missing": Mut(("hole.3.",), {"skip3": 1}),
        },
        params_in_brief=("length", "width", "thick", "d1", "d2", "d3"),
    )
)
_add(
    Family(
        "l_bracket",
        L_BRACKET,
        (40, 30, 40),
        (0, 0, 0),
        (
            HoleSpec("1", 5, (25, 8, 3)),
            HoleSpec("2", 4, (3, 15, 25), axis=(-1.0, 0.0, 0.0)),
        ),
        {
            **_generic("base", 40.0, ("1",), shift_param="hb_dx"),
            "hole_d_plus_0.4": _d("1", "d_base", 5.4),
            "hole_missing": Mut(("hole.2.",), {"skip_wall": 1}),
        },
        params_in_brief=("base", "depth", "height", "t", "d_base", "d_wall"),
    )
)
_add(
    Family(
        "shell_box",
        SHELL_BOX,
        (40, 30, 20),
        (0, 0, 0),
        (HoleSpec("1", 4, (12, 0, 10), axis=(0.0, 1.0, 0.0)),),
        {
            **_generic("w", 40.0, ("1",), shift_param="hole_dx"),
            "hole_d_plus_0.4": _d("1", "hole_d", 4.4),
            "wall_1.6_not_1.2": Mut(("wall.", "volume", "section."), {"wall": 1.6}),
        },
        params_in_brief=("w", "d", "h", "wall", "hole_d"),
        walls=(
            ("front", (30, 0, 10), (0, 1, 0), 1.2),
            ("floor", (20, 15, 0), (0, 0, 1), 1.2),
        ),
        min_wall=1.0,
    )
)
_add(
    Family(
        "revolved",
        REVOLVED,
        (30, 30, 22),
        (-15, -15, 0),
        (
            HoleSpec("1", 8, (0, 0, 22)),
            HoleSpec("2", 3, (8, 0, 16), axis=(-1.0, 0.0, 0.0), depth=3.0),
        ),
        {
            **_generic("r_out", 15.0, ("2",), shift_param="hole_z"),
            "hole_shifted_0.5": Mut(("hole.2.position",), {"hole_z": 16.5}),
            "hole_d_plus_0.4": _d("2", "hole_d", 3.4),
            "bore_d_plus_0.4": _d("1", "r_bore", 4.2),
            "blind_depth_2_not_3": Mut(("hole.2.depth",), {"hole_depth": 2.0}),
        },
        params_in_brief=("r_out", "r_neck", "r_bore", "h1", "h2", "hole_d", "hole_depth"),
    )
)
_add(
    Family(
        "filleted",
        FILLETED,
        (20, 16, 10),
        (0, 0, 0),
        (HoleSpec("1", 4, (6, 5, 10)), HoleSpec("2", 3, (14, 11, 10))),
        {
            **_generic("w", 20.0, ("1",), shift_param="h1_dx"),
            "hole_d_plus_0.4": _d("1", "d1", 4.4),
            "fillet_r2_not_r1": Mut(("section.", "solid.", "void.", "volume"), {"r": 2.0}),
        },
        params_in_brief=("w", "d", "h", "r", "d1", "d2"),
    )
)
_add(
    Family(
        "pocket_block",
        POCKET,
        (40, 30, 15),
        (0, 0, 0),
        (HoleSpec("1", 5, (6, 24, 15)), HoleSpec("2", 4, (34, 6, 15))),
        {
            **_generic("l", 40.0, ("1",), shift_param="h1_dx"),
            "hole_d_plus_0.4": _d("1", "d1", 5.4),
            "pocket_1mm_too_deep": Mut(
                ("section.", "void.", "solid.", "volume"), {"pocket_d": 7.0}
            ),
        },
        params_in_brief=("l", "w", "h", "pocket_d", "d1", "d2"),
    )
)
_add(
    Family(
        "blind_holes",
        BLIND,
        (30, 30, 20),
        (0, 0, 0),
        (
            HoleSpec("1", 5, (10, 10, 20), depth=12.0),
            HoleSpec("2", 4, (30, 22, 10), axis=(-1.0, 0.0, 0.0), depth=8.0),
        ),
        {
            **_generic("a", 30.0, ("1",), shift_param="h1_dx"),
            "hole_d_plus_0.4": _d("1", "d1", 5.4),
            "blind_depth_14_not_12": Mut(("hole.1.depth",), {"depth1": 14.0}),
            "blind_depth_6_not_8": Mut(("hole.2.depth",), {"depth2": 6.0}),
        },
        params_in_brief=("a", "b", "c", "d1", "depth1", "d2", "depth2"),
    )
)
_add(
    Family(
        "sphere_dome",
        SPHERE,
        (30, 20, 18),
        (0, 0, 0),
        (HoleSpec("1", 4, (24, 5, 10)), HoleSpec("2", 3, (24, 15, 10))),
        {
            **_generic("l", 30.0, ("1",), shift_param="h1_dx"),
            "hole_d_plus_0.4": _d("1", "d1", 4.4),
            "dome_r_9_not_8": Mut(("size.z", "volume", "section.", "solid.", "void."), {"r": 9.0}),
        },
        params_in_brief=("l", "w", "h", "r", "d1", "d2"),
    )
)

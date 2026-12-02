"""The "cavity" checklist item and the section sheet need a really enclosed void.

A void point in the open space of an L bracket (inside its bounding box, closed from no side
but two) is not a cavity. A shell box, a pocketed block and a brief with ``walls`` are.
"""

from __future__ import annotations

import numpy as np
import pytest
import trimesh

from cadai_core.brief import DesignBrief, Dim, Expectations, Placement, PrintIntent, Source, Wall
from cadai_core.contracts import ArtifactKind
from cadai_core.stations.visual import build_checklist, cavity_anchor, enclosure_count

from ._y_support import Rig
from .test_visual import V, at_visual


def _box(lo, hi) -> trimesh.Trimesh:
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    m = trimesh.creation.box(extents=hi - lo)
    m.apply_translation((lo + hi) / 2)
    return m


def _solid(*boxes) -> trimesh.Trimesh:
    """Touching (not overlapping) boxes: enough for ray queries, which only see surfaces."""
    return trimesh.util.concatenate([_box(lo, hi) for lo, hi in boxes])


# 40 x 30 x 40 L bracket: base plate 3 thick, wing 3 thick along +Z at x 0..3
L_BRACKET = _solid(((0, 0, 0), (40, 30, 3)), ((0, 0, 3), (3, 30, 40)))
# 30 cube shell, walls 2 thick: six slabs around a closed 26 mm cavity
SHELL = _solid(
    ((0, 0, 0), (30, 30, 2)),
    ((0, 0, 28), (30, 30, 30)),
    ((0, 0, 2), (2, 30, 28)),
    ((28, 0, 2), (30, 30, 28)),
    ((2, 0, 2), (28, 2, 28)),
    ((2, 28, 2), (28, 30, 28)),
)
# 40 x 40 x 20 block with a 20 x 20 pocket from the top, floor 5 thick (open to +Z only)
POCKET = _solid(
    ((0, 0, 0), (40, 40, 5)),
    ((0, 0, 5), (10, 40, 20)),
    ((30, 0, 5), (40, 40, 20)),
    ((10, 0, 5), (30, 10, 20)),
    ((10, 30, 5), (30, 40, 20)),
)


def _brief(void_points, walls=()) -> DesignBrief:
    size = tuple(Dim(value=v, source=Source.USER) for v in (40, 30, 40))
    ex = Expectations(size=size, void_points=tuple(void_points), walls=tuple(walls))
    return DesignBrief(
        title="Parça",
        summary="s",
        route="parametric",
        placement=Placement(description="at the origin"),
        expectations=ex,
        intent=PrintIntent(purpose="p"),
    )


def _ids(brief: DesignBrief, mesh) -> list[str]:
    return [c.id for c in build_checklist(brief, mesh=mesh)]


def test_the_open_space_between_the_wings_of_an_l_bracket_is_not_a_cavity() -> None:
    brief = _brief([(20.0, 15.0, 20.0)])
    assert enclosure_count(L_BRACKET, (20.0, 15.0, 20.0)) == 2
    assert "cavity" not in _ids(brief, L_BRACKET)
    assert cavity_anchor(brief, L_BRACKET) is None


def test_the_void_of_a_shell_box_is_a_cavity() -> None:
    brief = _brief([(15.0, 15.0, 15.0)])
    assert enclosure_count(SHELL, (15.0, 15.0, 15.0)) == 6
    assert "cavity" in _ids(brief, SHELL)
    assert cavity_anchor(brief, SHELL) == (15.0, 15.0, 15.0)


def test_a_pocket_open_to_one_side_is_a_cavity() -> None:
    brief = _brief([(20.0, 20.0, 10.0)])
    assert enclosure_count(POCKET, (20.0, 20.0, 10.0)) == 5
    assert "cavity" in _ids(brief, POCKET)


def test_a_hole_probe_is_never_a_cavity_even_though_material_surrounds_it() -> None:
    from cadai_core.brief import Hole

    hole = Hole(id="h1", diameter=Dim(value=6, source=Source.USER), position=(20.0, 20.0, 5.0))
    brief = _brief([(20.0, 20.0, 2.5)])
    brief = brief.model_copy(
        update={"expectations": brief.expectations.model_copy(update={"holes": (hole,)})}
    )
    # a probe inside a drilled hole of the pocket floor: 4 sides material, but it is a hole
    assert "cavity" not in _ids(brief, POCKET)


def test_walls_in_the_brief_always_mean_a_cavity_item() -> None:
    wall = Wall(
        id="w1",
        origin=(1.0, 15.0, 15.0),
        direction=(1.0, 0.0, 0.0),
        thickness=Dim(value=3, source=Source.USER),
    )
    brief = _brief([], walls=[wall])
    assert "cavity" in _ids(brief, L_BRACKET)
    assert cavity_anchor(brief, L_BRACKET) == (1.0, 15.0, 15.0)


def test_without_a_mesh_only_walls_decide() -> None:
    assert "cavity" not in _ids(_brief([(15.0, 15.0, 15.0)]), None)


@pytest.mark.parametrize("point", [(15.0, 15.0, 15.0), (14.0, 16.0, 12.0)])
def test_an_axis_aligned_ray_that_grazes_an_edge_still_counts(point) -> None:
    assert enclosure_count(SHELL, point) == 6


def test_the_golden_l_bracket_gets_no_section_sheet(rig: Rig) -> None:
    at_visual(rig)
    sheets = [r.meta["sheet"] for r in rig.artifacts(ArtifactKind.RENDER, V)]
    assert sheets == ["overview"]
    assert "cavity" not in rig.latest(V).work[0].instructions


def test_walls_in_the_brief_add_the_section_sheet(store, clock, backend, brief) -> None:
    wall = Wall(
        id="w1",
        origin=(1.5, 15.0, 20.0),
        direction=(1.0, 0.0, 0.0),
        thickness=Dim(value=3, source=Source.USER),
    )
    ex = brief.expectations.model_copy(update={"walls": (wall,)})
    rig = Rig(store, clock, backend)
    rig.start(brief.model_copy(update={"expectations": ex}))
    at_visual(rig)
    sheets = [r.meta["sheet"] for r in rig.artifacts(ArtifactKind.RENDER, V)]
    assert sheets == ["overview", "section"]
    assert "cavity" in rig.latest(V).work[0].instructions


def test_the_real_l_bracket_with_a_void_point_in_its_open_corner_has_no_cavity(
    store, clock, backend, brief
) -> None:
    open_corner = (20.0, 15.0, 20.0)  # between the two wings of the golden part
    ex = brief.expectations.model_copy(update={"void_points": (open_corner,)})
    rig = Rig(store, clock, backend)
    rig.start(brief.model_copy(update={"expectations": ex}))
    at_visual(rig)
    assert [r.meta["sheet"] for r in rig.artifacts(ArtifactKind.RENDER, V)] == ["overview"]
    assert "- cavity:" not in rig.latest(V).work[0].instructions

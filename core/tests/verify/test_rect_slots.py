"""Round 3: rectangular slots and windows (``Slot.shape == "rect"``) and the hole that opens on a
post top, on the GENUINE brief and model source of part 29 and on small synthetic cuts."""

from __future__ import annotations

import json
from pathlib import Path

from cadai_core.brief import DesignBrief
from cadai_core.contracts import CheckStatus
from cadai_core.verify import verify_numeric

from .conftest import status_map

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "real_parts"


def brief_29(mutate=None) -> DesignBrief:
    data = json.loads((FIXTURES / "29" / "brief.json").read_text("utf-8"))
    if mutate:
        mutate(data["expectations"])
    return DesignBrief.model_validate(data)


def gate_29(models, brief: DesignBrief):
    built = models.build("real29", (FIXTURES / "29" / "model.py").read_text("utf-8"))
    return verify_numeric(brief, built.result.measurements, built.result.features, built.stl)


def test_29_the_faithful_brief_has_no_failed_check(models) -> None:
    gate = gate_29(models, brief_29())
    assert [c.id for c in gate.checks if c.status is CheckStatus.FAILED] == []
    st = status_map(gate)
    assert st["hole.post1.position"] == st["hole.post4.depth"] == "passed"
    for sid in ("vn-15", "vn3", "vs-9", "vs15"):
        for k in ("width", "length", "position", "direction", "through"):
            assert st[f"slot.{sid}.{k}"] == "passed", (sid, k)


def test_29_a_wrong_vent_width_length_and_place_fail_with_a_hint(models) -> None:
    def wrong(ex) -> None:
        ex["slots"][0]["width"]["value"] = 2.4  # vn-15: really 1.6
        ex["slots"][1]["length"]["value"] = 14.0  # vn-9: really 12
        ex["slots"][2]["position"][2] = 15.0  # vn-3: centre really at Z=13
        ex["slots"][3]["direction"] = [1, 0, 0]  # vn3: long side really along Z

    gate = gate_29(models, brief_29(wrong))
    st = status_map(gate)
    assert st["slot.vn-15.width"] == "failed" and st["slot.vn-9.length"] == "failed"
    assert st["slot.vn-3.position"] == "failed" and st["slot.vn3.direction"] == "failed"
    assert st["slot.vn9.width"] == "passed"  # its neighbour is untouched
    msg = next(c for c in gate.checks if c.id == "slot.vn-15.width").message or ""
    assert "Dikdörtgen yuva vn-15" in msg and "1,60" in msg and "2,40" in msg


def test_29_a_vent_that_is_not_in_the_model_names_the_nearest_cut_and_the_other_ways(
    models,
) -> None:
    def extra(ex) -> None:
        ex["slots"].append(
            {
                "id": "ghost",
                "shape": "rect",
                "width": {"value": 1.6, "source": "user"},
                "length": {"value": 12, "source": "user"},
                "position": [33, 25, 13],
                "direction": [0, 0, 1],
                "axis": [0, -1, 0],
                "through": True,
            }
        )

    gate = gate_29(models, brief_29(extra))
    bad = [c for c in gate.checks if c.id.startswith("slot.ghost.")]
    assert {c.id.split(".")[-1] for c in bad} == {"width", "length", "position", "direction"}
    assert all(c.status is CheckStatus.FAILED for c in bad)
    msg, hint = bad[0].message or "", bad[0].fix_hint or ""
    assert "bulunamadı" in msg and "en yakın dikdörtgen kesik" in msg  # a candidate is named
    assert "kesit" in hint and "nokta" in hint  # sections / points can protect it too


def synthetic_brief(slots: list[dict], size=(40, 10, 30)) -> DesignBrief:
    return DesignBrief.model_validate(
        {
            "schema_version": 1,
            "title": "Duvar",
            "summary": "40x10x30 duvar, bir yuva.",
            "route": "parametric",
            "placement": {"description": "min corner at the origin"},
            "expectations": {
                "size": [{"value": v, "source": "user"} for v in size],
                "bbox_min": [0, 0, 0],
                "slots": slots,
            },
            "intent": {"purpose": "deneme"},
        }
    )


def build_and_verify(models, source: str, brief: DesignBrief):
    built = models.build("rect-" + str(hash(source)), source)
    return verify_numeric(brief, built.result.measurements, built.result.features, built.stl)


def rect_slot(**kw) -> dict:
    base = {
        "id": "w",
        "shape": "rect",
        "width": {"value": 4, "source": "user"},
        "length": {"value": 12, "source": "user"},
        "position": [20, 10, 15],
        "direction": [0, 0, 1],
        "axis": [0, -1, 0],
        "through": True,
    }
    return {**base, **kw}


WALL = "from build123d import *\nA=(Align.MIN,Align.MIN,Align.MIN)\nresult = Box(40,10,30,align=A) - Pos(18,-1,9)*Box(4,12,12,align=A)\n"
POCKET = "from build123d import *\nA=(Align.MIN,Align.MIN,Align.MIN)\nresult = Box(40,10,30,align=A) - Pos(18,4,9)*Box(4,7,12,align=A)\n"
ROUNDED = (
    "from build123d import *\nA=(Align.MIN,Align.MIN,Align.MIN)\n"
    "cut = fillet(Box(6,12,12,align=A).edges().filter_by(Axis.Y), 1.0)\n"
    "result = Box(40,10,30,align=A) - Pos(17,-1,9)*cut\n"
)


def test_a_through_window_passes_every_check(models) -> None:
    st = status_map(build_and_verify(models, WALL, synthetic_brief([rect_slot()])))
    assert {k: v for k, v in st.items() if k.startswith("slot.")} == {
        f"slot.w.{k}": "passed" for k in ("width", "length", "position", "direction", "through")
    }


def test_a_blind_pocket_checks_its_depth_and_says_so_when_it_is_really_through(models) -> None:
    blind = rect_slot(
        through=False, depth={"value": 6, "source": "user"}, width={"value": 4, "source": "user"}
    )
    gate = build_and_verify(models, POCKET, synthetic_brief([blind]))
    st = status_map(gate)
    assert st["slot.w.depth"] == "passed" and "slot.w.through" not in st
    wrong = rect_slot(through=False, depth={"value": 3, "source": "user"})
    assert (
        status_map(build_and_verify(models, POCKET, synthetic_brief([wrong])))["slot.w.depth"]
        == "failed"
    )
    # the brief says blind 6 deep but the model cuts all the way through
    through_model = build_and_verify(models, WALL, synthetic_brief([blind]))
    assert status_map(through_model)["slot.w.depth"] == "failed"


def test_the_corner_radius_is_checked_when_given(models) -> None:
    right = rect_slot(
        width={"value": 6, "source": "user"},
        position=[20, 10, 15],
        corner_radius={"value": 1.0, "source": "user"},
    )
    st = status_map(build_and_verify(models, ROUNDED, synthetic_brief([right])))
    assert st["slot.w.corner_radius"] == "passed" and st["slot.w.width"] == "passed"
    sharp = rect_slot(
        width={"value": 6, "source": "user"}, corner_radius={"value": 2.0, "source": "user"}
    )
    st = status_map(build_and_verify(models, ROUNDED, synthetic_brief([sharp])))
    assert st["slot.w.corner_radius"] == "failed"


def test_a_window_in_an_inclined_wall_is_not_checked_where_it_cannot_be_read(models) -> None:
    """Width, length and direction are read from the cut's own faces; where its ends are, and so
    the entry and the depth, the B-rep does not say: those checks are not_checked and optional."""
    source = (
        "from build123d import *\nA=(Align.MIN,Align.MIN,Align.MIN)\n"
        "wall = Rot(30,0,0)*Box(40,3,30,align=A)\n"
        "result = wall - Pos(18,-8,-5)*Box(4,6,60,align=A)\n"
    )
    slot = rect_slot(
        position=[20, -5, 10],
        axis=[0, 0, -1],
        direction=[0, 1, 0],
        width={"value": 4, "source": "user"},
        length={"value": 6, "source": "user"},
        through=True,
        depth={"value": 3, "source": "user"},
    )
    gate = build_and_verify(models, source, synthetic_brief([slot], size=(40, 17.6, 27.5)))
    by_id = {c.id: c for c in gate.checks}
    assert by_id["slot.w.width"].status is CheckStatus.PASSED
    for k in ("position", "depth", "through"):
        c = by_id[f"slot.w.{k}"]
        assert c.status is CheckStatus.NOT_CHECKED and c.required is False, (k, c)
    assert "yanlış" not in (by_id["slot.w.position"].message or "")

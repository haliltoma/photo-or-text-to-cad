"""Round 3 false alarms and guide gaps, reproduced on the REAL line (stdio MCP client, MCP
server, daemon, real stations, real build123d backend) with the brief and the model source the
AI really wrote (``tests/fixtures/real_parts``).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

import pytest

from .conftest import Mcp
from .real_parts import delivered_stl, drive, fixture_brief, referee, run_dir, say
from .test_real_parts import keep_renders

Connect = Callable[..., AbstractAsyncContextManager[Mcp]]
pytestmark = pytest.mark.anyio


def numeric_checks(mcp: Mcp, rid: str) -> dict[str, dict]:
    """The checks of the FIRST numeric attempt (the AI's first brief, before any correction)."""
    first = min((run_dir(mcp, rid) / "stations").glob("04-numeric_verify/attempt-*/numeric.json"))
    return {c["id"]: c for c in json.loads(first.read_text("utf-8"))["checks"]}


async def test_29_the_faithful_brief_passes_without_false_alarms(connect: Connect) -> None:
    """Defects 1 and 2: a hole that opens on a post top (Z=16, inside a shell whose rim is at
    Z=22) is measured where it opens, and the 12 sharp rectangular vents are found as slots."""
    async with connect() as mcp:
        state, rid, _seen = await drive(mcp, "29")
        assert state.data["status"] == "completed", state.text
        keep_renders(mcp, rid, "29")
        checks = numeric_checks(mcp, rid)
        failed = {k: c.get("message") for k, c in checks.items() if c["status"] == "failed"}
        assert failed == {}
        assert checks["hole.post1.position"]["actual"][2] == pytest.approx(16.0)
        assert checks["hole.post1.depth"]["status"] == "passed"
        assert checks["slot.vn-15.width"]["status"] == "passed"
        assert checks["slot.vs15.through"]["status"] == "passed"
        assert referee("29", delivered_stl(mcp, rid))["pass"] is True


def section_of(checklist: str, item: str) -> str:
    return next(s for s in checklist.split("\n## ")[1:] if s.startswith(item))


async def test_11_a_blind_hole_group_points_to_the_section_that_shows_its_depth(
    connect: Connect,
) -> None:
    """Defect 6: ``holes_pos_z`` said ``s1:bottom`` (concentric circles) while the depth of the
    blind hole is only readable in a section."""
    async with connect() as mcp:
        state, rid, seen = await drive(mcp, "11")
        assert state.data["status"] == "completed", state.text
        text = "\n".join(seen.checklists)
        item = section_of(text, "holes_pos_z")
        where = next(line for line in item.splitlines() if line.startswith("where:"))
        assert "cut" in where.split(",")[0], where  # the section comes first
        assert "blind" in item and "section view" in item
        assert referee("11", delivered_stl(mcp, rid))["pass"] is True


async def test_28_other_features_are_asked_and_radial_holes_are_not_called_oblique(
    connect: Connect,
) -> None:
    """Defects 4 and 5: the 36 spherical dimples were in no checklist item, and four radial holes
    were labelled oblique."""
    async with connect() as mcp:
        state, rid, seen = await drive(mcp, "28")
        assert state.data["status"] == "completed", state.text
        text = "\n".join(seen.checklists)
        item = section_of(text, "other_features")
        assert "36 concave spherical" in item and "dimples" in item or "çukur" in item
        ids = re.findall(r"^## (\w+)", text, re.MULTILINE)
        assert "holes_radial_z" in ids and not [i for i in ids if i.startswith("holes_oblique")]
        radial = section_of(text, "holes_radial_z")
        assert "radially" in radial and "not oblique" in radial
        asked = next(w for w in seen.work if w[1] == "visual_verdict")[2]
        assert "other_features" in asked and "holes_radial_z" in asked
        assert referee("28", delivered_stl(mcp, rid))["pass"] is True


@pytest.mark.parametrize("part", ["08", "13"])
async def test_the_vented_enclosures_complete_and_their_vents_can_now_be_described(
    connect: Connect, part: str
) -> None:
    """Parts 08 and 13: their vent slots could not be put in ``slots[]``. With ``shape: rect``
    the same genuine brief, plus the vents, passes the numeric gate on the real model."""
    brief = fixture_brief(part, "brief_slots.json")
    assert brief["expectations"]["slots"] and all(
        s["shape"] == "rect" for s in brief["expectations"]["slots"]
    )
    async with connect() as mcp:
        state, rid, seen = await drive(mcp, part, brief=json.dumps(brief))
        assert state.data["status"] == "completed", state.text
        keep_renders(mcp, rid, part)
        checks = numeric_checks(mcp, rid)
        failed = {k: c.get("message") for k, c in checks.items() if c["status"] == "failed"}
        assert failed == {}
        slot_ids = [s["id"] for s in brief["expectations"]["slots"]]
        for sid in slot_ids:
            assert checks[f"slot.{sid}.width"]["status"] == "passed"
            assert checks[f"slot.{sid}.position"]["status"] == "passed"
        assert "slot_count" in " ".join(w[2] for w in seen.work if w[1] == "visual_verdict")
        # the model source has PARAMS names the brief never listed: the request allows them
        build = next(w[2] for w in seen.work if w[0] == "build")
        assert "at least these names" in build and "extra names are fine" in build
        assert "exactly these names" not in build
        assert referee(part, delivered_stl(mcp, rid))["pass"] is True


def approval_cards(mcp: Mcp, rid: str) -> list[str]:
    run = json.loads((run_dir(mcp, rid) / "run.json").read_text("utf-8"))
    return [
        q["text"]
        for st in run["stations"]
        for att in st["attempts"]
        for q in att.get("questions", [])
        if q["id"].startswith("brief.approve.")
    ]


async def test_29_the_approval_card_shows_every_check_line_and_says_where_the_rest_is(
    connect: Connect,
) -> None:
    """Defect 3: the card of part 29 ended in ``vs-3: uz…`` and hid the sections, walls and
    points. Now similar vents are one line, nothing is cut, and the full list is an artifact."""
    async with connect() as mcp:
        state, rid, _seen = await drive(mcp, "29")
        assert state.data["status"] == "completed", state.text
        (card,) = approval_cards(mcp, rid)
        assert len(card) <= 2000 and "…" not in card.replace(" … ", "")
        assert "12 dikdörtgen yuva" in card and "6 mm aralıkla" in card
        assert "Kesit alanı: 4 kesitte denetlenecek" in card and "Nokta kontrolü: 9 nokta" in card
        assert "Duvar kalınlığı" in card and "brief.md" in card and "Girdi ve özet" in card
        # the full summary is an artifact the user and the AI can open while deciding
        reply = await mcp.call("line", action="artifacts", run_id=rid, station="analysis")
        assert "brief.md" in reply.text or "report" in reply.text
        md = next((run_dir(mcp, rid) / "stations").glob("01-analysis/attempt-*/brief.md"))
        full = md.read_text("utf-8")
        for sid in ("vn-15", "vn-9", "vn-3", "vn3", "vn9", "vn15", "vs-15", "vs-9", "vs-3", "vs3"):
            assert f"- {sid}:" in full


async def test_the_guides_say_what_the_line_now_does_and_stay_within_3000_characters(
    connect: Connect,
) -> None:
    """Defect 6: every claim the guides make about these rules is one the real line enforces
    (the other tests of this file); here the text itself, as the AI reads it over MCP."""
    async with connect() as mcp:
        texts = {}
        for topic in ("brief", "brief_features", "model_source", "visual_verdict", "workflow"):
            reply = await say(mcp, "project", action="guide", topic=topic)
            assert len(reply.text) <= 3000, (topic, len(reply.text))
            texts[topic] = reply.text
    assert "inside bbox_min" in texts["brief"] and "face the hole OPENS on" in texts["brief"]
    assert "mouth face; may be inside the part" in texts["brief_features"]
    assert '"rect"' in texts["brief_features"] and "corner_radius" in texts["brief_features"]
    assert "extra names are fine" in texts["model_source"]
    assert "cut" in texts["visual_verdict"] and "other_features" in texts["visual_verdict"]
    assert "outer face plane" not in texts["brief"] + texts["brief_features"]


async def test_29_a_point_outside_the_box_is_refused_with_its_face_and_distance(
    connect: Connect,
) -> None:
    """Defect 6 (brief guide): void and solid points must lie inside the box; the line says
    which point, past which face and by how much (defect 8b)."""
    brief = fixture_brief("29")
    brief["expectations"]["void_points"].append([0, 0, 30])  # the tray is 22 high
    async with connect() as mcp:
        created = await say(mcp, "project", action="create", name="outside")
        run = await say(mcp, "project", action="new_run", project_id=created.data["id"])
        rid = run.data["run_id"]
        text = brief["summary"]
        await say(mcp, "line", action="add_input", run_id=rid, input={"kind": "text", "text": text})
        await say(mcp, "line", action="advance", run_id=rid)
        state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=45)
        assert state.data["status"] == "waiting_agent", state.text
        await say(
            mcp,
            "line",
            action="submit",
            run_id=rid,
            station="analysis",
            work_id="design_brief",
            content=json.dumps(brief),
        )
        await say(mcp, "line", action="advance", run_id=rid)
        state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=45)
        assert state.data["status"] == "halted", state.text
        assert "boş nokta (0,00; 0,00; 30,00)" in state.text
        assert "+Z (üst) yüzünün 8,00 mm dışında (sınır 22,00)" in state.text

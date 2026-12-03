"""The parts of the line evaluation (round 2) through the REAL line: stdio MCP client, MCP server,
daemon, the real stations and the real build123d backend, with the brief and the model source
the AI really wrote (``tests/fixtures/real_parts``).

Each test starts from a defect the evaluation found on the real line and that the unit and
station tests did not: the "unseen" follow-up that crashed the station (14, 20, 28), the view
plan that never probed because the daemon's backend hid ``render_sheet``, the checklist that
was cut, the false alarms on an oblique hole (23) and on a stepped bore (11).
"""

from __future__ import annotations

import json
import os
import re
import shutil
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path

import pytest

from .conftest import Mcp
from .real_parts import (
    delivered_stl,
    drive,
    fixture_brief,
    fixture_text,
    honest,
    item_ids,
    referee,
    run_dir,
    say,
    visual_renders,
)

Connect = Callable[..., AbstractAsyncContextManager[Mcp]]
pytestmark = pytest.mark.anyio

#: Where to copy every render sheet of every run for a human to look at (optional).
RENDER_DIR = os.environ.get("CADAI_REAL_RENDER_DIR")


def keep_renders(mcp: Mcp, rid: str, part: str) -> None:
    if not RENDER_DIR:
        return
    out = Path(RENDER_DIR) / part
    out.mkdir(parents=True, exist_ok=True)
    for png in visual_renders(mcp, rid):
        attempt = png.parent.name
        shutil.copyfile(png, out / f"{attempt}_{png.name}")


def feature_items(instructions: str) -> frozenset[str]:
    """The mandatory item ids that name a feature (hole count, one group per drilling direction)."""
    return frozenset(
        i for i in item_ids(instructions) if i == "hole_count" or i.startswith("holes_")
    )


async def finished(mcp: Mcp, part: str, **kw):
    state, rid, seen = await drive(mcp, part, **kw)
    assert state.data["status"] == "completed", state.text
    stl = delivered_stl(mcp, rid)
    keep_renders(mcp, rid, part)
    return rid, seen, stl


@pytest.mark.parametrize("part", ["11", "23"])
async def test_an_honest_verdict_completes_the_real_line(connect: Connect, part: str) -> None:
    async with connect() as mcp:
        _rid, seen, stl = await finished(mcp, part)
        verdict = referee(part, stl)
        assert verdict["pass"] is True, verdict
        assert [w for w in seen.work if w[1] == "visual_followup"] == []


async def test_the_oblique_holes_of_23_pass_with_the_default_tolerance(connect: Connect) -> None:
    """Defect 4: the entry of an oblique hole is where its axis meets the face (z = 30), not
    where the cylinder starts; the brief keeps the default 0.2 mm tolerance."""
    brief = fixture_brief("23")
    assert all(h["position_tol"] == 0.2 for h in brief["expectations"]["holes"])
    async with connect() as mcp:
        rid, _, stl = await finished(mcp, "23")
        numeric = json.loads(
            next(
                (run_dir(mcp, rid) / "stations").glob("04-numeric_verify/attempt-*/numeric.json")
            ).read_text("utf-8")
        )
        checks = {c["id"]: c for c in numeric["checks"]}
        for h in ("h1", "h2", "h3", "h4"):
            assert checks[f"hole.{h}.position"]["status"] == "passed", checks[f"hole.{h}.position"]
        assert referee("23", stl)["pass"] is True


@pytest.mark.parametrize("part", ["14", "20", "28"])
async def test_unseen_gets_extra_views_and_an_honest_answer_completes(
    connect: Connect, part: str
) -> None:
    """Defect 1: the AI says "unseen" for the hole items; the station draws views aimed at
    them (down the axis, a close cut), asks again for those items only, and the line completes."""
    seen_first: dict[str, frozenset[str]] = {}

    def verdict(work_id, instructions, ctx):
        if work_id == "visual_verdict":
            seen_first["ids"] = feature_items(instructions)
            return honest(seen_first["ids"])(work_id, instructions, ctx)
        return honest()(work_id, instructions, ctx)

    async with connect() as mcp:
        rid, seen, stl = await finished(mcp, part, verdict=verdict)
        assert seen_first["ids"], "the part has hole items to report as unseen"
        ids = [w[1] for w in seen.work if w[0] == "visual_verify"]
        assert ids == ["visual_verdict", "visual_followup"]
        followup = next(w for w in seen.work if w[1] == "visual_followup")[2]
        assert "axis" in followup and "NOT failures" in followup
        pngs = [p.name for p in visual_renders(mcp, rid)]
        assert any(n.startswith("followup_sheet") for n in pngs), pngs
        # the follow-up has its own checklist: which view shows which feature
        ids = re.findall(r"line view artifact_id=(\w+)", followup)
        assert len(ids) == 1
        body = (await say(mcp, "line", action="view", run_id=rid, artifact_id=ids[0])).text
        assert "followup_checklist.md" in "".join(
            str(p) for p in run_dir(mcp, rid).glob("stations/05-visual_verify/attempt-*/*.md")
        )
        assert "axis " in body and "cut " in body and "look:" in body
        assert referee(part, stl)["pass"] is True


@pytest.mark.parametrize("how", ["retry", "rerun"])
async def test_a_spoiled_verdict_does_not_lock_the_run(connect: Connect, how: str) -> None:
    """Defect 1c: a broken verdict submission fails its gate once; ``retry`` and ``rerun
    visual_verify`` ask for a new verdict instead of reading the same one again."""
    async with connect() as mcp:
        state, rid, _seen = await drive(mcp, "14", stop_at_visual=True)
        assert state.data["status"] == "waiting_agent"

        async def submit(content: str) -> None:
            await say(
                mcp,
                "line",
                action="submit",
                run_id=rid,
                station="visual_verify",
                work_id="visual_verdict",
                content=content,
            )
            await say(mcp, "line", action="advance", run_id=rid)

        await submit("{this is not json")
        state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=45)
        assert state.data["status"] == "halted", state.text
        assert "visual.verdict.valid" in state.text or "hüküm" in state.text.lower()
        # nothing new was submitted: the spoiled one is spent, the AI is asked again
        if how == "retry":
            await say(mcp, "line", action="retry", run_id=rid)
        else:
            await say(mcp, "line", action="rerun", run_id=rid, station="visual_verify")
        state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=45)
        assert state.data["status"] == "waiting_agent", state.text
        work = state.data["blocking"]["work"][0]
        assert work["id"] == "visual_verdict"
        await submit(json.dumps(honest()("visual_verdict", work["instructions"], {})))
        state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=45)
        assert state.data["status"] == "completed", state.text


async def test_rerun_after_unseen_draws_new_views_and_asks_again(connect: Connect) -> None:
    """Defect 1c: after an "unseen" verdict, ``rerun visual_verify`` (and ``rerun build``) used
    to hit the same crash again; now the old verdict is spent and the AI is asked again."""
    async with connect() as mcp:
        state, rid, _seen = await drive(mcp, "28", stop_at_visual=True)
        first = state.data["blocking"]["work"][0]
        unseen = feature_items(first["instructions"])
        await say(
            mcp,
            "line",
            action="submit",
            run_id=rid,
            station="visual_verify",
            work_id="visual_verdict",
            content=json.dumps(honest(unseen)("visual_verdict", first["instructions"], {})),
        )
        await say(mcp, "line", action="advance", run_id=rid)
        state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=45)
        while state.data["status"] == "running":  # a slow machine: keep waiting
            state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=45)
        assert state.data["status"] == "waiting_agent", state.text
        assert state.data["blocking"]["work"][0]["id"] == "visual_followup"
        for station in ("visual_verify", "build"):
            await say(mcp, "line", action="rerun", run_id=rid, station=station)
            state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=45)
            while state.data["status"] == "running":
                state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=45)
            assert state.data["status"] == "waiting_agent", state.text
            work = state.data["blocking"]["work"][0]
            assert work["id"] == "visual_verdict", work  # the old verdict is not read again
        assert len(visual_renders(mcp, rid)) >= 4


async def test_the_work_request_never_cuts_an_item_and_the_checklist_artifact_has_the_rest(
    connect: Connect,
) -> None:
    """Defect 3 on the real line (28: four oblique-looking radial holes in separate groups)."""
    async with connect() as mcp:
        state, rid, _seen = await drive(mcp, "28", stop_at_visual=True)
        work = state.data["blocking"]["work"][0]
        text = work["instructions"]
        assert "…" not in text and len(text) <= 1200
        ids = item_ids(text)
        assert {"shape", "proportions", "placement", "hole_count"} <= set(ids)
        assert any(i.startswith("holes_") for i in ids)
        listing = await say(mcp, "line", action="artifacts", run_id=rid, kind="report")
        checklist = next(a for a in listing.data["artifacts"] if f"artifact_id={a['id']}" in text)
        shown = await say(mcp, "line", action="view", run_id=rid, artifact_id=checklist["id"])
        body = shown.text
        assert "truncated" not in body
        for i in ids:
            assert f"## {i}" in body, i
        assert body.count("Ø3 mm") >= 6  # every radial hole is listed with its own place
        assert "look: s1:" in body or "look: s2:" in body
        sheets = [
            a
            for a in (await say(mcp, "line", action="artifacts", run_id=rid, kind="render")).data[
                "artifacts"
            ]
        ]
        for sheet in sheets:
            assert sheet["id"] in text and sheet["id"] in body
        # the file names tell what the sheet is
        names = [p.name for p in visual_renders(mcp, rid)]
        assert all(n.startswith("sheet") for n in names), names
        assert [p.name for p in run_dir(mcp, rid).glob("stations/05-*/attempt-*/checklist.md")]


async def test_the_blind_and_the_through_spelling_of_a_stepped_bore_both_pass(
    connect: Connect,
) -> None:
    """Defect 5 on the real line (11): the Ø12 bore that opens into the Ø18 socket is through;
    the same model with the blind spelling (depth to the socket) passes as well."""
    async with connect() as mcp:
        for brief in ("brief.json", "brief_blind.json", "brief_compound.json"):
            state, rid, _ = await drive(mcp, "11", brief=fixture_text("11", brief))
            assert state.data["status"] == "completed", (brief, state.text)
            numeric = json.loads(
                next(
                    (run_dir(mcp, rid) / "stations").glob(
                        "04-numeric_verify/attempt-*/numeric.json"
                    )
                ).read_text("utf-8")
            )
            bad = [c["id"] for c in numeric["checks"] if c["status"] != "passed" and c["required"]]
            assert bad == [], (brief, bad)


async def test_unseen_twice_is_reported_as_not_checked_and_never_fails(connect: Connect) -> None:
    """Guide: "Unseen twice: not a failure; the item drops only if the numeric gate measured that feature". Part 14's holes are measured, so they drop to "not checked"."""

    def verdict(work_id, instructions, ctx):
        unseen = feature_items(instructions) if work_id == "visual_verdict" else frozenset()
        out = honest(unseen)(work_id, instructions, ctx)
        if work_id == "visual_followup":
            for entry in out["items"]:
                entry["ok"] = "unseen"
        return out

    async with connect() as mcp:
        rid, _seen, _ = await finished(mcp, "14", verdict=verdict)
        run = json.loads((run_dir(mcp, rid) / "run.json").read_text("utf-8"))
        gate = run["stations"][5]["attempts"][-1]["gate"]
        checks = {c["id"]: c for c in gate["checks"]}
        hole_items = [c for k, c in checks.items() if k.startswith("visual.items.hole")]
        assert hole_items
        for c in hole_items:
            assert c["status"] == "not_checked" and c["required"] is False


async def test_two_failed_visual_checks_hand_the_decision_to_the_user(connect: Connect) -> None:
    """Guide: "After two failed visual checks the line asks the USER whether to go on"."""
    async with connect() as mcp:
        state, rid, _ = await drive(mcp, "14", stop_at_visual=True)
        for _ in range(2):
            work = state.data["blocking"]["work"][0]
            bad = honest()("visual_verdict", work["instructions"], {})
            bad["items"][0] = {"item": "shape", "ok": False, "note": "yanlış"}
            await say(
                mcp,
                "line",
                action="submit",
                run_id=rid,
                station="visual_verify",
                work_id="visual_verdict",
                content=json.dumps(bad),
            )
            await say(mcp, "line", action="advance", run_id=rid)
            state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=45)
            assert state.data["status"] == "halted", state.text
            await say(mcp, "line", action="retry", run_id=rid)
            state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=45)
            if state.data["status"] == "waiting_user":
                break
        assert state.data["status"] == "waiting_user", state.text
        assert state.data["blocking"]["questions"][0]["id"] == "visual_review"


async def test_a_tube_bore_the_brief_does_not_list_is_named_by_the_gate(connect: Connect) -> None:
    """Guide (brief_features): the part's own bore belongs in holes[]; the gate says so."""
    async with connect() as mcp:
        with pytest.raises(AssertionError) as stop:
            await drive(mcp, "28", brief=fixture_text("28", "brief_exhaustive.json"))
        text = str(stop.value)
        assert "holes.extra" in text or "fazladan delik" in text
        assert "ana iç boşluğu" in text and "holes[]" in text and "Ø28" in text
    async with connect() as mcp:
        state, _rid, _ = await drive(mcp, "28", brief=fixture_text("28", "brief_with_bore.json"))
        assert state.data["status"] == "completed", state.text


# Every claim of the guides that this round changed, and the real-line test that proves it.
# (A guide and the line must not drift apart: a claim without a test, or a test that was
# renamed, fails here.)
GUIDE_CLAIMS: dict[str, dict[str, str]] = {
    "visual_verdict": {
        "Nothing in it is cut": "test_the_work_request_never_cuts_an_item_and_the_checklist_artifact_has_the_rest",
        "`axis h2`": "test_unseen_gets_extra_views_and_an_honest_answer_completes",
        "`cut h2`": "test_unseen_gets_extra_views_and_an_honest_answer_completes",
        "`work_id` `visual_followup`": "test_unseen_gets_extra_views_and_an_honest_answer_completes",
        "Unseen twice: not a failure; the item drops only if the numeric gate measured that feature": "test_unseen_twice_is_reported_as_not_checked_and_never_fails",
        "`rerun station=visual_verify` asks again": "test_rerun_after_unseen_draws_new_views_and_asks_again",
        "`line retry`": "test_a_spoiled_verdict_does_not_lock_the_run",
        "After two failed visual checks the line asks the USER": "test_two_failed_visual_checks_hand_the_decision_to_the_user",
    },
    "brief_features": {
        "Oblique too: axis meets face": "test_the_oblique_holes_of_23_pass_with_the_default_tolerance",
        "Stepped coaxial holes": "test_the_blind_and_the_through_spelling_of_a_stepped_bore_both_pass",
        "or ONE compound hole": "test_the_blind_and_the_through_spelling_of_a_stepped_bore_both_pass",
                "A bore through the whole part counts": "test_a_tube_bore_the_brief_does_not_list_is_named_by_the_gate",
    },
}


@pytest.mark.parametrize("topic", list(GUIDE_CLAIMS))
def test_every_claim_of_a_changed_guide_has_a_real_line_test(topic: str) -> None:
    from cadai_core.mcp.guides import read_guide

    text = read_guide(topic) or ""
    for claim, test in GUIDE_CLAIMS[topic].items():
        assert claim in text, f"{topic}: the guide no longer says {claim!r}"
        assert test in globals(), f"{topic}: {claim!r} is proved by {test}, which does not exist"


def test_the_example_of_the_features_guide_is_a_valid_brief() -> None:
    import re

    from cadai_core.brief import DesignBrief
    from cadai_core.mcp.guides import read_guide

    example = re.search(r"```json\n(.*?)```", read_guide("brief_features") or "", re.DOTALL)
    assert example is not None
    DesignBrief.model_validate_json(example.group(1))

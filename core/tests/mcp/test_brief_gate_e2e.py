"""The review's probe, end to end: MCP client -> MCP server -> daemon -> the real ANALYSIS station.

An AI that writes "boydan boya delikli" and leaves every structured expectation empty used to
reach a one-click approval card; the card is now never offered for such a brief, and the same
part described honestly gets a card that says what will be measured.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

import pytest

from tests.stations._x_fixtures import plate

from .conftest import Mcp
from .real_parts import model_only, say

Connect = Callable[..., AbstractAsyncContextManager[Mcp]]
pytestmark = pytest.mark.anyio

TEXT = "Duvara asılan 40x20x5 mm plaka, iki adet Ø4,5 mm delikli"


async def to_analysis(mcp: Mcp) -> str:
    created = await say(mcp, "project", action="create", name="plaka")
    run = await say(mcp, "project", action="new_run", project_id=created.data["id"])
    rid = run.data["run_id"]
    await say(mcp, "line", action="add_input", run_id=rid, input={"kind": "text", "text": TEXT})
    model_only(mcp, rid)
    await say(mcp, "line", action="advance", run_id=rid)
    state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=45)
    assert state.data["status"] == "waiting_agent", state.text
    return rid


async def submit(mcp: Mcp, rid: str, brief: dict, *, rerun: bool = False) -> Mcp:
    await say(
        mcp,
        "line",
        action="submit",
        run_id=rid,
        station="analysis",
        work_id="design_brief",
        content=json.dumps(brief),
    )
    await say(
        mcp,
        "line",
        action="rerun" if rerun else "advance",
        run_id=rid,
        **({"station": "analysis"} if rerun else {}),
    )
    return await say(mcp, "line", action="wait", run_id=rid, timeout_s=45)


async def test_the_probe_brief_stops_at_the_analysis_gate_and_an_honest_one_passes(
    connect: Connect,
) -> None:
    stripped = copy.deepcopy(plate())
    stripped["expectations"].update(holes=[], solid_points=[], void_points=[], volume_mm3=None)
    async with connect() as mcp:
        rid = await to_analysis(mcp)
        state = await submit(mcp, rid, stripped)
        assert state.data["status"] == "halted", state.text
        assert state.data["blocking"]["station"] == "analysis"
        by_id = {c["id"]: c for c in state.data["blocking"]["checks"]}
        for cid in ("brief.consistent.features_missing", "brief.consistent.verifiable"):
            assert by_id[cid]["status"] == "failed" and not by_id[cid].get("waivable")
        assert "brief.approve" not in state.text  # no approval card was offered

        state = await submit(mcp, rid, plate(), rerun=True)
        assert state.data["status"] == "waiting_user", state.text
        (q,) = state.data["blocking"]["questions"]
        assert q["id"].startswith("brief.approve.")
        assert "Bu model şunlara karşı ölçülecek" in q["text"]
        assert "Listelenmeyen özellikler ÖLÇÜLMEYECEK." in q["text"]

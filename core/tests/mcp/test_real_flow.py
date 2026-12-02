"""The real line over the protocol: stdio MCP client -> MCP server -> daemon -> real stations.

Stations 4 to 11 are the real ones with the real build123d backend. Stations 1 to 3 are
minimal stand-ins (the daemon is started with ``--stations-factory``) or, in the second test,
the real ones of the other agent. The test prints the size of every answer the model would
read, so the token cost of a whole run is on record (``pytest -s``).
"""

from __future__ import annotations

import base64
import io
import json
import re
import tempfile
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path

import pytest
import trimesh
from PIL import Image

from cadai_core.backends.build123d_backend import Build123dBackend
from tests.stations._y_support import GOLDEN, GOLDEN_PARAMS, GOLDEN_VOLUME, make_brief

from .conftest import Mcp
from .real_parts import item_ids, model_only

Connect = Callable[..., AbstractAsyncContextManager[Mcp]]
pytestmark = pytest.mark.anyio

STANDIN = ("--daemon-arg=--stations-factory=tests.stations._y_support:standin_line",)


@pytest.fixture(scope="module")
def brief_json() -> str:
    with tempfile.TemporaryDirectory() as tmp:
        built = Build123dBackend().build(GOLDEN, Path(tmp) / "g", params=GOLDEN_PARAMS)
        assert built.ok, built.error
        return make_brief(built, Path(built.files["stl"])).model_dump_json()


class Tally:
    """Counts the characters of every answer and the bytes of every image."""

    def __init__(self) -> None:
        self.chars = 0
        self.calls = 0
        self.image_bytes: list[int] = []

    async def call(self, mcp: Mcp, tool: str, **args):
        reply = await mcp.call(tool, **args)
        assert not reply.is_error, reply.text
        self.calls += 1
        self.chars += len(reply.text)
        for data, _mime in reply.images:
            self.image_bytes.append(len(base64.b64decode(data)))
        return reply


async def run_flow(mcp: Mcp, brief_json: str) -> tuple[Tally, str, dict]:
    t = Tally()
    created = await t.call(mcp, "project", action="create", name="L braket")
    run = await t.call(mcp, "project", action="new_run", project_id=created.data["id"])
    rid = run.data["run_id"]
    await t.call(
        mcp,
        "line",
        action="add_input",
        run_id=rid,
        input={"kind": "text", "text": "40 mm genişliğinde L braket, tabanda iki 5 mm delik"},
    )
    model_only(mcp, rid)
    await t.call(mcp, "line", action="advance", run_id=rid)
    state = await t.call(mcp, "line", action="wait", run_id=rid, timeout_s=60)
    guides_read: dict[str, str] = {}

    for _ in range(12):
        status = state.data["status"]
        if status == "completed":
            break
        blocking = state.data["blocking"]
        if status == "waiting_user":
            answers = {q["id"]: q["options"][0] for q in blocking["questions"]}
            await t.call(mcp, "line", action="answer", run_id=rid, answers=answers)
        elif status == "waiting_agent":
            work = blocking["work"][0]
            station = blocking["station"]
            if station == "analysis":
                await t.call(
                    mcp,
                    "line",
                    action="submit",
                    run_id=rid,
                    station=station,
                    work_id=work["id"],
                    content=brief_json,
                )
            elif station == "build":
                assert "topic:'model_source'" in work["instructions"]
                guide = await t.call(mcp, "project", action="guide", topic="model_source")
                guides_read["model_source"] = guide.text
                await t.call(
                    mcp,
                    "line",
                    action="submit",
                    run_id=rid,
                    station=station,
                    work_id="model_source",
                    content=GOLDEN,
                )
            elif station == "visual_verify":
                text = work["instructions"]
                guides_read["visual_verdict"] = (
                    await t.call(mcp, "project", action="guide", topic="visual_verdict")
                ).text
                renders = await t.call(
                    mcp,
                    "line",
                    action="artifacts",
                    run_id=rid,
                    kind="render",
                    station="visual_verify",
                )
                ids = [a["id"] for a in renders.data["artifacts"]]
                view = await t.call(mcp, "line", action="view", run_id=rid, artifact_id=ids[0])
                guides_read["view"] = view.text
                guides_read["view_images"] = view.images  # type: ignore[assignment]
                render_id = re.search(r"rv_[0-9a-f]{10}", text).group(0)  # type: ignore[union-attr]
                items = item_ids(
                    text
                )  # the request names every id; the details are in checklist.md
                verdict = {
                    "render_id": render_id,
                    "matches": True,
                    "items": [{"item": i, "ok": True, "note": "görüldü"} for i in items],
                    "issues": [],
                }
                await t.call(
                    mcp,
                    "line",
                    action="submit",
                    run_id=rid,
                    station=station,
                    work_id="visual_verdict",
                    content=json.dumps(verdict),
                )
            await t.call(mcp, "line", action="advance", run_id=rid)
        else:
            pytest.fail(f"unexpected stop: {state.text}")
        state = await t.call(mcp, "line", action="wait", run_id=rid, timeout_s=60)
    assert state.data["status"] == "completed", state.text
    return t, rid, guides_read


def check_report(t: Tally, mcp: Mcp, rid: str, seen: dict, label: str) -> None:
    images = seen["view_images"]
    assert len(images) == 1 and images[0][1] == "image/png"
    png = base64.b64decode(images[0][0])
    img = Image.open(io.BytesIO(png))
    assert img.format == "PNG" and max(img.size) <= 1092 and max(img.size) > 600
    assert "overview sheet" in seen["view"] and f"{img.size[0]}x{img.size[1]} px" in seen["view"]
    print(
        f"\n[{label}] view: text {len(seen['view'])} chars, image {img.size}, "
        f"{len(png)} PNG bytes, ~{(img.size[0] * img.size[1]) // 750} image tokens"
    )
    print(
        f"[{label}] whole run: {t.calls} calls, {t.chars} characters of text answers "
        f"(~{t.chars // 4} tokens) + {len(t.image_bytes)} image(s)"
    )
    assert t.chars < 30000


def delivered_volume(mcp: Mcp, rid: str) -> float:
    runs = list(mcp.data_dir.glob(f"projects/*/runs/{rid}"))
    assert len(runs) == 1
    mesh = trimesh.load(runs[0] / "deliverables" / "l_braket.stl")
    assert mesh.is_watertight
    return float(mesh.volume)


async def test_whole_run_over_stdio_with_standin_front(connect: Connect, brief_json: str) -> None:
    async with connect(*STANDIN) as mcp:
        t, rid, seen = await run_flow(mcp, brief_json)
        check_report(t, mcp, rid, seen, "stand-ins")
        expected = json.loads(brief_json)["expectations"]["volume_mm3"]
        volume = delivered_volume(mcp, rid)
        print(f"[stand-ins] delivered STL volume {volume:.2f} mm3, brief expects {expected:.2f}")
        assert volume == pytest.approx(expected, rel=0.01) == pytest.approx(GOLDEN_VOLUME, rel=0.01)
        listing = await mcp.call("line", action="artifacts", run_id=rid, station="deliver")
        assert "report" in listing.text
        report_id = listing.data["artifacts"][0]["id"]
        delivery = await mcp.call("line", action="view", run_id=rid, artifact_id=report_id)
        assert "l_braket.stl" in delivery.text


async def test_whole_run_over_stdio_with_the_real_front(connect: Connect, brief_json: str) -> None:
    pytest.importorskip("cadai_core.stations.analysis")
    pytest.importorskip("cadai_core.stations.intake")
    pytest.importorskip("cadai_core.stations.route")
    async with connect() as mcp:
        # real ANALYSIS asks for work id design_brief and for the user's approval
        t, rid, seen = await run_flow(mcp, brief_json)
        check_report(t, mcp, rid, seen, "real front")
        volume = delivered_volume(mcp, rid)
        assert volume == pytest.approx(GOLDEN_VOLUME, rel=0.01)


async def test_waiting_for_the_verdict_names_the_render_ids_to_look_at(
    connect: Connect, brief_json: str
) -> None:
    async with connect(*STANDIN) as mcp:
        created = await mcp.call("project", action="create", name="x")
        run = await mcp.call("project", action="new_run", project_id=created.data["id"])
        rid = run.data["run_id"]
        await mcp.call(
            "line", action="add_input", run_id=rid, input={"kind": "text", "text": "braket"}
        )
        await mcp.call(
            "line",
            action="submit",
            run_id=rid,
            station="analysis",
            work_id="design_brief",
            content=brief_json,
        )
        await mcp.call(
            "line",
            action="submit",
            run_id=rid,
            station="build",
            work_id="model_source",
            content=GOLDEN,
        )
        await mcp.call("line", action="advance", run_id=rid)
        state = await mcp.call("line", action="wait", run_id=rid, timeout_s=60)
        if state.data["status"] == "waiting_user":
            q = state.data["blocking"]["questions"][0]
            await mcp.call("line", action="answer", run_id=rid, answers={q["id"]: q["options"][0]})
            state = await mcp.call("line", action="wait", run_id=rid, timeout_s=60)
        assert state.data["status"] == "waiting_agent", state.text
        assert "visual_verdict (visual_verdict):" in state.text
        work = state.data["blocking"]["work"][0]["instructions"]
        listed = await mcp.call("line", action="artifacts", run_id=rid, kind="render")
        for a in listed.data["artifacts"]:
            assert a["id"] in work  # every render is named in the request
        print(f"\nvisual work request in the summary: {len(state.text)} chars")

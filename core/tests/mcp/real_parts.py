"""Drives a part of the line evaluation through the whole real line: MCP client (stdio) -> MCP
server -> daemon -> the real stations with the real build123d backend.

The brief and the model source of every part are the GENUINE ones an AI wrote during the
line evaluation (``tests/fixtures/real_parts/<id>``): not a brief made from the model.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .conftest import Mcp

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "real_parts"
BENCH = Path(__file__).resolve().parents[3] / "bench"
BENCH_IDS = {
    "08": "08-enclosure-lid",
    "11": "11-pipe-adapter",
    "13": "13-vented-enclosure",
    "14": "14-fluted-knob",
    "20": "20-print-in-place-pin",
    "23": "23-compound-angle-block",
    "24": "24-m3-countersunk-plate",
    "28": "28-dimpled-sleeve",
    "29": "29-ribbed-vented-tray",
}


def fixture_text(part: str, name: str) -> str:
    return (FIXTURES / part / name).read_text("utf-8")


def fixture_brief(part: str, name: str = "brief.json") -> dict[str, Any]:
    return json.loads(fixture_text(part, name))


@dataclass
class Seen:
    """Everything the AI was told during a run (what it could read)."""

    work: list[tuple[str, str, str]] = field(default_factory=list)  # (station, id, text)
    checklists: list[str] = field(default_factory=list)  # the text of every checklist it read
    checklist_ids: list[str] = field(default_factory=list)
    stops: list[str] = field(default_factory=list)
    gates: list[str] = field(default_factory=list)


Verdict = Callable[[str, str, dict[str, Any]], dict[str, Any]]


def item_ids(instructions: str) -> list[str]:
    """The item ids named in a visual request (``Item ids, one entry in items for each: a, b.``)."""
    m = re.search(r"entry in items for each: ([^.]*)\.", instructions)
    return [x.strip() for x in m.group(1).split(",")] if m else []


def optional_ids(instructions: str) -> list[str]:
    m = re.search(r"Optional \(no view shows them\): ([^.]*)\.", instructions)
    return [x.strip() for x in m.group(1).split(",")] if m else []


def honest(unseen: frozenset[str] = frozenset()) -> Verdict:
    """A verdict that says everything is as listed, except ``unseen`` for the given ids."""

    def make(work_id: str, instructions: str, ctx: dict[str, Any]) -> dict[str, Any]:
        render_id = re.search(r"render_id[: ]+(rv_[0-9a-f]{10})", instructions).group(1)  # type: ignore[union-attr]
        if work_id == "visual_followup":
            ids = re.search(r'"unseen" for: ([^.]*)\.', instructions).group(1).split(", ")  # type: ignore[union-attr]
            return {
                "render_id": render_id,
                "matches": True,
                "items": [{"item": i, "ok": True, "note": "ek görünümde görüldü"} for i in ids],
                "issues": [],
            }
        ids = item_ids(instructions) + optional_ids(instructions)
        return {
            "render_id": render_id,
            "matches": True,
            "items": [
                {"item": i, "ok": "unseen" if i in unseen else True, "note": "listeye göre"}
                for i in ids
            ],
            "issues": [],
        }

    return make


def model_only(mcp: Mcp, rid: str) -> None:
    """The user wants the model only (the front-line tests do not exercise printing)."""
    import httpx

    info = mcp.gate
    resp = httpx.put(
        f"http://127.0.0.1:{info['port']}/v1/runs/{rid}/options",
        headers={"Authorization": f"Bearer {info['token']}"},
        json={"print": False},
        timeout=30,
    )
    resp.raise_for_status()


async def say(mcp: Mcp, tool: str, **args: Any):
    reply = await mcp.call(tool, **args)
    assert not reply.is_error, reply.text
    return reply


async def read_checklist(mcp: Mcp, rid: str, instructions: str, seen: Seen) -> None:
    """Read the checklist artifact the request points at, the way the AI is told to."""
    for aid in re.findall(r"line view artifact_id=([\w]+)", instructions):
        reply = await say(mcp, "line", action="view", run_id=rid, artifact_id=aid)
        seen.checklists.append(reply.text)
        seen.checklist_ids.append(aid)


async def drive(
    mcp: Mcp,
    part: str,
    *,
    brief: str | None = None,
    source: str | None = None,
    verdict: Verdict | None = None,
    seen: Seen | None = None,
    max_steps: int = 30,
    stop_at_visual: bool = False,
) -> tuple[Any, str, Seen]:
    """Run ``part`` to the end (or, with ``stop_at_visual``, until the AI is asked to judge)."""
    seen = seen or Seen()
    verdict = verdict or honest()
    brief = brief if brief is not None else fixture_text(part, "brief.json")
    source = source if source is not None else fixture_text(part, "model.py")
    created = await say(mcp, "project", action="create", name=f"part {part}")
    run = await say(mcp, "project", action="new_run", project_id=created.data["id"])
    rid = run.data["run_id"]
    text = json.loads(brief)["summary"]
    await say(mcp, "line", action="add_input", run_id=rid, input={"kind": "text", "text": text})
    model_only(mcp, rid)
    await say(mcp, "line", action="advance", run_id=rid)
    # detail="full": a work request already printed in an earlier reply (an ``advance`` on a
    # fast or slow machine) reads "(same request as before)" in a plain wait. That is by
    # design for the AI, which saw the text; the helper wants the text whatever the timing.
    state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=45, detail="full")
    for _ in range(max_steps):
        status = state.data["status"]
        if status == "completed":
            break
        blocking = state.data["blocking"]
        if status == "waiting_user":
            answers = {q["id"]: q["options"][0] for q in blocking["questions"]}
            await say(mcp, "line", action="answer", run_id=rid, answers=answers)
        elif status == "waiting_agent":
            station = blocking["station"]
            work = blocking["work"][0]
            seen.work.append((station, work["id"], work["instructions"]))
            if station == "analysis":
                content = brief
            elif station == "build":
                content = source
            elif station == "visual_verify":
                if stop_at_visual:
                    return state, rid, seen
                await read_checklist(mcp, rid, work["instructions"], seen)
                content = json.dumps(verdict(work["id"], work["instructions"], {}))
            else:
                raise AssertionError(f"unexpected work at {station}: {state.text}")
            await say(
                mcp,
                "line",
                action="submit",
                run_id=rid,
                station=station,
                work_id=work["id"],
                content=content,
            )
            await say(mcp, "line", action="advance", run_id=rid)
        elif status == "running":
            pass
        else:
            seen.stops.append(state.text)
            raise AssertionError(f"part {part} stopped: {state.text}")
        state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=45, detail="full")
    return state, rid, seen


def run_dir(mcp: Mcp, rid: str) -> Path:
    runs = list(mcp.data_dir.glob(f"projects/*/runs/{rid}"))
    assert len(runs) == 1
    return runs[0]


def delivered_stl(mcp: Mcp, rid: str) -> Path:
    found = sorted((run_dir(mcp, rid) / "deliverables").glob("*.stl"))
    assert len(found) == 1, found
    return found[0]


def referee(part: str, stl: Path) -> dict[str, Any]:
    """The independent bench referee on the delivered STL (``bench/validate.py``, a subprocess)."""
    uv = shutil.which("uv")
    cmd = (
        [uv, "run", str(BENCH / "validate.py"), BENCH_IDS[part], str(stl)]
        if uv
        else [sys.executable, str(BENCH / "validate.py"), BENCH_IDS[part], str(stl)]
    )
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=300)
    return json.loads(proc.stdout.strip().splitlines()[-1])


def visual_renders(mcp: Mcp, rid: str) -> list[Path]:
    """Every sheet any visual attempt drew (first sheets and follow-up views)."""
    return sorted((run_dir(mcp, rid) / "stations").glob("05-visual_verify/attempt-*/*.png"))

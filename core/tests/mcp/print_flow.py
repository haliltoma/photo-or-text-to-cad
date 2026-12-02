"""Drives a part through the WHOLE real line, printing included: stdio MCP client -> MCP server ->
daemon -> real stations -> real build123d -> real OrcaSlicer (shared test home).

The AI's part is played honestly: it searches and proposes the print setup with the MCP
actions, writes the brief and the model source, and gives honest verdicts. The USER's part is
played by callbacks: confirming the setup card, choosing an orientation, answering the
feedback question. Nothing here knows a printer: ``printer`` is a key of ``PRINTERS``.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from cadai_core.brief import (
    DesignBrief,
    Dim,
    Expectations,
    Parameter,
    Placement,
    PrintIntent,
    Source,
)
from tests.stations._print_support import PRINTERS

from .conftest import Mcp
from .real_parts import honest, read_checklist, run_dir, say

ANALYZER_FAKE = "tests.stations._print_support:analyze"
STAGES = ("printability", "slice", "feedback", "deliver")


def user_dim(v: float) -> Dim:
    return Dim(value=v, source=Source.USER)


def make_brief(
    title: str,
    summary: str,
    params: dict[str, float],
    size: tuple[float, float, float],
    bbox_min: tuple[float, float, float],
    volume: float,
    *,
    notes: str | None = None,
) -> str:
    brief = DesignBrief(
        title=title,
        summary=summary,
        route="parametric",
        placement=Placement(description="bbox_min " + str(bbox_min) + ", Z=0 is the print bed"),
        parameters=tuple(Parameter(name=n, label=n, dim=user_dim(v)) for n, v in params.items()),
        expectations=Expectations(
            size=tuple(user_dim(v) for v in size),  # type: ignore[arg-type]
            bbox_min=bbox_min,
            volume_mm3=volume,
            solids=1,
        ),
        intent=PrintIntent(purpose=summary, orientation_notes=notes),
    )
    return brief.model_dump_json()


L_PARAMS = {"base": 40.0, "depth": 30.0, "height": 40.0, "t": 3.0}
L_SOURCE = """from build123d import *

PARAMS = {"base": 40.0, "depth": 30.0, "height": 40.0, "t": 3.0}
P = PARAMS
MIN3 = (Align.MIN, Align.MIN, Align.MIN)
result = Box(P["base"], P["depth"], P["t"], align=MIN3) + Box(
    P["t"], P["depth"], P["height"], align=MIN3
)
"""
L_BRIEF = make_brief(
    "L braket",
    "40x30x40 mm L braket, 3 mm kalinlik",
    L_PARAMS,
    (40.0, 30.0, 40.0),
    (0.0, 0.0, 0.0),
    40 * 30 * 3 + 3 * 30 * 40 - 3 * 30 * 3,
)

T_PARAMS = {"bar_w": 40.0, "bar_t": 6.0, "stem_w": 8.0, "stem_h": 24.0, "depth": 10.0}
T_SOURCE = """from build123d import *

PARAMS = {"bar_w": 40.0, "bar_t": 6.0, "stem_w": 8.0, "stem_h": 24.0, "depth": 10.0}
P = PARAMS
MIN_Z = (Align.CENTER, Align.CENTER, Align.MIN)
stem = Box(P["stem_w"], P["depth"], P["stem_h"], align=MIN_Z)
bar = Pos(0, 0, P["stem_h"]) * Box(P["bar_w"], P["depth"], P["bar_t"], align=MIN_Z)
result = stem + bar
"""
T_BRIEF = make_brief(
    "T parca",
    "40 mm genis, 30 mm yuksek T parca: ustte kol, altta govde",
    T_PARAMS,
    (40.0, 10.0, 30.0),
    (-20.0, -5.0, 0.0),
    40 * 10 * 6 + 8 * 10 * 24,
    notes="T'nin kolu modellendigi gibi ustte dursun",
)

PLATE_PARAMS = {"px": 400.0, "py": 30.0, "pz": 5.0}
PLATE_SOURCE = """from build123d import *

PARAMS = {"px": 400.0, "py": 30.0, "pz": 5.0}
P = PARAMS
result = Box(P["px"], P["py"], P["pz"], align=(Align.MIN, Align.MIN, Align.MIN))
"""
PLATE_BRIEF = make_brief(
    "Uzun plaka",
    "400x30x5 mm duz plaka",
    PLATE_PARAMS,
    (400.0, 30.0, 5.0),
    (0.0, 0.0, 0.0),
    400 * 30 * 5,
)


@dataclass
class Flow:
    """What happened in one driven run."""

    rid: str
    state: Any
    questions: list[tuple[str, str, tuple[str, ...]]] = field(default_factory=list)
    answers: dict[str, str] = field(default_factory=dict)
    proposals: list[str] = field(default_factory=list)
    work: list[tuple[str, str]] = field(default_factory=list)
    reruns: list[str] = field(default_factory=list)
    marks: dict[str, bool] = field(default_factory=dict)
    refusals: list[str] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)


def gate(mcp: Mcp) -> dict[str, Any]:
    return mcp.gate


def daemon_get(mcp: Mcp, path: str) -> Any:
    info = gate(mcp)
    resp = httpx.get(
        f"http://127.0.0.1:{info['port']}{path}",
        headers={"Authorization": f"Bearer {info['token']}"},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def daemon_put(mcp: Mcp, path: str, body: dict[str, Any]) -> Any:
    info = gate(mcp)
    resp = httpx.put(
        f"http://127.0.0.1:{info['port']}{path}",
        headers={"Authorization": f"Bearer {info['token']}"},
        json=body,
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def daemon_post(mcp: Mcp, path: str, body: dict[str, Any]) -> httpx.Response:
    """A request as the APP makes it: the token, and no ``X-Cadai-Client`` header."""
    info = gate(mcp)
    return httpx.post(
        f"http://127.0.0.1:{info['port']}{path}",
        headers={"Authorization": f"Bearer {info['token']}"},
        json=body,
        timeout=30,
    )


def station_seconds(mcp: Mcp, rid: str) -> dict[str, float]:
    """Wall time of the latest attempt of each print station (the run's own timestamps)."""
    from datetime import datetime

    run = daemon_get(mcp, f"/v1/runs/{rid}")
    out: dict[str, float] = {}
    for st in run["stations"]:
        if st["id"] not in STAGES:
            continue
        total = 0.0
        for a in st["attempts"]:
            if a["started_at"] and a["finished_at"]:
                total += (
                    datetime.fromisoformat(a["finished_at"])
                    - datetime.fromisoformat(a["started_at"])
                ).total_seconds()
        out[st["id"]] = total
    return out


async def propose_setup(mcp: Mcp, printer: str) -> str:
    """The AI's part of the setup: search for real profiles, then PROPOSE them."""
    want = PRINTERS[printer]
    m = await say(mcp, "project", action="printers", kind="machine", name=want["machine"])
    machine = m.data["items"][0]["id"]
    ids: dict[str, str] = {"machine": machine}
    for kind in ("filament", "process"):
        r = await say(
            mcp, "project", action="printers", kind=kind, name=want[kind], machine=machine
        )
        ids[kind] = next(i["id"] for i in r.data["items"] if i["id"].endswith("/" + want[kind]))
    reply = await say(
        mcp,
        "project",
        action="print_setup",
        machine=ids["machine"],
        filament=ids["filament"],
        process=ids["process"],
    )
    assert "NOT confirmed" in reply.text
    return reply.text


def worst_orientation(question_text: str, options: tuple[str, ...]) -> str:
    """The option with the MOST support (what a user who insists on the modelled way chooses)."""
    best, pick = -1.0, options[0]
    for line in question_text.splitlines():
        found = re.match(r"\s*(\d+)\..*destek ([\d,.]+) cm³", line)
        if found:
            support = float(found.group(2).replace(",", "."))
            if support > best:
                best = support
                pick = next(o for o in options if o.startswith(f"{found.group(1)}. "))
    return pick


Picker = Callable[[str, tuple[str, ...]], str]


async def drive_print(
    mcp: Mcp,
    brief: str,
    source: str,
    *,
    printer: str = "prusa",
    orientation: Picker | None = None,
    feedback: Picker | None = None,
    max_steps: int = 40,
    stop_at_halt: bool = False,
    before_advance: Callable[[Mcp, str], None] | None = None,
    decide: str = "mcp",
    bed: Picker | None = None,
) -> Flow:
    """``decide="app"``: the user's decisions are answered the way the app does (HTTP, no MCP
    header); the AI first tries ``line answer`` and the daemon must refuse it."""
    created = await say(mcp, "project", action="create", name="print flow")
    run = await say(mcp, "project", action="new_run", project_id=created.data["id"])
    rid = run.data["run_id"]
    flow = Flow(rid=rid, state=None)
    text = json.loads(brief)["summary"]
    await say(mcp, "line", action="add_input", run_id=rid, input={"kind": "text", "text": text})
    if before_advance is not None:
        before_advance(mcp, rid)
    await say(mcp, "line", action="advance", run_id=rid)
    state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=120)
    for _ in range(max_steps):
        flow.texts.append(state.text)
        status = state.data["status"]
        if status == "completed":
            break
        blocking = state.data.get("blocking") or {}
        if status == "waiting_user":
            answers = {}
            for q in blocking["questions"]:
                flow.marks[q["id"]] = bool(q.get("decision"))
                flow.questions.append((q["id"], q["text"], tuple(q["options"])))
                if q["id"].startswith("print_setup_"):
                    answers[q["id"]] = "Onayla"
                elif q["id"].startswith("print_bed_"):
                    pick = bed or (
                        lambda t, o: next((x for x in o if x.startswith("High Temp")), o[-1])
                    )
                    answers[q["id"]] = pick(q["text"], tuple(q["options"]))
                elif q["id"] == "printability.orientation":
                    pick = orientation or (lambda t, o: o[0])
                    answers[q["id"]] = pick(q["text"], tuple(q["options"]))
                elif q["id"].startswith("feedback.r"):
                    pick = feedback or (lambda t, o: o[0])
                    answers[q["id"]] = pick(q["text"], tuple(q["options"]))
                else:
                    answers[q["id"]] = q["options"][0]
            flow.answers.update(answers)
            decisions = {k: v for k, v in answers.items() if flow.marks.get(k)}
            if decide == "app" and decisions:
                refused = await mcp.call("line", action="answer", run_id=rid, answers=decisions)
                assert refused.is_error and "this decision is the user's" in refused.text
                flow.refusals.append(refused.text)
                posted = daemon_post(mcp, f"/v1/runs/{rid}/answers", {"answers": answers})
                assert posted.status_code == 202, posted.text
            else:
                await say(mcp, "line", action="answer", run_id=rid, answers=answers)
        elif status == "waiting_agent":
            station, item = blocking["station"], blocking["work"][0]
            flow.work.append((station, item["id"]))
            if station == "printability":
                assert item["id"] == "print_setup", item
                assert "ASK THE USER" in item["instructions"]
                flow.proposals.append(await propose_setup(mcp, printer))
                await say(mcp, "line", action="advance", run_id=rid)
            else:
                if station == "analysis":
                    content = brief
                elif station == "build":
                    content = source
                elif station == "visual_verify":
                    await read_checklist(mcp, rid, item["instructions"], _Seen())
                    content = json.dumps(honest()(item["id"], item["instructions"], {}))
                else:
                    raise AssertionError(f"unexpected work at {station}: {state.text}")
                await say(
                    mcp,
                    "line",
                    action="submit",
                    run_id=rid,
                    station=station,
                    work_id=item["id"],
                    content=content,
                )
                await say(mcp, "line", action="advance", run_id=rid)
        elif status == "running":
            pass
        elif status == "halted" and any(
            c["id"] == "feedback.rerun" for c in blocking.get("checks", [])
        ):
            # the user accepted suggestions: the AI re-runs the station the gate names
            target = next(c for c in blocking["checks"] if c["id"] == "feedback.rerun")[
                "fix_station"
            ]
            flow.reruns.append(target)
            await say(mcp, "line", action="rerun", run_id=rid, station=target)
        elif stop_at_halt:
            break
        else:
            raise AssertionError(f"stopped: {state.text}")
        state = await say(mcp, "line", action="wait", run_id=rid, timeout_s=120)
    flow.state = state
    return flow


class _Seen:
    def __init__(self) -> None:
        self.checklists: list[str] = []
        self.checklist_ids: list[str] = []


def artifacts_of(mcp: Mcp, rid: str, station: str) -> dict[str, Path]:
    """Role -> file of the current artifacts of one station, read from the run directory."""
    out: dict[str, Path] = {}
    base = run_dir(mcp, rid)
    for a in daemon_get(mcp, f"/v1/runs/{rid}/artifacts?current=true&station={station}")[
        "artifacts"
    ]:
        out[a["meta"].get("role") or a["kind"]] = base / a["path"]
    return out


def timing_line(label: str, seconds: dict[str, float], note: str = "") -> str:
    total = sum(seconds.values())
    parts = ", ".join(f"{k} {v:.1f}s" for k, v in seconds.items())
    return f"[8-11 timing] {label}: {parts}; total {total:.1f}s {note}".strip()


def wait_seconds(seconds: float) -> None:
    time.sleep(seconds)

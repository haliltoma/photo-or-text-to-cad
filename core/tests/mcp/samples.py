"""Realistic RunSummary payloads (shape of core/API.md) for render and budget tests."""

from __future__ import annotations

from typing import Any

from cadai_core.contracts import STATION_ORDER

RID = "r_0123456789abcdef01234567"
PID = "p_89abcdef0123456789abcdef"


def stations(**status: str) -> list[dict[str, Any]]:
    """All 11 stations pending, with overrides ``name=status``, ``name=status:attempts`` or
    ``name=status:attempts:failed_gates`` (every failed gate is an evaluated gate)."""
    out = []
    for sid in STATION_ORDER:
        raw = status.get(sid.value, "pending")
        state, attempts, failed = (
            (raw.split(":") + ["0", "0"])[:3] if ":" in raw else (raw, "0", "0")
        )
        out.append(
            {
                "id": sid.value,
                "status": state,
                "attempts": int(attempts),
                "gate_attempts": int(failed),
                "failed_gates": int(failed),
            }
        )
    return out


def summary(
    status: str,
    sts: list[dict[str, Any]],
    halted_at: str | None = None,
    blocking: dict[str, Any] | None = None,
    route: str | None = "parametric",
) -> dict:
    return {
        "run_id": RID,
        "project_id": PID,
        "status": status,
        "revision": 12,
        "route": route,
        "halted_at": halted_at,
        "stations": sts,
        "blocking": blocking,
    }


def check(**over: Any) -> dict[str, Any]:
    base = {
        "id": "hole.2.position",
        "status": "failed",
        "expected": "x=10.0 mm",
        "actual": "x=12.4 mm",
        "message": "hole 2 is 2.4 mm off its planned position",
        "fix_hint": "move hole 2 by -2.4 mm along X in the build script",
        "fix_station": "build",
        "waivable": False,
    }
    return {**base, **over}


def blocking(
    station: str = "numeric_verify",
    checks: list[dict] | None = None,
    questions: list[dict] | None = None,
    error: str | None = None,
    text: str = "numeric_verify gate failed: 1 blocking check",
) -> dict[str, Any]:
    return {
        "station": station,
        "attempt": 2,
        "summary": text,
        "checks": [check()] if checks is None else checks,
        "questions": questions or [],
        "error": error,
    }


PASSED_4 = {"intake": "passed:1", "analysis": "passed:1", "route": "passed:1", "build": "passed:1"}


def running() -> dict:
    return summary("running", stations(**PASSED_4, numeric_verify="running:1"))


def idle() -> dict:
    return summary("idle", stations(), route=None)


def halted() -> dict:
    return summary(
        "halted", stations(**PASSED_4, numeric_verify="failed:2:1"), "numeric_verify", blocking()
    )


def waiting() -> dict:
    qs = [
        {"id": "wall_mm", "text": "What wall thickness do you want?", "options": [], "unit": "mm"}
    ]
    return summary(
        "waiting_user",
        stations(intake="passed:1", analysis="waiting_user:1"),
        "analysis",
        blocking("analysis", [], qs, text="1 question(s) need an answer"),
    )


def completed(waived: bool = False) -> dict:
    done = {s.value: "passed:1" for s in STATION_ORDER}
    if waived:
        done["visual_verify"] = "passed_waived:2:1"
    sts = stations(**done)
    if waived:
        sts[5]["waived"] = 1
    return summary("completed", sts)


def cancelled() -> dict:
    return summary("cancelled", stations(intake="passed:1", analysis="passed:1"))


def waiting_agent(work: list[dict] | None = None) -> dict:
    """The run waits for the AI: analysis asked for a design brief."""
    work = (
        work
        if work is not None
        else [
            {
                "id": "brief",
                "kind": "design_brief",
                "instructions": (
                    "Submit the design brief as JSON with the keys name, parts[] "
                    "(id, shape, dimensions in mm) and holes[] (part, x, y, diameter). "
                    "Derive every number from the user's request; do not invent any."
                ),
            }
        ]
    )
    b = blocking("analysis", [], None, text=f"{len(work)} work item(s) requested from the AI")
    b["work"] = work
    return summary(
        "waiting_agent", stations(intake="passed:1", analysis="waiting_agent:1"), "analysis", b
    )


def cancelling() -> dict:
    return {
        **summary("running", stations(intake="passed:1", build="running:1")),
        "cancelling": True,
    }

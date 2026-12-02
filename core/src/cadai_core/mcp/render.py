"""``RunSummary`` (and friends) as short text that tells the model what to do next."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from cadai_core.contracts import STATION_ORDER

_STATION_RANK = {s.value: i for i, s in enumerate(STATION_ORDER)}
_GROUP_ORDER = (
    "passed",
    "passed_waived",
    "skipped",
    "running",
    "failed",
    "waiting_user",
    "waiting_agent",
    "pending",
)
MAX_CHECKS_SHOWN = 3
MAX_QUESTIONS_SHOWN = 8
MAX_QUESTION_CHARS = 2000  # per question; a longer one is cut with an explicit note
MAX_WORK_SHOWN = 4
MAX_FULL_CHARS = 6000  # detail=full: the stopped station in full, never the whole Run
SAME_REQUEST = "(same request as before; full text: line status detail=full)"


def _clip(text: str, limit: int = 200) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _question_lines(q: dict[str, Any]) -> list[str]:
    """One question in full: id, the text with its line breaks (quoted), options, unit."""
    text = "\n".join(line.rstrip() for line in q["text"].replace("\r\n", "\n").split("\n"))
    cut = len(text) > MAX_QUESTION_CHARS
    body = text[:MAX_QUESTION_CHARS].rstrip() if cut else text.strip()
    lines = [f"[{q['id']}]", *(f"> {line}" if line else ">" for line in body.split("\n"))]
    if cut:
        lines.append("> [truncated: the full text is in the app]")
    if q.get("options"):
        lines.append("options: " + " | ".join(q["options"]))
    if q.get("unit"):
        lines.append(f"unit: {q['unit']}")
    return lines


def _val(value: Any) -> str:
    return _clip(value if isinstance(value, str) else json.dumps(value, separators=(",", ":")), 120)


def _stations_line(stations: list[dict[str, Any]]) -> str:
    groups: dict[str, list[str]] = {}
    for st in stations:
        label = st["id"]
        failed = st.get("failed_gates", 0)  # waiting turns are not failures: never counted
        if failed > 0:
            label += f" ({failed} failed gate{'s' if failed > 1 else ''})"
        if st["status"] == "passed_waived":
            label += f" [{st.get('waived', 0)} waived]"
        groups.setdefault(st["status"], []).append(label)
    parts = []
    for status in _GROUP_ORDER:
        if status in groups:
            parts.append(f"{status.replace('_', ' ')}: {', '.join(groups[status])}")
    return "Stations: " + " | ".join(parts)


def _check_lines(check: dict[str, Any]) -> list[str]:
    facts = []
    if check.get("expected") is not None:
        facts.append(f"expected {_val(check['expected'])}")
    if check.get("actual") is not None:
        facts.append(f"measured {_val(check['actual'])}")
    head = f"- {check['id']} [{check['status']}]"
    if facts:
        head += ": " + ", ".join(facts)
    if check.get("message"):
        head += ". " + _clip(check["message"])
    lines = [head]
    if check.get("fix_hint"):
        where = f" (fix at station: {check['fix_station']})" if check.get("fix_station") else ""
        lines.append(f"  fix: {_clip(check['fix_hint'])}{where}")
    if check.get("waivable"):
        lines.append("  waivable: only the user can accept this, in the app. Never work around it.")
    return lines


def _halted_next(blocking: dict[str, Any], halted_at: str | None) -> str:
    checks = blocking["checks"]
    if blocking.get("error") and not checks:
        return (
            f"Next: the station crashed. Try line retry (re-runs {halted_at}); "
            "if it crashes again, tell the user."
        )
    if not checks:
        return f"Next: line retry (re-runs {halted_at})."
    fixable = [c for c in checks if not c.get("waivable")]
    if checks and not fixable:
        return (
            "Next: tell the user. Only they can accept these checks (in the app), then "
            "line advance continues. Or fix the cause and line retry."
        )
    stations = {c.get("fix_station") or halted_at for c in fixable}
    target = min(stations, key=lambda s: _STATION_RANK.get(s, 0))
    if target == halted_at and all(not c.get("fix_station") for c in fixable):
        text = f"Next: fix the cause, then line retry (re-runs {halted_at})."
    else:
        text = (
            f"Next: fix the cause at {target}, then line rerun station={target} "
            f"(re-runs {target} and every station after it)."
        )
    if len(fixable) < len(checks):
        text += " Waivable checks: only the user can accept them, in the app."
    return text


STOP_FOR_DECISION = (
    "Next: show the question(s) to the user in full and tell them in one sentence that their "
    "decision is pending in the app, then STOP. Do not call line wait or status in a loop: the "
    "app will tell you when it is your turn again."
)
STILL_WAITING = (
    "still waiting for the user's decision in the app; stop and wait for the app's message"
)


def waits_for_decision(s: dict[str, Any]) -> bool:
    """app_only and every open question is the user's decision (nothing the AI can relay)."""
    blocking = s.get("blocking") or {}
    qs = blocking.get("questions") or []
    return (
        s.get("status") == "waiting_user"
        and s.get("human_decisions") == "app_only"
        and bool(qs)
        and all(q.get("decision") for q in qs)
    )


def render_summary(
    s: dict[str, Any], *, full: bool = False, passed: list[str] | None = None
) -> str:
    """``full``: every question, check and work item of the stopped station, with the ids of its
    passing checks on one line (``passed``); capped at ``MAX_FULL_CHARS``."""
    text = _render(s, full, passed)
    if full and len(text) > MAX_FULL_CHARS:
        text = text[:MAX_FULL_CHARS] + "\n[truncated: the rest is in the artifacts, line artifacts]"
    return text


def _render(s: dict[str, Any], full: bool, passed: list[str] | None) -> str:
    status = s["status"]
    halted_at = s.get("halted_at")
    head = (
        f"Run {s['run_id']} (project {s['project_id']}) | route {s.get('route') or '-'} "
        f"| rev {s['revision']}"
    )
    lines = [head]
    stations = s["stations"]
    running = [st["id"] for st in stations if st["status"] == "running"]
    waived = [st["id"] for st in stations if st["status"] == "passed_waived"]
    blocking = s.get("blocking")

    if status == "idle":
        nxt = (
            "Next: line add_input (kind text, image or file) to give the line its brief, "
            "then line advance."
        )
        lines += ["Status: idle, not started.", _stations_line(stations), nxt]
    elif status == "running":
        where = f" at {', '.join(running)}" if running else ""
        if s.get("cancelling"):
            lines += [
                (
                    f"Status: running{where}, CANCELLING: a cancel was requested; the station "
                    "in flight is told to stop and its result is discarded."
                ),
                _stations_line(stations),
                "Next: line wait (it returns once the run is cancelled).",
            ]
        else:
            lines += [
                f"Status: running{where}.",
                _stations_line(stations),
                "Next: line wait (it returns when the run stops; do not poll).",
            ]
    elif status == "completed":
        verdict = "completed with warnings" if waived else "completed. Every station passed"
        lines += [f"Status: {verdict}.", _stations_line(stations)]
        if waived:
            lines.append(f"Warning: the user accepted failed checks at {', '.join(waived)}.")
        lines.append("Next: report the result to the user. line rerun station=<id> redoes work.")
    elif status == "cancelled":
        lines += [
            "Status: cancelled (final).",
            _stations_line(stations),
            "Next: project new_run for a fresh run.",
        ]
    elif status == "waiting_user" and blocking is not None:
        qs = blocking["questions"]
        who = f"{blocking['station']} (attempt {blocking['attempt']})"
        lines += [f"Status: waiting for the user at {who}.", _stations_line(stations)]
        shown = qs if full else qs[:MAX_QUESTIONS_SHOWN]
        lines.append("Questions (the user must see each one in full):")
        for q in shown:
            lines += _question_lines(q)
        if len(qs) > len(shown):
            lines.append(f"(+{len(qs) - len(shown)} more questions: use detail=full)")
        app_only = s.get("human_decisions") == "app_only"
        mine = [q for q in shown if not (app_only and q.get("decision"))]
        if app_only and len(mine) < len(shown):
            decisions = [q["id"] for q in shown if q.get("decision")]
            lines.append(
                f"DECISION for the user ({', '.join(decisions)}): the user decides in the app. "
                "You cannot answer it, and answering it is refused."
            )
        if not mine:
            lines.append(STOP_FOR_DECISION)
            return "\n".join(lines)
        example = json.dumps(
            {q["id"]: f"<reply to {q['id']}>" for q in mine} or {"<question_id>": "<reply>"},
            separators=(",", ":"),
            ensure_ascii=False,
        )
        lines.append(
            "Next: ask the user these questions, each one in full (do not shorten); do not "
            "guess the values. They may also answer in the app (line wait then shows the "
            "progress). "
            f"Then line answer with answers={example}."
        )
    elif status == "waiting_agent" and blocking is not None:
        lines += [
            (
                f"Status: waiting for YOUR work at {blocking['station']} "
                f"(attempt {blocking['attempt']})."
            ),
            _stations_line(stations),
            "Work requested (instructions verbatim):",
        ]
        work = blocking.get("work", [])
        cap = len(work) if full else MAX_WORK_SHOWN
        for w in work[:cap]:
            lines.append(f"- {w['id']} ({w['kind']}): {w['instructions']}")
        if len(work) > cap:
            lines.append(f"(+{len(work) - cap} more items: use detail=full)")
        first = work[0]["id"] if work else "<work_id>"
        if first == "print_setup":  # nothing to submit, and the user must be asked
            lines.append(
                "Next: ask the user as the instructions say, propose with project print_setup, "
                "then call line advance (there is nothing to submit)."
            )
            return "\n".join(lines)
        call = json.dumps(
            {
                "action": "submit",
                "run_id": s["run_id"],
                "station": blocking["station"],
                "work_id": first,
                "content": "<your work>",
            },
            separators=(",", ":"),
        )
        lines.append(
            f"Next: do the work yourself (do not ask the user), then call line with {call} "
            "for each item. submit never moves the line: after the last one call "
            "line advance."
        )
    elif status == "halted" and blocking is not None:
        lines += [
            f"Status: HALTED at {blocking['station']} (attempt {blocking['attempt']}).",
            _stations_line(stations),
            "Blocked: " + _clip(blocking["summary"]),
        ]
        if blocking.get("error"):
            lines.append("Error: " + _clip(blocking["error"]))
        checks = blocking["checks"]
        cap = len(checks) if full else MAX_CHECKS_SHOWN
        for c in checks[:cap]:
            lines += _check_lines(c)
        if len(checks) > cap:
            lines.append(f"(+{len(checks) - cap} more blocking checks: use detail=full)")
        lines.append(_halted_next(blocking, halted_at))
    else:  # halted by an interrupted run (no failed station), or an unforeseen shape
        lines += [
            f"Status: {status.replace('_', ' ')}.",
            _stations_line(stations),
            "Next: line advance resumes the line.",
        ]
    if full and passed:
        lines.append(f"Passed at the stopped station ({len(passed)}): " + ", ".join(passed))
    return "\n".join(lines)


class WorkMemory:
    """Which work requests this MCP session already showed in full (bounded, in memory).

    A run that waits for the AI shows the same request on every ``status``/``wait``; the long
    instructions are only worth their tokens the first time. A restarted server forgets, which
    errs on the side of showing the text again."""

    LIMIT = 256

    def __init__(self) -> None:
        self._seen: dict[tuple[str, str, int, str], str] = {}
        self._decision_waits: dict[tuple[str, int], None] = {}

    def seen_decision_wait(self, s: dict[str, Any]) -> bool:
        """True when this very state (run + revision) was already shown as "waiting for the
        user's decision": a model that polls gets one line, not the card again."""
        key = (s["run_id"], s["revision"])
        again = key in self._decision_waits
        self._decision_waits.pop(key, None)
        self._decision_waits[key] = None
        while len(self._decision_waits) > self.LIMIT:
            self._decision_waits.pop(next(iter(self._decision_waits)))
        return again

    def dedupe_record(self, s: dict[str, Any]) -> dict[str, Any]:
        """For detail=full: show everything, and remember that it was shown."""
        self.dedupe(s)
        return s

    def dedupe(self, s: dict[str, Any]) -> dict[str, Any]:
        """``s`` with the instructions of already shown work items replaced by a pointer."""
        blocking = s.get("blocking")
        if s.get("status") != "waiting_agent" or not blocking or not blocking.get("work"):
            return s
        out = []
        for w in blocking["work"]:
            key = (s["run_id"], blocking["station"], blocking["attempt"], w["id"])
            sig = hashlib.sha1(w["instructions"].encode()).hexdigest()
            if self._seen.get(key) == sig:
                out.append({**w, "instructions": SAME_REQUEST})
            else:
                if len(self._seen) >= self.LIMIT:
                    self._seen.pop(next(iter(self._seen)))
                self._seen[key] = sig
                out.append(w)
        return {**s, "blocking": {**blocking, "work": out}}

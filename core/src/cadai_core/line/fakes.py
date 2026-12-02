"""Scriptable fake stations for tests and demos.

A ``ScriptedStation`` looks up its behaviour by attempt number: attempt k uses
``script[k - 1]``; once the script runs out, the last step repeats (an empty script
always passes). Build steps with ``ok``, ``fail``, ``ask``, ``skip``, ``boom``, ``work``, ``need``.

A failing step reports one check per entry of ``Step.checks`` (id, waivable): the default is a
single non-waivable check ``dim``; ``fail(waivable=True)`` makes it waivable.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from cadai_core.contracts import (
    STATION_ORDER,
    ArtifactKind,
    Check,
    CheckStatus,
    GateResult,
    Question,
    Route,
    StationId,
    StationOutcome,
    WorkKind,
    WorkRequest,
)
from cadai_core.line.api import Station, StationContext

StepKind = Literal["ok", "fail", "ask", "skip", "boom", "work", "need"]


@dataclass(frozen=True)
class Step:
    kind: StepKind
    auto_fixable: bool = False
    not_checked: bool = False
    questions: tuple[str, ...] = ()
    reason: str = "not applicable"
    message: str = "scripted failure"
    artifacts: tuple[str, ...] = ()
    route: Route | None = None
    soft_fail: bool = False
    #: (check id, waivable) for each blocking check of a failing step.
    checks: tuple[tuple[str, bool], ...] = (("dim", False),)
    fix_station: StationId | None = None
    #: Work ids a ``work`` / ``need`` step asks the AI for.
    work_ids: tuple[str, ...] = ()


def ok(
    *, artifacts: Sequence[str] = (), route: Route | None = None, soft_fail: bool = False
) -> Step:
    """Gate passes. ``soft_fail`` adds a failed check that is not required (gate still passes)."""
    return Step("ok", artifacts=tuple(artifacts), route=route, soft_fail=soft_fail)


def fail(
    *,
    auto_fixable: bool = False,
    not_checked: bool = False,
    artifacts: Sequence[str] = (),
    waivable: bool = False,
    checks: Sequence[tuple[str, bool]] | None = None,
    fix_station: StationId | None = None,
) -> Step:
    """Gate fails through required checks that are failed (or not_checked).

    ``checks`` lists (id, waivable) pairs; by default one check ``dim`` whose waivability is
    ``waivable``. ``fix_station`` is copied onto every check.
    """
    return Step(
        "fail",
        auto_fixable=auto_fixable,
        not_checked=not_checked,
        artifacts=tuple(artifacts),
        fix_station=fix_station,
        checks=tuple(checks) if checks is not None else (("dim", waivable),),
    )


def ask(*question_ids: str) -> Step:
    return Step("ask", questions=tuple(question_ids))


def skip(reason: str = "not applicable") -> Step:
    return Step("skip", reason=reason)


def boom(message: str = "scripted crash") -> Step:
    """The station raises ``RuntimeError``."""
    return Step("boom", message=message)


def work(*work_ids: str) -> Step:
    """The station asks the AI for work (WAITING_AGENT), whatever was submitted."""
    return Step("work", work_ids=work_ids or ("brief",))


def need(work_id: str = "brief") -> Step:
    """The station needs a submission: without one it asks (WAITING_AGENT); a submission with
    the content ``bad`` fails the gate; any other content passes."""
    return Step("need", work_ids=(work_id,))


class ScriptedStation(Station):
    def __init__(
        self,
        station_id: StationId,
        script: Sequence[Step] = (),
        *,
        delay: float = 0.0,
        log: list[StationId] | None = None,
    ) -> None:
        self.id = station_id
        self.script = tuple(script)
        self.delay = delay
        self._log = log
        self._lock = threading.Lock()
        #: (run id, attempt) for every call, in call order.
        self.calls: list[tuple[str, int]] = []

    @property
    def call_count(self) -> int:
        with self._lock:
            return len(self.calls)

    def _step(self, attempt: int) -> Step:
        if not self.script:
            return ok()
        return self.script[min(attempt, len(self.script)) - 1]

    def run(self, ctx: StationContext) -> StationOutcome:
        with self._lock:
            self.calls.append((ctx.run.id, ctx.attempt))
            if self._log is not None:
                self._log.append(self.id)
        if self.delay:
            time.sleep(self.delay)
        step = self._step(ctx.attempt)
        ctx.progress(f"{self.id.value} attempt {ctx.attempt}: {step.kind}")
        if step.kind == "boom":
            raise RuntimeError(step.message)

        made = []
        for name in step.artifacts:
            path = ctx.attempt_dir / name
            path.write_text(f"{self.id.value}:{ctx.attempt}:{name}")
            made.append(ctx.add_artifact(path, ArtifactKind.REPORT))
        if step.route is not None:
            ctx.set_route(step.route)

        if step.kind in ("work", "need"):
            asked = tuple(
                WorkRequest(id=w, kind=WorkKind.OTHER, instructions=f"submit {w}")
                for w in step.work_ids
            )
            if step.kind == "work":
                return StationOutcome(work=asked, artifacts=tuple(made))
            latest = {r.id: ctx.submission(r.id) for r in asked}
            missing = tuple(r for r in asked if latest[r.id] is None)
            if missing:
                return StationOutcome(work=missing, artifacts=tuple(made))
            bad = [
                w
                for w, art in latest.items()
                if art is not None and ctx.artifact_path(art).read_text() == "bad"
            ]
            if bad:
                checks = tuple(
                    Check(
                        id=f"submission.{w}",
                        label=w,
                        status=CheckStatus.FAILED,
                        message=f"submission {w!r} is bad",
                        fix_hint="submit a corrected version, then rerun this station",
                        fix_station=self.id,
                    )
                    for w in bad
                )
                gate = GateResult(checks=checks, summary=f"{self.id.value} gate failed")
                return StationOutcome(gate=gate, artifacts=tuple(made))
        if step.kind == "skip":
            return StationOutcome(skipped_reason=step.reason, artifacts=tuple(made))
        if step.kind == "ask":
            questions = tuple(Question(id=q, text=f"{q}?") for q in step.questions)
            return StationOutcome(questions=questions, artifacts=tuple(made))
        if step.kind == "fail":
            status = CheckStatus.NOT_CHECKED if step.not_checked else CheckStatus.FAILED
            checks = tuple(
                Check(
                    id=cid,
                    label=cid.title(),
                    status=status,
                    message=step.message,
                    fix_hint="adjust the dimension",
                    waivable=waivable,
                    fix_station=step.fix_station,
                )
                for cid, waivable in step.checks
            )
            gate = GateResult(checks=checks, summary=f"{self.id.value} gate failed")
            return StationOutcome(gate=gate, auto_fixable=step.auto_fixable, artifacts=tuple(made))
        checks = [Check(id="ok", label="All good", status=CheckStatus.PASSED)]
        if step.soft_fail:
            checks.append(
                Check(
                    id="nice",
                    label="Nice to have",
                    status=CheckStatus.FAILED,
                    required=False,
                    message="cosmetic",
                )
            )
        gate = GateResult(checks=tuple(checks), summary=f"{self.id.value} gate passed")
        return StationOutcome(gate=gate, artifacts=tuple(made))


def build_line(
    scripts: Mapping[StationId, Sequence[Step]] | None = None,
    *,
    delay: float = 0.0,
    log: list[StationId] | None = None,
) -> dict[StationId, ScriptedStation]:
    """All eleven stations; those without a script always pass."""
    scripts = scripts or {}
    return {
        sid: ScriptedStation(sid, scripts.get(sid, ()), delay=delay, log=log)
        for sid in STATION_ORDER
    }

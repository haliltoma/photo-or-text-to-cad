"""Scripted stand-ins for the eleven stations (``--demo-stations``; phase 1 only)."""

from __future__ import annotations

import time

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

DEMO_QUESTION_ID = "demo_wall_mm"
DEMO_WORK_ID = "demo_work"
#: A submission with exactly this content fails the demo gate (the "corrected submission" flow).
DEMO_BAD_CONTENT = "bad"
_STEPS = 3


class DemoStation(Station):
    """Emits a few progress events over ``delay`` seconds, writes a small report, then passes.

    ``fail_at`` fails its first attempt only (a retry passes) with a check that cannot be
    waived and whose fix belongs in BUILD (when the station comes after BUILD).
    ``waive_at`` fails its first attempt only with a ``waivable`` cosmetic check, so the UI can
    show the "accept the warning" path. ``ask_at`` asks one question until it has been
    answered. ``work_at`` asks the AI for work (``demo_work``) until a submission exists; a
    submission whose content is ``bad`` fails the gate (fix: submit a corrected version, then
    rerun this station), any other content passes.
    """

    def __init__(
        self,
        station_id: StationId,
        *,
        delay: float = 0.3,
        fail_at: StationId | None = None,
        ask_at: StationId | None = None,
        waive_at: StationId | None = None,
        work_at: StationId | None = None,
    ) -> None:
        self.id = station_id
        self._delay, self._fail_at, self._ask_at = delay, fail_at, ask_at
        self._waive_at, self._work_at = waive_at, work_at

    def run(self, ctx: StationContext) -> StationOutcome:
        for step in range(1, _STEPS + 1):
            ctx.progress(f"{self.id.value}: step {step}/{_STEPS}", step / _STEPS)
            time.sleep(self._delay / _STEPS)

        if self.id is self._ask_at and DEMO_QUESTION_ID not in ctx.answers:
            return StationOutcome(
                questions=(
                    Question(
                        id=DEMO_QUESTION_ID, text="What wall thickness do you want?", unit="mm"
                    ),
                )
            )

        submitted = ctx.submission(DEMO_WORK_ID) if self.id is self._work_at else None
        if self.id is self._work_at and submitted is None:
            return StationOutcome(
                work=(
                    WorkRequest(
                        id=DEMO_WORK_ID,
                        kind=WorkKind.OTHER,
                        instructions=(
                            "Submit any short text as the demo design brief. The text 'bad' "
                            "makes the gate fail, to show the corrected-submission flow."
                        ),
                    ),
                )
            )

        report = ctx.attempt_dir / f"{self.id.value}.txt"
        report.write_text(f"demo report of {self.id.value}, attempt {ctx.attempt}\n")
        artifact = ctx.add_artifact(report, ArtifactKind.REPORT)
        if self.id is StationId.ROUTE:
            ctx.set_route(Route.PARAMETRIC)

        if submitted is not None and (
            ctx.artifact_path(submitted).read_text(encoding="utf-8").strip() == DEMO_BAD_CONTENT
        ):
            check = Check(
                id="demo.submission",
                label="Submitted work",
                status=CheckStatus.FAILED,
                message="the submitted demo work was rejected as 'bad'",
                fix_hint="submit a corrected version (anything but 'bad'), then rerun this station",
                fix_station=self.id,
            )
            gate = GateResult(checks=(check,), summary=f"{self.id.value} gate failed (demo)")
        elif self.id is self._waive_at and ctx.attempt == 1:
            check = Check(
                id="demo.finish",
                label="Surface finish",
                status=CheckStatus.FAILED,
                message="surface looks rough in the render",
                fix_hint="smooth the surface, or accept it if it is only cosmetic",
                waivable=True,
            )
            gate = GateResult(checks=(check,), summary=f"{self.id.value} gate failed (demo)")
        elif self.id is self._fail_at and ctx.attempt == 1:
            fix_station = (
                StationId.BUILD
                if STATION_ORDER.index(self.id) > STATION_ORDER.index(StationId.BUILD)
                else None
            )
            check = Check(
                id="demo.dimension",
                label="Overall width",
                status=CheckStatus.FAILED,
                expected=40.0,
                actual=38.5,
                tolerance=0.1,
                unit="mm",
                message="width is 1.5 mm short",
                fix_hint="increase the width parameter by 1.5",
                fix_station=fix_station,
            )
            gate = GateResult(checks=(check,), summary=f"{self.id.value} gate failed (demo)")
        else:
            gate = GateResult(
                checks=(Check(id="demo.ok", label="Demo check", status=CheckStatus.PASSED),),
                summary=f"{self.id.value} gate passed",
            )
        return StationOutcome(gate=gate, artifacts=(artifact,))


def build_demo_line(
    *,
    delay: float = 0.3,
    fail_at: StationId | None = None,
    ask_at: StationId | None = None,
    waive_at: StationId | None = None,
    work_at: StationId | None = None,
) -> dict[StationId, Station]:
    return {
        sid: DemoStation(
            sid, delay=delay, fail_at=fail_at, ask_at=ask_at, waive_at=waive_at, work_at=work_at
        )
        for sid in STATION_ORDER
    }

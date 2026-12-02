"""Station 3, ROUTE: how will the model be produced?

The brief already names a route; this station records it on the run and checks that this
version of the line can walk it and that the inputs fit it. Only the parametric route exists
in this phase; the others stop here with a clear reason instead of failing later.
"""

from __future__ import annotations

import json

from cadai_core.contracts import (
    ArtifactKind,
    Check,
    CheckStatus,
    GateResult,
    Route,
    StationId,
    StationOutcome,
)
from cadai_core.line.api import Station, StationContext
from cadai_core.stations import _text as T
from cadai_core.stations.analysis import load_brief
from cadai_core.stations.intake import category_counts, category_of, route_input_problem

SUPPORTED_ROUTES = frozenset({Route.PARAMETRIC})
L, M = T.ROUTE_LABEL, T.ROUTE_MSG


class RouteStation(Station):
    id = StationId.ROUTE

    def run(self, ctx: StationContext) -> StationOutcome:
        brief = load_brief(ctx)
        route = brief.route
        ctx.set_route(route)

        supported = route in SUPPORTED_ROUTES
        name = T.ROUTE_NAME[route.value]
        checks = [
            Check(
                id="route.supported",
                label=L["supported"],
                status=CheckStatus.PASSED if supported else CheckStatus.FAILED,
                message=M["supported_ok"]
                if supported
                else M["unsupported"].format(route=route.value),
                fix_hint=None if supported else M["unsupported_hint"],
                fix_station=None if supported else StationId.ANALYSIS,
                waivable=False,
            )
        ]

        categories = [category_of(a) for a in ctx.inputs()]
        problem = route_input_problem(route, categories)
        if problem is None:
            checks.append(
                Check(
                    id="route.inputs_match",
                    label=L["inputs_match"],
                    status=CheckStatus.PASSED,
                    message=M["inputs_ok"],
                )
            )
        else:
            checks.append(
                Check(
                    id="route.inputs_match",
                    label=L["inputs_match"],
                    status=CheckStatus.FAILED,
                    required=problem.blocking,
                    message=problem.message,
                    fix_hint=M["inputs_hint"] if problem.blocking else None,
                    fix_station=StationId.ANALYSIS if problem.blocking else None,
                    waivable=False,
                )
            )

        reason = M["reason"].format(route=name, inputs=T.inputs_phrase(category_counts(categories)))
        report = ctx.attempt_dir / "route.json"
        report.write_text(
            json.dumps(
                {
                    "route": route.value,
                    "supported": supported,
                    "reason": reason,
                    "inputs": category_counts(categories),
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        artifact = ctx.add_artifact(report, ArtifactKind.REPORT, {"report": "route"})

        gate = GateResult(checks=tuple(checks), summary="")
        blocking = len(gate.blocking)
        summary = (
            M["summary_ok"].format(route=name)
            if not blocking
            else M["summary_fail"].format(n=blocking)
        )
        return StationOutcome(
            gate=GateResult(checks=tuple(checks), summary=summary), artifacts=(artifact,)
        )

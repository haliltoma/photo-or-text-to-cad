"""NUMERIC_VERIFY station: the built model against the brief's numbers.

The gate is exactly the one ``verify_numeric`` returns. The station adds nothing and softens
nothing; it only feeds the function and keeps the evidence (a REPORT with every check, and the
hash of the STL that was measured, which DELIVER compares with what it ships).
"""

from __future__ import annotations

import json

from cadai_core.contracts import ArtifactKind, StationId, StationOutcome
from cadai_core.line.api import Station, StationContext

from ._brief_io import load_brief
from .build import load_built

REPORT_FILE = "numeric.json"


class NumericVerifyStation(Station):
    id = StationId.NUMERIC_VERIFY

    def run(self, ctx: StationContext) -> StationOutcome:
        # imported here: numpy/trimesh load slowly and the daemon warms them up in the background
        from cadai_core.verify import verify_numeric

        brief = load_brief(ctx)
        built = load_built(ctx)
        ctx.progress("Model özetin sayılarıyla karşılaştırılıyor")
        gate = verify_numeric(
            brief, built.measurements, built.features, ctx.artifact_path(built.stl)
        )
        report = ctx.attempt_dir / REPORT_FILE
        report.write_text(
            json.dumps(
                {
                    "stl_artifact": built.stl.id,
                    "stl_sha256": built.stl.sha256,
                    "status": gate.status.value,
                    "summary": gate.summary,
                    "checks": [c.model_dump(mode="json") for c in gate.checks],
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        art = ctx.add_artifact(
            report, ArtifactKind.REPORT, {"role": "numeric", "stl_sha256": built.stl.sha256}
        )
        return StationOutcome(gate=gate, artifacts=(art,))

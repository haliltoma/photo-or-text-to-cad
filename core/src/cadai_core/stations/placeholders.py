"""Stations that do not apply: MESH_PREP (mesh routes only) and the print stations of a line built
without a print environment.

A skipped station is shown as skipped, with its reason. It is never reported as passed.
"""

from __future__ import annotations

from cadai_core.contracts import (
    Check,
    CheckStatus,
    GateResult,
    Route,
    StationId,
    StationOutcome,
)
from cadai_core.line.api import Station, StationContext

PARAMETRIC_REASON = "Yalnızca mesh yolunda çalışır"
NOT_YET_REASON = "Baskı ortamı yapılandırılmamış"


class SkipUnlessMeshRoute(Station):
    """MESH_PREP. The parametric route has no mesh to repair or scale: skipped. Mesh routes
    (image to 3D, photogrammetry, existing file) are not supported yet and must not slip
    through unprepared, so they stop the line."""

    id = StationId.MESH_PREP

    def run(self, ctx: StationContext) -> StationOutcome:
        if ctx.run.route is Route.PARAMETRIC:
            return StationOutcome(skipped_reason=PARAMETRIC_REASON)
        route = ctx.run.route.value if ctx.run.route else "belirsiz"
        check = Check(
            id="mesh_prep.supported",
            label="Mesh hazırlığı",
            status=CheckStatus.FAILED,
            message=f"Mesh hazırlığı henüz desteklenmiyor (yol: {route}).",
            fix_hint="Parametrik yolu kullanın: modeli kaynak kodundan üretin.",
            waivable=False,
        )
        return StationOutcome(
            gate=GateResult(checks=(check,), summary="Mesh hazırlığı henüz desteklenmiyor.")
        )


class NotYetStation(Station):
    """BASILABİLİRLİK, DİLİMLEME, GERİ BESLEME of a line without a print environment (library use,
    tests): visibly skipped, not silently passed. The daemon always builds the real ones."""

    def __init__(self, station_id: StationId, reason: str = NOT_YET_REASON) -> None:
        self.id = station_id
        self._reason = reason

    def run(self, ctx: StationContext) -> StationOutcome:
        return StationOutcome(skipped_reason=self._reason)

"""Support code of the print-station tests: a mesh-based printability analyzer with the signature
of ``cadai_core.printability.analyze``, profile picks of three printers from three vendors, and
a slicer wrapper that can be told to misbehave.

The analyzer measures the real mesh (face normals, extents) for four candidate orientations.
It is a stand-in for the library that another part of the build writes: the stations call it
exactly the way they call the real one (``tests/stations/test_print_real_analyzer.py`` runs the
same line with the real library once it exists). The daemon can load it by name:
``--printability-analyzer tests.stations._print_support:analyze``.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

from cadai_core.backends.api import (
    PrinterLimits,
    ProfileKind,
    ProfileRef,
    SettingMismatch,
    SliceRequest,
    SliceResult,
)
from cadai_core.printing import (
    Calibration,
    Finding,
    FindingKind,
    Orientation,
    PrintabilityReport,
    PrintSetup,
    Region,
    Severity,
    Suggestion,
    SuggestionKind,
)
from cadai_core.slicer.orca import rotation_matrix
from cadai_core.verify.messages import num

CANDIDATES: tuple[tuple[tuple[float, float, float], str], ...] = (
    ((0.0, 0.0, 0.0), "modellendiği gibi"),
    ((180.0, 0.0, 0.0), "baş aşağı"),
    ((0.0, 90.0, 0.0), "Y ekseninde yatık"),
)
AXES = "XYZ"
OVERHANG_NZ = -math.cos(math.radians(45.0))


def evaluate(
    mesh: trimesh.Trimesh,
    rpy: tuple[float, float, float],
    label: str,
    volume: tuple[float, float, float],
) -> Orientation:
    m = mesh.copy()
    t = np.eye(4)
    t[:3, :3] = rotation_matrix(rpy)
    m.apply_transform(t)
    m.apply_translation([0, 0, -m.bounds[0][2]])
    ext = tuple(float(v) for v in m.extents)
    fits = all(e <= v + 1e-6 for e, v in zip(ext, volume, strict=True))
    normals, areas = m.face_normals, m.area_faces
    zc = m.triangles_center[:, 2]
    over = (normals[:, 2] < OVERHANG_NZ) & (zc > 0.2)
    flat = (normals[:, 2] < -0.99) & (zc < 0.2)
    overhang = float(areas[over].sum())
    support = float((areas[over] * np.abs(normals[over, 2]) * zc[over]).sum())
    contact = float(areas[flat].sum())
    score = support / 1000.0 + overhang / 1000.0 - contact / 10000.0 + 0.01 * ext[2]
    return Orientation(
        rpy_deg=rpy,
        label=label,
        support_volume_mm3=support,
        overhang_area_mm2=overhang,
        bed_contact_mm2=contact,
        height_mm=ext[2],
        fits=fits,
        score=score + (0.0 if fits else 1e6),
        reason=f"destek {support:.0f} mm3, yükseklik {ext[2]:.1f} mm",
    )


class SimpleAnalyzer:
    """``analyze(mesh_path, setup, limits, calibration=None, intent=None, *, orientation=None)``."""

    def __init__(self, *, brim_warning: bool = False) -> None:
        self.calls: list[dict[str, Any]] = []
        self.brim_warning = brim_warning

    def __call__(
        self,
        mesh_path: Path,
        setup: PrintSetup,
        limits: PrinterLimits,
        calibration: Calibration | None = None,
        intent: Any = None,
        *,
        orientation: Orientation | None = None,
    ) -> PrintabilityReport:
        self.calls.append({"mesh": Path(mesh_path), "orientation": orientation, "intent": intent})
        mesh = trimesh.load(mesh_path, force="mesh")
        cal = calibration or Calibration(machine=setup.machine, filament=setup.filament)
        evaluated = [evaluate(mesh, rpy, lab, limits.build_volume_mm) for rpy, lab in CANDIDATES]
        ranked = sorted(evaluated, key=lambda o: o.score)
        chosen = ranked[0]
        if orientation is not None:
            chosen = next(
                (o for o in evaluated if o.rpy_deg == orientation.rpy_deg),
                evaluate(mesh, orientation.rpy_deg, orientation.label, limits.build_volume_mm),
            )
        findings: list[Finding] = []
        suggestions: list[Suggestion] = []
        overrides: dict[str, Any] = {}
        reasons: dict[str, str] = {}
        if not chosen.fits:
            ext = mesh.copy()
            m = np.eye(4)
            m[:3, :3] = rotation_matrix(chosen.rpy_deg)
            ext.apply_transform(m)
            excess = [float(e) - float(v) for e, v in zip(ext.extents, limits.build_volume_mm)]
            axis = int(np.argmax(excess))
            findings.append(
                Finding(
                    id="build_volume.1",
                    kind=FindingKind.BUILD_VOLUME,
                    severity=Severity.BLOCKING,
                    value=excess[axis],
                    threshold=0.0,
                    unit="mm",
                    regions=(),
                    message=(
                        f"Parça tabla hacminden {AXES[axis]} ekseninde {num(excess[axis], 1)} mm "
                        f"taşıyor (parça {num(float(ext.extents[axis]), 1)} mm, hacim "
                        f"{num(limits.build_volume_mm[axis], 1)} mm)."
                    ),
                    method="bounding box",
                )
            )
        elif chosen.support_volume_mm3 > 0:
            findings.append(
                Finding(
                    id="overhang.1",
                    kind=FindingKind.OVERHANG,
                    severity=Severity.NEEDS_SETTING,
                    value=chosen.overhang_area_mm2,
                    threshold=0.0,
                    unit="mm2",
                    regions=(
                        Region(
                            center=(0.0, 0.0, chosen.height_mm / 2),
                            size=(1.0, 1.0, 1.0),
                            measure=chosen.overhang_area_mm2,
                            measure_unit="mm2",
                        ),
                    ),
                    message=(
                        f"{num(chosen.overhang_area_mm2, 0)} mm² çıkıntı destek gerektiriyor "
                        f"({num(chosen.support_volume_mm3 / 1000.0, 1)} cm³ destek)."
                    ),
                    suggestion_ids=("s.support",),
                    method="mesh normals",
                )
            )
            suggestions.append(
                Suggestion(
                    id="s.support",
                    kind=SuggestionKind.SETTING,
                    title="Desteği açın",
                    why="çıkıntı",
                    change={"key": "enable_support", "value": True},
                    applied=True,
                )
            )
            overrides["enable_support"] = True
            reasons["enable_support"] = "çıkıntı destek gerektiriyor"
        if self.brim_warning:
            findings.append(
                Finding(
                    id="bed_contact.1",
                    kind=FindingKind.BED_CONTACT,
                    severity=Severity.WARNING,
                    value=chosen.bed_contact_mm2,
                    threshold=400.0,
                    unit="mm2",
                    message="Tabla teması küçük.",
                    suggestion_ids=("s.brim",),
                    method="mesh normals",
                )
            )
            suggestions.append(
                Suggestion(
                    id="s.brim",
                    kind=SuggestionKind.SETTING,
                    title="Kenar (brim) ekleyin",
                    why="tabla teması küçük",
                    change={"key": "brim_type", "value": "outer_only", "also": {"brim_width": 5}},
                )
            )
        return PrintabilityReport(
            setup=setup,
            limits=limits,
            calibration=cal,
            orientations=tuple(ranked[:6]),
            chosen=chosen,
            findings=tuple(findings),
            suggestions=tuple(suggestions),
            overrides=overrides,
            override_reasons=reasons,
        )


analyze = SimpleAnalyzer()


# --------------------------------------------------------------------------- printers

#: Three vendors, three bed sizes: nothing in the line is written for any of them.
PRINTERS: dict[str, dict[str, str]] = {
    "prusa": {
        "machine": "Prusa MK4S 0.4",
        "filament": "Generic PLA @Prusa MK4S",
        "process": "0.20mm SPEED @MK4S 0.4",
    },
    "creality": {
        "machine": "Creality K2 Pro 0.4",
        "filament": "Generic PLA @K2 Pro-all",
        "process": "0.20mm Standard @Creality K2 Pro 0.4 nozzle",
    },
    # the setup of a real trial: PETG on a printer whose profile names no plate for PETG
    "prusa_petg": {
        "machine": "Prusa MK4S 0.4",
        "filament": "Prusament PETG @MK4S",
        "process": "0.20mm STRUCTURAL @MK4S 0.4",
    },
    "creality_petg": {
        "machine": "Creality K2 Pro 0.4",
        "filament": "Generic PETG @K2 Pro-all",
        "process": "0.20mm Standard @Creality K2 Pro 0.4 nozzle",
    },
    "prusa_pla": {
        "machine": "Prusa MK4S 0.4",
        "filament": "Prusament PLA @MK4S",
        "process": "0.20mm SPEED @MK4S 0.4",
    },
    "bambu": {
        "machine": "Bambu Lab A1 0.4",
        "filament": "Generic PLA @BBL A1",
        "process": "0.20mm Standard @BBL A1",
    },
}


def pick_setup(
    backend: Any, key: str, *, confirmed: bool = False, bed: str | None = None
) -> PrintSetup:
    """A print setup of one of ``PRINTERS``, resolved through the real slicer's profile search."""
    want = PRINTERS[key]
    machine = backend.search_profiles(ProfileKind.MACHINE, want["machine"], limit=1)[0]
    filament = next(
        r
        for r, _ in backend.compatible_profiles(machine, ProfileKind.FILAMENT, want["filament"], 5)
        if r.name == want["filament"]
    )
    process = next(
        r
        for r, _ in backend.compatible_profiles(machine, ProfileKind.PROCESS, want["process"], 5)
        if r.name == want["process"]
    )
    # ``bed=None``: name the plate the way the OLD code did (the printer's fallback); ``""``: leave
    # it to the line, as a proposal without ``bed_type`` does
    limits = backend.limits(machine, process)
    return PrintSetup(
        machine=machine,
        filament=filament,
        process=process,
        bed_type=limits.bed_type if bed is None else bed,
        confirmed=confirmed,
    )


class WrappedBackend:
    """The real slicer backend with a few methods replaced; everything else is forwarded."""

    def __init__(self, real: Any) -> None:
        self._real = real
        self.slice_calls: list[SliceRequest] = []
        self.compat: str | None = None  # "unknown" / "no" forces the answer
        self.slice_with: SliceRequest | None = None  # slice THIS instead of the request
        self.force_error: str | None = None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)

    def compatibility(self, machine: ProfileRef, filament: ProfileRef, process: ProfileRef) -> Any:
        from cadai_core.slicer.profiles import Compatibility

        if self.compat is not None:
            return Compatibility(self.compat)
        return self._real.compatibility(machine, filament, process)

    def slice(self, request: SliceRequest, out_dir: Path, timeout_s: float = 600.0) -> SliceResult:
        self.slice_calls.append(request)
        if self.force_error is not None:
            return SliceResult(ok=False, error=self.force_error, slicer_version="2.5.3")
        return self._real.slice(self.slice_with or request, out_dir, timeout_s)

    def verify(self, request: SliceRequest, result: SliceResult) -> tuple[SettingMismatch, ...]:
        return self._real.verify(request, result)

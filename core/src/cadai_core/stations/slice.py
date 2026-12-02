"""SLICE station: the verified STL becomes G-code that was checked against its profiles.

The request is the confirmed setup, the chosen orientation, the overrides the printability
report asked for and the settings the user accepted from FEEDBACK. ``backend.verify`` compares
the G-code's own settings dump with the resolved profiles; every difference is a failed,
NOT waivable check (a G-code with the wrong temperature must never be delivered). More checks
read the G-code itself: it stays inside the build volume, its layer count matches the height,
it uses filament, and it has support exactly when the analysis wanted support.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import cadai_core.stations._text_p as P
from cadai_core.backends.api import SlicerBackend, SliceReport, SliceRequest
from cadai_core.contracts import (
    ArtifactKind,
    Check,
    CheckStatus,
    GateResult,
    StationId,
    StationOutcome,
)
from cadai_core.line.api import Station, StationContext
from cadai_core.printing import PrintabilityReport
from cadai_core.verify.messages import num

from ._print_io import (
    ROLE_SLICE,
    ROLE_SLICE_MD,
    SKIPPED_MODEL_ONLY,
    SliceDoc,
    SlicerNotReady,
    SlicerProvider,
    accepted_overrides,
    load_printability,
    model_only,
)
from .build import load_built

DEFAULT_TIMEOUT_S = 600.0
#: Layer count tolerance: this share of the expected count, and never less than two layers.
LAYER_TOLERANCE = 0.05
#: G-code may reach this far beyond the printable area (skirt/brim lines are inside it anyway).
VOLUME_SLACK_MM = 0.5
_KEY = re.compile(r"[^a-z0-9_]+")


def _ok(cid: str, label: str, **kw: Any) -> Check:
    return Check(id=cid, label=label, status=CheckStatus.PASSED, **kw)


def _fail(cid: str, label: str, message: str, hint: str, station: StationId, **kw: Any) -> Check:
    return Check(
        id=cid,
        label=label,
        status=CheckStatus.FAILED,
        message=message,
        fix_hint=hint,
        fix_station=station,
        waivable=False,
        **kw,
    )


def _gate(checks: list[Check]) -> GateResult:
    bad = [c.label for c in checks if c.required and c.status is not CheckStatus.PASSED]
    return GateResult(checks=tuple(checks), summary=P.slice_summary(len(checks), bad))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def failure_route(error: str) -> tuple[StationId, str]:
    """Which station can fix a slicer failure, from the slicer's own words."""
    text = error.casefold()
    if any(w in text for w in ("sığm", "uyumlu değil", "profil", "tabla tipi")):
        return StationId.PRINTABILITY, P.SLICE_FAILED_HINT_PROFILE
    if any(w in text for w in ("izin verilmeyen", "aralık dışı", "geçersiz", "ayar")):
        return StationId.PRINTABILITY, P.SLICE_FAILED_HINT_SETTING
    if any(w in text for w in ("model dosyası", "boş", "üçgen")):
        return StationId.BUILD, P.SLICE_FAILED_HINT_MODEL
    return StationId.SLICE, P.SLICE_FAILED_HINT_RETRY


def _area_bounds(values: dict[str, Any]) -> tuple[float, float, float, float, float] | None:
    """``(xmin, ymin, xmax, ymax, height)`` of the machine's printable area."""
    try:
        points = []
        for pt in values["printable_area"]:
            x, y = str(pt).lower().split("x")
            points.append((float(x), float(y)))
        xs, ys = zip(*points, strict=True)
        return min(xs), min(ys), max(xs), max(ys), float(values["printable_height"])
    except (KeyError, ValueError, TypeError):
        return None


class SliceStation(Station):
    id = StationId.SLICE

    def __init__(
        self, slicer_provider: SlicerProvider, *, timeout_s: float = DEFAULT_TIMEOUT_S
    ) -> None:
        if timeout_s <= 0:
            raise ValueError("timeout_s must be positive")
        self._provider = slicer_provider
        self._timeout_s = timeout_s

    # ------------------------------------------------------------------ run

    def run(self, ctx: StationContext) -> StationOutcome:
        if model_only(ctx.run):
            return StationOutcome(skipped_reason=SKIPPED_MODEL_ONLY)
        try:
            backend = self._provider()
        except SlicerNotReady as exc:
            check = _fail(
                "slice.slicer",
                P.LABEL_SLICER,
                P.SLICER_MISSING_MSG.format(why=exc),
                P.SLICER_MISSING_HINT,
                StationId.PRINTABILITY,
            )
            return StationOutcome(gate=_gate([check]))
        report, _ = load_printability(ctx)
        built = load_built(ctx)
        stl = ctx.artifact_path(built.stl)
        stl_sha = _sha256(stl) if stl.is_file() else ""
        if stl_sha != built.stl.sha256:
            check = _fail(
                "slice.input",
                "Dilimlenecek STL",
                "Dilimlenecek STL, üretim istasyonunun kaydettiğiyle aynı değil.",
                "Üretimi yeniden çalıştırın (line rerun station=build).",
                StationId.BUILD,
            )
            return StationOutcome(gate=_gate([check]))

        overrides, reasons = self._overrides(ctx, backend, report)
        request = SliceRequest(
            model=str(stl),
            machine=report.setup.machine,
            filament=report.setup.filament,
            process=report.setup.process,
            bed_type=report.setup.bed_type,
            overrides=overrides,
            orientation_rpy_deg=report.chosen.rpy_deg,
        )
        ctx.progress("Dilimleniyor", 0.1)
        out_dir = ctx.attempt_dir / "slice"
        result = backend.slice(request, out_dir, timeout_s=self._timeout_s)
        if not result.ok or result.gcode is None or result.report is None:
            error = result.error or "bilinmeyen hata"
            station, hint = failure_route(error)
            check = _fail(
                "slice.ok", P.LABEL_SLICE_OK, P.SLICE_FAILED_MSG.format(why=error), hint, station
            )
            return StationOutcome(gate=_gate([check]))

        ctx.progress("G-code doğrulanıyor", 0.8)
        mismatches = backend.verify(request, result)
        gcode = Path(result.gcode)
        checks = [_ok("slice.ok", P.LABEL_SLICE_OK, actual=result.slicer_version)]
        checks += self._verify_checks(mismatches)
        checks += self._gcode_checks(backend, report, request, result.report, gcode, overrides)
        for w in result.report.warnings:
            checks.append(
                Check(
                    id=f"slice.warning.{_KEY.sub('_', w.casefold())[:40]}",
                    label=P.LABEL_WARN,
                    status=CheckStatus.FAILED,
                    required=False,
                    message=w,
                )
            )
        gate = _gate(checks)
        return StationOutcome(
            gate=gate,
            artifacts=self._write(
                ctx,
                backend,
                report,
                request,
                result,
                gcode,
                stl_sha,
                overrides,
                reasons,
                [m.model_dump(mode="json") for m in mismatches],
            ),
        )

    # ------------------------------------------------------------------ request

    @staticmethod
    def _overrides(
        ctx: StationContext, backend: SlicerBackend, report: PrintabilityReport
    ) -> tuple[dict[str, Any], dict[str, str]]:
        overrides = dict(report.overrides)
        reasons = dict(report.override_reasons)
        for key, (value, title) in accepted_overrides(ctx.run).items():
            overrides[key] = value
            reasons[key] = P.FEEDBACK_REASON.format(title=title)
        if "enable_support" not in overrides:
            try:
                profile = backend.resolve(report.setup.process).values
            except Exception:  # noqa: BLE001 - the slicer reports an unusable profile itself
                profile = {}
            if _truthy(profile.get("enable_support")):
                overrides["enable_support"] = False
                reasons["enable_support"] = P.SUPPORT_OFF_REASON
        return overrides, reasons

    # ------------------------------------------------------------------ checks

    @staticmethod
    def _verify_checks(mismatches: tuple[Any, ...]) -> list[Check]:
        if not mismatches:
            return [_ok("slice.verify", P.LABEL_VERIFY)]
        return [
            _fail(
                f"slice.verify.{_KEY.sub('_', m.key.casefold())}",
                f"{P.LABEL_VERIFY}: {m.key}",
                P.verify_mismatch(m.key, m.expected, m.actual),
                P.VERIFY_HINT,
                StationId.SLICE,
                expected=m.expected,
                actual=m.actual,
            )
            for m in mismatches
        ]

    def _gcode_checks(
        self,
        backend: SlicerBackend,
        report: PrintabilityReport,
        request: SliceRequest,
        sliced: SliceReport,
        gcode: Path,
        overrides: dict[str, Any],
    ) -> list[Check]:
        from cadai_core.slicer.gcode import GcodeError, parse_gcode

        checks: list[Check] = []
        try:
            facts = parse_gcode(gcode)
        except GcodeError as exc:
            return [
                _fail(
                    "slice.gcode",
                    P.LABEL_GCODE_VOLUME,
                    f"G-code okunamadı: {exc}",
                    P.SLICE_FAILED_HINT_RETRY,
                    StationId.SLICE,
                )
            ]
        # volume
        try:
            area = _area_bounds(backend.resolve(request.machine).values)
        except Exception:  # noqa: BLE001
            area = None
        problems: list[str] = []
        if area is not None and facts.bbox_xy is not None:
            xmin, ymin, xmax, ymax, height = area
            gx0, gy0, gx1, gy1 = facts.bbox_xy
            s = VOLUME_SLACK_MM
            for axis, lo, hi, g0, g1 in (
                ("X", xmin, xmax, gx0, gx1),
                ("Y", ymin, ymax, gy0, gy1),
            ):
                if g0 < lo - s or g1 > hi + s:
                    over = max(lo - g0, g1 - hi)
                    problems.append(f"{axis} ekseninde {num(over, 1)} mm taşıyor")
            top = max(facts.layer_zs) if facts.layer_zs else 0.0
            if top > height + s:
                problems.append(f"Z ekseninde {num(top - height, 1)} mm taşıyor")
            checks.append(
                _fail(
                    "slice.gcode.volume",
                    P.LABEL_GCODE_VOLUME,
                    P.gcode_volume_failed(problems),
                    P.GCODE_VOLUME_HINT,
                    StationId.PRINTABILITY,
                )
                if problems
                else _ok("slice.gcode.volume", P.LABEL_GCODE_VOLUME)
            )
        # layers: the count follows the height; support interface layers may be thinner than the
        # model's layer, which can only add layers, so the upper bound uses the thinnest one seen
        layer = _number(sliced.effective.get("layer_height"))
        first = _number(sliced.effective.get("initial_layer_print_height")) or layer
        if layer:
            height = report.chosen.height_mm
            observed = [
                h
                for h in (sliced.effective.get("layer_heights_observed") or [])
                if isinstance(h, int | float) and h > 0
            ]
            thinnest = min([layer, *observed])
            low = 1 + max(height - (first or layer), 0.0) / layer
            high = 1 + max(height - (first or layer), 0.0) / thinnest
            tol = max(2.0, LAYER_TOLERANCE * low)
            ok = low - tol <= sliced.layers <= high + tol
            checks.append(
                _ok("slice.layers", P.LABEL_LAYERS, expected=round(low, 1), actual=sliced.layers)
                if ok
                else _fail(
                    "slice.layers",
                    P.LABEL_LAYERS,
                    P.layers_mismatch(sliced.layers, low, height, layer),
                    P.LAYERS_HINT,
                    StationId.SLICE,
                    expected=round(low, 1),
                    actual=sliced.layers,
                )
            )
        # the temperatures the file really commands, against the usual ones for the material
        checks.extend(self._plausible_checks(backend, request, facts, sliced.effective))
        # filament
        checks.append(
            _fail(
                "slice.filament",
                P.LABEL_FILAMENT,
                P.FILAMENT_ZERO_MSG,
                P.FILAMENT_ZERO_HINT,
                StationId.BUILD,
            )
            if sliced.filament_mm <= 0
            else _ok("slice.filament", P.LABEL_FILAMENT, actual=round(sliced.filament_mm, 1))
        )
        # support
        wanted = _truthy(overrides.get("enable_support", False))
        checks.append(
            _fail(
                "slice.support",
                P.LABEL_SUPPORT,
                P.support_inconsistent(wanted, sliced.support_used),
                P.SUPPORT_HINT,
                StationId.SLICE,
                expected=wanted,
                actual=sliced.support_used,
            )
            if wanted != sliced.support_used
            else _ok("slice.support", P.LABEL_SUPPORT, expected=wanted, actual=sliced.support_used)
        )
        return checks

    @staticmethod
    def _plausible_checks(
        backend: SlicerBackend, request: SliceRequest, facts: Any, effective: dict[str, Any]
    ) -> list[Check]:
        """Warnings (never a stop) when the G-code heats the bed or the nozzle to something odd
        for the filament's type: a plate the profile defines nothing for once got 45 C for PETG."""
        from cadai_core.slicer import materials

        try:
            ftype = backend.resolve(request.filament).values.get("filament_type")
        except Exception:  # noqa: BLE001
            return []
        ftype = ftype[0] if isinstance(ftype, list) and ftype else ftype
        cls = materials.material_class(ftype if isinstance(ftype, str) else None)
        if cls is None:
            return []
        out: list[Check] = []
        for what, commanded, rng in (
            ("Tabla", {t for t in facts.bed_commanded if t > 0}, materials.RANGES[cls].bed),
            # the nozzle's standby and probing temperatures are commanded too: judge the set ones
            (
                "Nozül",
                {
                    t
                    for k in ("nozzle_temperature", "nozzle_temperature_initial_layer")
                    if (t := _number(effective.get(k))) is not None and t > 0
                },
                materials.RANGES[cls].nozzle,
            ),
        ):
            odd = sorted(t for t in commanded if not rng[0] <= t <= rng[1])
            if odd:
                out.append(
                    Check(
                        id=f"slice.plausible.{what.casefold().replace('ü', 'u')}",
                        label=P.LABEL_PLAUSIBLE,
                        status=CheckStatus.FAILED,
                        required=False,
                        message=P.plausible_message(what, odd, cls, rng),
                        fix_hint=P.PLAUSIBLE_HINT,
                        actual=odd,
                        expected=list(rng),
                    )
                )
        return out

    # ------------------------------------------------------------------ artifacts

    def _write(
        self,
        ctx: StationContext,
        backend: SlicerBackend,
        report: PrintabilityReport,
        request: SliceRequest,
        result: Any,
        gcode: Path,
        stl_sha: str,
        overrides: dict[str, Any],
        reasons: dict[str, str],
        mismatches: list[dict[str, Any]],
    ) -> tuple:
        sliced: SliceReport = result.report
        layer = _number(sliced.effective.get("layer_height")) or report.limits.layer_height_mm
        gsha = _sha256(gcode)
        doc = SliceDoc(
            report=sliced,
            slicer_version=result.slicer_version,
            machine=request.machine.name,
            filament=request.filament.name,
            process=request.process.name,
            bed_type=request.bed_type,
            overrides=overrides,
            override_reasons=reasons,
            orientation_rpy_deg=request.orientation_rpy_deg,
            stl_sha256=stl_sha,
            gcode_sha256=gsha,
            verified=not mismatches,
            mismatches=mismatches,
            warnings=list(sliced.warnings),
            height_mm=report.chosen.height_mm,
            layer_height_mm=layer,
        )
        folder = ctx.attempt_dir
        arts = [
            ctx.add_artifact(
                gcode,
                ArtifactKind.GCODE,
                {"role": "gcode", "stl_sha256": stl_sha, "verified": doc.verified},
            )
        ]
        if result.project_3mf and Path(result.project_3mf).is_file():
            arts.append(
                ctx.add_artifact(
                    Path(result.project_3mf), ArtifactKind.THREEMF, {"role": "slice_project"}
                )
            )
        data = folder / "slice.json"
        data.write_text(doc.model_dump_json(indent=2), encoding="utf-8")
        arts.append(
            ctx.add_artifact(
                data, ArtifactKind.REPORT, {"role": ROLE_SLICE, "overrides": overrides}
            )
        )
        md = folder / "slice.md"
        md.write_text(slice_markdown(doc, report), encoding="utf-8")
        arts.append(ctx.add_artifact(md, ArtifactKind.REPORT, {"role": ROLE_SLICE_MD}))
        return tuple(arts)


def _truthy(v: Any) -> bool:
    if isinstance(v, list):
        v = v[0] if v else None
    return v in (True, 1, "1", "true", "True")


def _number(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def slice_markdown(doc: SliceDoc, report: PrintabilityReport) -> str:
    r = doc.report
    support = "yok"
    if r.support_used:
        fraction = (r.support_filament_mm or 0.0) / r.filament_mm if r.filament_mm else 0.0
        support = f"var, filamentin {P.percent(fraction)}'si"
    lines = [
        "# Dilimleme raporu",
        "",
        f"- Yazıcı: {doc.machine}",
        f"- Filament: {doc.filament}",
        f"- Süreç: {doc.process}",
        f"- Tabla tipi: {doc.bed_type}",
        f"- Yön: {report.chosen.label}",
        f"- Tahmini süre: {P.duration(r.print_time_s)}",
        f"- Filament: {P.filament_amount(r.filament_mm, r.filament_g)}",
        *(f"- {line}" for line in P.effective_temperature_lines(r.effective)),
        f"- Katman: {r.layers} ({num(doc.layer_height_mm)} mm)",
        f"- Destek: {support}",
        f"- Dilimleyici: OrcaSlicer {doc.slicer_version}",
        "",
        "## Uygulanan ayarlar",
        "",
    ]
    if doc.overrides:
        for key, value in doc.overrides.items():
            reason = doc.override_reasons.get(key)
            lines.append(f"- {P.setting_line(key, value)}" + (f": {reason}" if reason else ""))
    else:
        lines.append("- Profil ayarlarına dokunulmadı.")
    lines += ["", "## G-code doğrulaması", ""]
    if doc.verified:
        lines.append(
            "- G-code'un kendi ayar dökümü seçilen profillerle ve ayarlarla birebir uyuşuyor."
        )
    for m in doc.mismatches:
        lines.append(f"- UYUŞMAZLIK {m['key']}: beklenen {m['expected']}, ölçülen {m['actual']}")
    if doc.warnings:
        lines += ["", "## Dilimleyici uyarıları", ""] + [f"- {w}" for w in doc.warnings]
    return "\n".join(lines) + "\n"

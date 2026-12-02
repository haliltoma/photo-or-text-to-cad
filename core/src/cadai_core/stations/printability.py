"""PRINTABILITY station: can this model be printed on THIS printer, and with which settings?

In order, each step ends the attempt when it cannot go on:

1. the run option ``print: false`` skips the station (and SLICE, FEEDBACK);
2. no ready slicer: the gate stays (the 100+ MB download is the user's decision, never silent);
3. no print setup: the AI is asked to ask the user and propose one;
4. the setup is unusable (profile missing, proven incompatible): the AI is asked / the gate stays;
5. the user has not confirmed the setup in THIS run: one question card, every run;
6. the printability library measures the verified STL against the printer's limits;
7. the findings become checks: blocking ones stay (not waivable); a needed setting is applied by
   the line itself (it is in the report's ``overrides``); warnings never block.

The printer, material and process come only from slicer profiles (nothing here names a printer).
"""

from __future__ import annotations

import importlib
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import cadai_core.stations._text_p as P
from cadai_core.backends.api import PrinterLimits, SlicerBackend
from cadai_core.brief import DesignBrief
from cadai_core.contracts import (
    Artifact,
    ArtifactKind,
    Check,
    CheckStatus,
    GateResult,
    Question,
    StationId,
    StationOutcome,
    WorkKind,
    WorkRequest,
)
from cadai_core.line.api import Station, StationContext
from cadai_core.printing import (
    Calibration,
    Finding,
    FindingKind,
    Orientation,
    PrintabilityReport,
    PrintSetup,
    Severity,
)
from cadai_core.slicer.bedtype import candidates as bed_candidates

from ._brief_io import load_brief
from ._print_io import (
    ROLE_HEATMAP,
    ROLE_PRINTABILITY,
    ROLE_SETUP,
    SKIPPED_MODEL_ONLY,
    SlicerNotReady,
    SlicerProvider,
    accepted_orientation,
    print_requested,
    same_rpy,
)
from .build import load_built
from .print_store import PrintStore, PrintStoreError, setup_identity

Analyzer = Callable[..., PrintabilityReport]
Summarizer = Callable[[PrintabilityReport], str]

SETUP_WORK_ID = "print_setup"
ORIENTATION_QUESTION_ID = "printability.orientation"
#: Two fitting orientations count as "close" when their scores differ by at most this share of
#: the better score. Data, not code: the question is only worth asking when the choice is open.
CLOSE_SCORE_RATIO = 0.10
MAX_ORIENTATION_CHOICES = 3

#: Which station fixes a blocking finding of each kind (the rest default to BUILD).
FIX_STATION: dict[FindingKind, StationId] = {
    FindingKind.BUILD_VOLUME: StationId.ANALYSIS,
    FindingKind.LAYER_HEIGHT: StationId.PRINTABILITY,
}


def _lazy_analyzer(*args: Any, **kwargs: Any) -> PrintabilityReport:
    module = importlib.import_module("cadai_core.printability")
    return module.analyze(*args, **kwargs)


def _lazy_summarizer(report: PrintabilityReport) -> str:
    module = importlib.import_module("cadai_core.printability")
    return module.summarize(report)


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


def _norm(text: str) -> str:
    return text.strip().casefold().replace("İ", "i").replace("ı", "i")


def _gate(checks: list[Check], orientation: str = "") -> GateResult:
    bad = [c.label for c in checks if c.required and c.status is not CheckStatus.PASSED]
    return GateResult(
        checks=tuple(checks), summary=P.printability_summary(len(checks), bad, orientation)
    )


class PrintabilityStation(Station):
    id = StationId.PRINTABILITY

    def __init__(
        self,
        slicer_provider: SlicerProvider,
        analyzer: Analyzer | None = None,
        *,
        store: PrintStore | None = None,
        summarizer: Summarizer | None = None,
    ) -> None:
        self._provider = slicer_provider
        self._analyzer = analyzer or _lazy_analyzer
        self._summarizer = summarizer
        self._store = store

    # ------------------------------------------------------------------ run

    def run(self, ctx: StationContext) -> StationOutcome:
        if not print_requested(ctx):
            return StationOutcome(skipped_reason=SKIPPED_MODEL_ONLY)
        try:
            backend = self._provider()
        except SlicerNotReady as exc:
            check = _fail(
                "printability.slicer",
                P.LABEL_SLICER,
                P.SLICER_MISSING_MSG.format(why=exc),
                P.SLICER_MISSING_HINT,
                StationId.PRINTABILITY,
            )
            return StationOutcome(gate=_gate([check]))

        setup_or_outcome = self._setup(ctx, backend)
        if isinstance(setup_or_outcome, StationOutcome):
            return setup_or_outcome
        setup, limits, compat_check = setup_or_outcome
        if compat_check.status is CheckStatus.FAILED and compat_check.required:
            return StationOutcome(gate=_gate([compat_check]))

        picked = self._bed(ctx, backend, setup)
        if isinstance(picked, StationOutcome):
            return picked
        setup, bed_reason = picked
        limits = limits.model_copy(update={"bed_type": setup.bed_type})  # never a silent default

        confirmed = self._confirm(ctx, backend, setup, limits)
        if isinstance(confirmed, StationOutcome):
            return confirmed

        brief = load_brief(ctx)
        built = load_built(ctx)
        stl = ctx.artifact_path(built.stl)
        calibration = self._calibration(setup)
        try:
            report = self._analyze(ctx, setup, limits, calibration, brief, stl)
        except _AnalyzerProblem as exc:
            return StationOutcome(gate=_gate([exc.check]))
        if isinstance(report, StationOutcome):
            return report
        report, orient_check = report
        return self._outcome(ctx, backend, report, compat_check, orient_check, brief, bed_reason)

    # ------------------------------------------------------------------ setup

    def _setup(
        self, ctx: StationContext, backend: SlicerBackend
    ) -> tuple[PrintSetup, PrinterLimits, Check] | StationOutcome:
        store = self._store
        try:
            setup = store.load_setup() if store is not None else None
        except PrintStoreError as exc:
            return self._work(P.SETUP_WORK_INSTRUCTIONS_BROKEN.format(why=exc))
        if setup is None:
            return self._work(P.SETUP_WORK_INSTRUCTIONS_NONE)
        try:
            limits = backend.limits(setup.machine, setup.process)
            backend.resolve(setup.filament)
        except Exception as exc:  # noqa: BLE001 - any profile problem: the setup must change
            return self._work(P.SETUP_WORK_INSTRUCTIONS_BROKEN.format(why=exc))
        verdict = _compatibility(backend, setup)
        if verdict == "no":
            check = _fail(
                "printability.compat",
                P.LABEL_COMPAT,
                P.COMPAT_NO_MSG.format(
                    machine=setup.machine.name,
                    filament=setup.filament.name,
                    process=setup.process.name,
                ),
                P.COMPAT_NO_HINT,
                StationId.PRINTABILITY,
            )
        elif verdict == "unknown":
            check = Check(
                id="printability.compat",
                label=P.LABEL_COMPAT,
                status=CheckStatus.NOT_CHECKED,
                required=False,
                message=P.COMPAT_UNKNOWN_MSG,
                fix_hint=P.COMPAT_UNKNOWN_HINT,
            )
        else:
            check = _ok("printability.compat", P.LABEL_COMPAT)
        return setup, limits, check

    @staticmethod
    def _work(instructions: str) -> StationOutcome:
        return StationOutcome(
            work=(
                WorkRequest(
                    id=SETUP_WORK_ID,
                    kind=WorkKind.OTHER,
                    instructions=instructions[:1200],
                ),
            )
        )

    def _bed(
        self, ctx: StationContext, backend: SlicerBackend, setup: PrintSetup
    ) -> tuple[PrintSetup, str] | StationOutcome:
        """The bed plate: named by the setup, decided by the filament profile's own evidence, or
        asked of the user (each option with its temperature). Never a silent default."""
        if setup.bed_type:
            return setup, P.bed_reason_given(setup.bed_type)
        choice = backend.choose_bed_type(setup.machine, setup.filament)
        if choice.bed_type:
            return setup.model_copy(update={"bed_type": choice.bed_type}), choice.reason
        qid = f"print_bed_{setup_identity(setup)}"
        options = [
            (o.plate, P.plate_option_text(o.plate, o.temp_c, o.initial_layer_c))
            for o in bed_candidates(choice)
        ]
        reply = ctx.answers.get(qid, "").strip()
        if not reply:
            question = Question(
                id=qid,
                text=P.bed_question(choice.reason, [t for _, t in options]),
                options=tuple(t for _, t in options),
            )
            return StationOutcome(questions=(question,))
        plate = next(
            (
                p
                for p, t in options
                if _norm(reply) == _norm(t) or _norm(reply).startswith(_norm(p))
            ),
            None,
        )
        if plate is None:
            return self._work(P.SETUP_WORK_INSTRUCTIONS_REPLY.format(reply=reply[:300]))
        return setup.model_copy(update={"bed_type": plate}), P.bed_reason_picked(
            plate, choice.reason
        )

    def _confirm(
        self, ctx: StationContext, backend: SlicerBackend, setup: PrintSetup, limits: PrinterLimits
    ) -> PrintSetup | StationOutcome:
        """The user's confirmation of THIS setup in THIS run (the id carries the setup's
        identity, so a changed setup is asked again)."""
        qid = f"print_setup_{setup_identity(setup)}"
        reply = ctx.answers.get(qid, "").strip()
        if not reply:
            card = P.setup_card(
                title=P.SETUP_TITLE_CONFIRMED if setup.confirmed else P.SETUP_TITLE_PROPOSED,
                machine=f"{setup.machine.name} ({setup.machine.vendor})",
                nozzle_mm=limits.nozzle_diameter_mm,
                volume_mm=limits.build_volume_mm,
                filament=f"{setup.filament.name} ({setup.filament.vendor})",
                process=setup.process.name,
                layer_mm=limits.layer_height_mm,
                bed_type=setup.bed_type,
                temperatures=_temperature_lines(backend, setup),
            )
            question = Question(id=qid, text=card, options=(P.SETUP_APPROVE,))
            return StationOutcome(questions=(question,))
        if _norm(reply) not in P.SETUP_APPROVE_WORDS:
            return self._work(P.SETUP_WORK_INSTRUCTIONS_REPLY.format(reply=reply[:300]))
        confirmed = setup.model_copy(update={"confirmed": True})
        if self._store is not None:
            try:
                self._store.save_setup(confirmed)
            except OSError:
                pass  # the run copy below is the record that matters; the default can wait
        return confirmed

    def _calibration(self, setup: PrintSetup) -> Calibration:
        found = None
        if self._store is not None:
            try:
                found = self._store.load_calibration(setup.machine, setup.filament)
            except PrintStoreError:
                found = None
        return found or Calibration(machine=setup.machine, filament=setup.filament)

    # ------------------------------------------------------------------ analysis

    def _analyze(
        self,
        ctx: StationContext,
        setup: PrintSetup,
        limits: PrinterLimits,
        calibration: Calibration,
        brief: DesignBrief,
        stl: Path,
    ) -> StationOutcome | tuple[PrintabilityReport, Check | None]:
        def run(orientation: Orientation | None) -> PrintabilityReport:
            try:
                kwargs: dict[str, Any] = {"intent": brief.intent}
                if orientation is not None:
                    kwargs["orientation"] = orientation
                return self._analyzer(stl, setup, limits, calibration, **kwargs)
            except ImportError as exc:
                raise _AnalyzerProblem(
                    _fail(
                        "printability.analyzer",
                        P.LABEL_ANALYZER,
                        P.ANALYZER_MISSING_MSG.format(why=exc),
                        P.ANALYZER_MISSING_HINT,
                        StationId.PRINTABILITY,
                    )
                ) from exc
            except Exception as exc:
                raise _AnalyzerProblem(
                    _fail(
                        "printability.analyzer",
                        P.LABEL_ANALYZER,
                        P.ANALYZER_FAILED_MSG.format(why=f"{type(exc).__name__}: {exc}"),
                        P.ANALYZER_FAILED_HINT,
                        StationId.PRINTABILITY,
                    )
                ) from exc

        ctx.progress("Basılabilirlik çözümleniyor", 0.2)
        report = run(None)
        want: tuple[tuple[float, ...], str] | None = None
        accepted = accepted_orientation(ctx.run)
        if accepted is not None:
            want = (accepted[0], "geri beslemede kabul ettiğiniz yön")
        else:
            asked = self._orientation_choice(ctx, brief, report)
            if isinstance(asked, StationOutcome):
                return asked
            want = asked
        note: Check | None = None
        if want is not None and not same_rpy(want[0], report.chosen.rpy_deg):
            target = next((o for o in report.orientations if same_rpy(o.rpy_deg, want[0])), None)
            if target is None:
                note = Check(
                    id="printability.orientation",
                    label="İstenen yön",
                    status=CheckStatus.NOT_CHECKED,
                    required=False,
                    message=(
                        "İstenen yön adaylar arasında değil; en iyi aday kullanıldı: "
                        f"{report.chosen.label}."
                    ),
                )
            else:
                ctx.progress("Seçilen yönle yeniden çözümleniyor", 0.6)
                report = run(target)
                note = _ok(
                    "printability.orientation",
                    "Baskı yönü",
                    message=P.orientation_chosen_note(report.chosen.label, want[1]),
                )
        return report, note

    def _orientation_choice(
        self, ctx: StationContext, brief: DesignBrief, report: PrintabilityReport
    ) -> StationOutcome | tuple[tuple[float, ...], str] | None:
        """Ask for the orientation once, only when the choice is open; else use the report's."""
        fits = [o for o in report.orientations if o.fits]
        if len(fits) < 2:
            return None
        notes = (brief.intent.orientation_notes or "").strip()
        best, second = fits[0].score, fits[1].score
        close = abs(second - best) <= CLOSE_SCORE_RATIO * max(abs(best), 1e-9)
        shown = fits[:MAX_ORIENTATION_CHOICES]
        reply = ctx.answers.get(ORIENTATION_QUESTION_ID, "").strip()
        if not reply:
            if not (close or notes):
                return None
            text = P.orientation_question(
                [(o.label, o.support_volume_mm3, o.overhang_area_mm2, o.height_mm) for o in shown],
                notes or None,
            )
            options = tuple(f"{i}. {o.label}" for i, o in enumerate(shown, 1))
            return StationOutcome(
                questions=(Question(id=ORIENTATION_QUESTION_ID, text=text, options=options),)
            )
        picked = _pick_orientation(reply, shown)
        if picked is None:
            return None  # unreadable reply: the report's own choice stands (named in the gate)
        return picked.rpy_deg, "sizin seçiminiz"

    # ------------------------------------------------------------------ outcome

    def _outcome(
        self,
        ctx: StationContext,
        backend: SlicerBackend,
        report: PrintabilityReport,
        compat: Check,
        orient_check: Check | None,
        brief: DesignBrief,
        bed_reason: str,
    ) -> StationOutcome:
        confirmed = report.setup.model_copy(update={"confirmed": True})
        report = report.model_copy(update={"setup": confirmed})
        checks: list[Check] = [
            _ok("printability.slicer", P.LABEL_SLICER, actual=backend.version()),
            _ok("printability.setup", P.LABEL_SETUP),
            compat,
        ]
        if orient_check is not None:
            checks.append(orient_check)
        checks.append(
            _ok("printability.bed", P.LABEL_BED, message=bed_reason, actual=confirmed.bed_type)
        )
        temps = backend.temperatures(confirmed.filament, confirmed.bed_type)
        for w in temps.warnings:  # a warning, never a stop: the user saw it on the card
            checks.append(
                Check(
                    id=f"printability.temp.{w.id}",
                    label=P.LABEL_TEMPERATURE,
                    status=CheckStatus.FAILED,
                    required=False,
                    message=w.message,
                    fix_hint=w.hint,
                )
            )
        checks.extend(self._finding_checks(report))
        checks.extend(self._override_checks(backend, report))
        if not report.chosen.fits and not any(
            f.kind is FindingKind.BUILD_VOLUME and f.severity is Severity.BLOCKING
            for f in report.findings
        ):
            checks.append(
                _fail(
                    "printability.fits",
                    P.LABEL_FITS,
                    P.NOT_FITTING_MSG,
                    P.NOT_FITTING_HINT,
                    StationId.ANALYSIS,
                )
            )

        artifacts = self._write(ctx, report, brief, bed_reason, temps)
        return StationOutcome(gate=_gate(checks, report.chosen.label), artifacts=artifacts)

    @staticmethod
    def _finding_checks(report: PrintabilityReport) -> list[Check]:
        out: list[Check] = []
        uncalibrated = not report.calibration.measured
        for f in report.findings:
            if f.severity is Severity.INFO:
                continue
            message = f.message + (
                P.UNCALIBRATED_NOTE if uncalibrated and f.kind in P.CALIBRATION_DEPENDENT else ""
            )
            cid = f"printability.{f.id}"
            label = f"{f.kind.value}: {f.id}"
            if f.severity is Severity.BLOCKING:
                out.append(
                    _fail(
                        cid,
                        label,
                        message,
                        P.KIND_HINT[f.kind],
                        FIX_STATION.get(f.kind, StationId.BUILD),
                        actual=f.value,
                        expected=f.threshold,
                        unit=f.unit,
                    )
                )
            elif f.severity is Severity.WARNING:
                out.append(
                    Check(
                        id=cid,
                        label=label,
                        status=CheckStatus.FAILED,
                        required=False,
                        message=message,
                        actual=f.value,
                        expected=f.threshold,
                        unit=f.unit,
                    )
                )
            else:  # NEEDS_SETTING: the line applies the setting itself, the check passes
                out.append(_ok(cid, label, message=message, actual=f.value, expected=f.threshold))
        return out

    @staticmethod
    def _override_checks(backend: SlicerBackend, report: PrintabilityReport) -> list[Check]:
        checks: list[Check] = []
        needs = [f for f in report.findings if f.severity is Severity.NEEDS_SETTING]
        if needs and not report.overrides:
            checks.append(
                _fail(
                    "printability.needed_setting",
                    P.LABEL_NEEDED_SETTING,
                    P.NEEDED_SETTING_MISSING_MSG.format(finding=needs[0].message),
                    P.NEEDED_SETTING_MISSING_HINT,
                    StationId.PRINTABILITY,
                )
            )
        if report.overrides:
            from cadai_core.slicer.overrides import validate_overrides

            try:
                machine = backend.resolve(report.setup.machine).values
                process = backend.resolve(report.setup.process).values
                validate_overrides(report.overrides, machine, process)
            except Exception as exc:  # noqa: BLE001 - an invalid override is a gate, not a crash
                checks.append(
                    _fail(
                        "printability.overrides",
                        P.LABEL_OVERRIDES,
                        P.OVERRIDE_INVALID_MSG.format(why=exc),
                        P.OVERRIDE_INVALID_HINT,
                        StationId.PRINTABILITY,
                    )
                )
                return checks
        for key, value in report.overrides.items():
            reason = report.override_reasons.get(key, "")
            text = "Şu ayar uygulanacak: " + P.setting_line(key, value)
            checks.append(
                _ok(
                    f"printability.apply.{key}",
                    f"Ayar: {P.SETTING_LABELS.get(key, key)}",
                    message=text + (f" ({reason})" if reason else ""),
                    actual=value,
                )
            )
        return checks

    # ------------------------------------------------------------------ artifacts

    def _write(
        self,
        ctx: StationContext,
        report: PrintabilityReport,
        brief: DesignBrief,
        bed_reason: str,
        temps: Any,
    ) -> tuple:
        folder = ctx.attempt_dir
        main = folder / "printability.json"
        main.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        md = folder / "printability.md"
        md.write_text(self._markdown(report, bed_reason, temps), encoding="utf-8")
        heat = folder / "printability_heatmap.json"
        heat.write_text(json.dumps(heatmap_data(report), indent=2, ensure_ascii=False), "utf-8")
        setup_file = folder / "print_setup.json"
        setup_file.write_text(report.setup.model_dump_json(indent=2), encoding="utf-8")
        meta = {
            "role": ROLE_PRINTABILITY,
            "rpy_deg": list(report.chosen.rpy_deg),
            "orientation": report.chosen.label,
            "overrides": dict(report.overrides),
        }
        arts: list[Artifact] = [
            ctx.add_artifact(main, ArtifactKind.REPORT, meta),
            ctx.add_artifact(md, ArtifactKind.REPORT, {"role": "printability_md"}),
            ctx.add_artifact(heat, ArtifactKind.REPORT, {"role": ROLE_HEATMAP}),
            ctx.add_artifact(setup_file, ArtifactKind.REPORT, {"role": ROLE_SETUP}),
        ]
        return tuple(arts)

    def _markdown(self, report: PrintabilityReport, bed_reason: str, temps: Any) -> str:
        try:
            text = (self._summarizer or _lazy_summarizer)(report)
        except Exception:  # noqa: BLE001 - the library's text is a bonus; ours always works
            text = ""
        return (
            "# Basılabilirlik raporu\n\n"
            + (text.strip() + "\n\n" if text.strip() else "")
            + _own_markdown(report, bed_reason, temps)
        )


class _AnalyzerProblem(Exception):
    def __init__(self, check: Check) -> None:
        super().__init__(check.message)
        self.check = check


def _temperature_lines(backend: SlicerBackend, setup: PrintSetup) -> list[str]:
    t = backend.temperatures(setup.filament, setup.bed_type)
    return P.temperature_lines(t) + [f"Uyarı: {w.message} {w.hint}" for w in t.warnings]


def _compatibility(backend: SlicerBackend, setup: PrintSetup) -> str:
    """``"yes"``, ``"no"`` or ``"unknown"`` (the OrcaSlicer backend can tell unknown apart)."""
    three = getattr(backend, "compatibility", None)
    if three is not None:
        return str(three(setup.machine, setup.filament, setup.process).value)
    return "yes" if backend.compatible(setup.machine, setup.filament, setup.process) else "no"


def _pick_orientation(reply: str, shown: list[Orientation]) -> Orientation | None:
    """A candidate by its label, or by the number the card gave it ("2" or "2. etiket")."""
    text = _norm(reply)
    for o in shown:
        if _norm(o.label) == text or text.endswith(_norm(o.label)):
            return o
    found = re.match(r"\s*(\d+)", reply)
    if found and 1 <= int(found.group(1)) <= len(shown):
        return shown[int(found.group(1)) - 1]
    return None


def heatmap_data(report: PrintabilityReport) -> dict[str, Any]:
    """What the app needs to paint the findings on the model: regions in the oriented model's
    coordinates (mm), by finding, with the orientation they refer to."""
    return {
        "schema_version": 1,
        "orientation": {"label": report.chosen.label, "rpy_deg": list(report.chosen.rpy_deg)},
        "findings": [
            {
                "id": f.id,
                "kind": f.kind.value,
                "severity": f.severity.value,
                "message": f.message,
                "regions": [r.model_dump(mode="json") for r in f.regions],
            }
            for f in report.findings
            if f.regions
        ],
    }


def _own_markdown(report: PrintabilityReport, bed_reason: str, temps: Any) -> str:
    from cadai_core.verify.messages import num

    lines = [
        "## Kurulum",
        "",
        f"- Yazıcı: {report.setup.machine.name}",
        f"- Filament: {report.setup.filament.name}",
        f"- Süreç: {report.setup.process.name}",
        f"- Tabla tipi: {report.setup.bed_type} ({bed_reason})",
        *(f"- {line}" for line in P.temperature_lines(temps)),
        *(f"- Uyarı: {w.message} {w.hint}" for w in temps.warnings),
        "- Kalibrasyon: "
        + ("ölçülmüş" if report.calibration.measured else "ölçülmemiş (genel varsayılan)"),
        "",
        "## Yön",
        "",
        f"- Seçilen: {report.chosen.label} ({report.chosen.reason})",
    ]
    for i, o in enumerate(report.orientations, 1):
        lines.append(
            f"  {i}. {o.label}: destek {num(o.support_volume_mm3 / 1000.0, 1)} cm³, "
            f"çıkıntı {num(o.overhang_area_mm2, 0)} mm², tabla teması "
            f"{num(o.bed_contact_mm2, 0)} mm², yükseklik {num(o.height_mm, 1)} mm"
            + ("" if o.fits else " (sığmıyor)")
        )
    lines += ["", "## Bulgular", ""]
    if not report.findings:
        lines.append("- Bulgu yok.")
    for f in report.findings:
        lines.append(f"- [{f.severity.value}] {_finding_line(f)}")
    lines += ["", "Ölçülmeyenler: " + UNMEASURED_NOTE]
    if report.overrides:
        lines += ["", "## Uygulanacak ayarlar", ""]
        for key, value in report.overrides.items():
            reason = report.override_reasons.get(key)
            lines.append(f"- {P.setting_line(key, value)}" + (f": {reason}" if reason else ""))
    return "\n".join(lines) + "\n"


UNMEASURED_NOTE = (
    "boşluk/geçme toleransı, diş ve fil ayağı ölçülmüyor; köprü, devrilme ve çarpılma "
    "eşikleri çıkarımdır, çarpılma sınıfı filament adından yaklaşık okunur."
)


def _finding_line(f: Finding) -> str:
    return f"{f.message} ({f.method}{', yaklaşık' if f.approximate else ''})"

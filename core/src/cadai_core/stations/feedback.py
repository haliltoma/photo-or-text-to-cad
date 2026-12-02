"""FEEDBACK station: what the slice measured goes back to the design (PRD, the line's own edge).

The slice report, the printability report and the print intent become a short list of
suggestions, each from a MEASURED fact (support share of the filament, the support volume of
the other orientations, the print time) and from the closed set of actions of printing.py
(an allowed setting, an orientation, a design change). With nothing to suggest the station
passes without a question. With suggestions it asks the user ONE question:

    "Böyle bas"  -> the line goes on
    "Önerileri uygula: 1, 3" -> the chosen ones are recorded as accepted and the gate STAYS:
        a station cannot re-run an earlier station (engine rule), so it names the station that
        has to (``fix_station``: setting -> slice, orientation -> printability, design -> build)
        and the AI or the app calls ``rerun``. The record lives in the gate of this attempt, so
        it survives the re-run: accepted settings and orientations are applied by SLICE and
        PRINTABILITY, the same suggestion is never offered or applied twice, and after three
        applied rounds only "Böyle bas" / "Durdur" are left.
    "Durdur" -> the gate stays; free text -> handed to the AI (the gate says so).
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from typing import Any

import cadai_core.stations._text_p as P
from cadai_core.contracts import (
    STATION_ORDER,
    Check,
    CheckStatus,
    GateResult,
    Question,
    StationId,
    StationOutcome,
)
from cadai_core.line.api import Station, StationContext
from cadai_core.printing import (
    FeedbackReport,
    FindingKind,
    PrintabilityReport,
    Severity,
    Suggestion,
    SuggestionKind,
)

from ._print_io import (
    DECISION_CHECK,
    MAX_FEEDBACK_ROUNDS,
    ROLE_FEEDBACK,
    SKIPPED_MODEL_ONLY,
    AcceptedSuggestion,
    SliceDoc,
    SlicerProvider,
    accepted_orientation,
    accepted_overrides,
    accepted_suggestions,
    decisions,
    load_printability,
    load_slice,
    model_only,
    same_rpy,
)
from .printability import _norm

QUESTION_PREFIX = "feedback.r"


@dataclass(frozen=True)
class Thresholds:
    """Every number the suggestions depend on. Data, so a test (or a later version) can change
    one without touching the logic."""

    #: Support filament / total filament above this is "a lot of support".
    support_fraction: float = 0.15
    #: Another orientation is worth suggesting when its support volume is at most this share of
    #: the chosen one's.
    orientation_gain: float = 0.5
    #: A print longer than this gets a coarser-layer suggestion.
    long_print_s: float = 3 * 3600.0
    #: New layer height = old * this, capped at 75% of the nozzle, rounded to ``layer_step``.
    layer_factor: float = 1.4
    layer_step: float = 0.04
    layer_nozzle_share: float = 0.75


THRESHOLDS = Thresholds()

_STATION_OF_KIND = {
    SuggestionKind.DESIGN.value: StationId.BUILD,
    SuggestionKind.ORIENTATION.value: StationId.PRINTABILITY,
    SuggestionKind.SETTING.value: StationId.SLICE,
}


def _ok(cid: str, label: str, **kw: Any) -> Check:
    return Check(id=cid, label=label, status=CheckStatus.PASSED, **kw)


def _compact(s: Suggestion) -> dict[str, Any]:
    return {"id": s.id, "kind": s.kind.value, "title": s.title, "change": s.change}


def _same_value(a: Any, b: Any) -> bool:
    try:
        return abs(float(a) - float(b)) < 1e-6
    except (TypeError, ValueError):
        return str(a).casefold() == str(b).casefold() or (
            _bool_like(a) is not None and _bool_like(a) == _bool_like(b)
        )


def _bool_like(v: Any) -> bool | None:
    if v in (True, 1, "1", "true", "True"):
        return True
    if v in (False, 0, "0", "false", "False"):
        return False
    return None


# --------------------------------------------------------------------------- suggestions


def build_suggestions(
    doc: SliceDoc,
    report: PrintabilityReport,
    brief_appearance: bool,
    orientation_note: str | None,
    t: Thresholds | None = None,
) -> list[Suggestion]:
    """The suggestions the measurements justify, best first (ids are stable)."""
    t = t or THRESHOLDS
    r = doc.report
    fraction = (r.support_filament_mm or 0.0) / r.filament_mm if r.filament_mm > 0 else 0.0
    out: list[Suggestion] = []
    chosen = report.chosen

    if r.support_used and fraction > t.support_fraction:
        better = [
            o
            for o in report.orientations
            if o.fits
            and not same_rpy(o.rpy_deg, chosen.rpy_deg)
            and o.support_volume_mm3 <= chosen.support_volume_mm3 * t.orientation_gain
        ]
        if better:
            best = min(better, key=lambda o: (o.support_volume_mm3, o.score))
            tag = "_".join(f"{v:g}" for v in best.rpy_deg)
            why = P.orient_why(fraction, r.support_used)
            if orientation_note:
                why += P.ORIENT_NOTE_WARNING.format(note=orientation_note)
            out.append(
                Suggestion(
                    id=f"fb.orient.{tag}",
                    kind=SuggestionKind.ORIENTATION,
                    title=P.orient_title(best.label),
                    why=why,
                    change={"rpy_deg": list(best.rpy_deg), "label": best.label},
                    effect=P.orient_effect(
                        chosen.support_volume_mm3, best.support_volume_mm3, best.label
                    ),
                )
            )
        elif chosen.overhang_area_mm2 > 0:
            where = _overhang_place(report)
            out.append(
                Suggestion(
                    id="fb.design.support",
                    kind=SuggestionKind.DESIGN,
                    title=P.design_title("build"),
                    why=P.design_why(fraction, chosen.overhang_area_mm2),
                    change={
                        "hint": P.design_hint(chosen.overhang_area_mm2, where),
                        "station": "build",
                    },
                    effect=None,
                )
            )

    if r.print_time_s > t.long_print_s and not brief_appearance:
        old = doc.layer_height_mm
        cap = report.limits.nozzle_diameter_mm * t.layer_nozzle_share
        new = round(
            math.floor(min(old * t.layer_factor, cap) / t.layer_step + 1e-9) * t.layer_step, 2
        )
        if new > old + 0.01:
            out.append(
                Suggestion(
                    id=f"fb.layer.{new:g}",
                    kind=SuggestionKind.SETTING,
                    title=P.layer_title(new, old),
                    why=P.layer_why(r.print_time_s, t.long_print_s),
                    change={"key": "layer_height", "value": new},
                    effect=P.layer_effect(r.print_time_s * old / new),
                )
            )

    # what the printability analysis itself suggested for warnings it could not settle alone
    have = {s.id for s in out}
    for f in report.findings:
        if f.severity is not Severity.WARNING:
            continue
        for sid in f.suggestion_ids:
            s = next((x for x in report.suggestions if x.id == sid), None)
            if (
                s is None
                or s.applied
                or s.id in have
                or s.kind is SuggestionKind.CALIBRATE
                or (s.kind is SuggestionKind.SETTING and "key" not in s.change)
            ):
                continue
            if s.kind is SuggestionKind.SETTING and _in_effect(doc, s):
                continue
            have.add(s.id)
            out.append(s)
    return out


def _in_effect(doc: SliceDoc, s: Suggestion) -> bool:
    pairs = {s.change["key"]: s.change["value"], **(s.change.get("also") or {})}
    return all(k in doc.overrides and _same_value(doc.overrides[k], v) for k, v in pairs.items())


def _overhang_place(report: PrintabilityReport) -> str | None:
    for f in report.findings:
        if f.kind is FindingKind.OVERHANG and f.regions:
            c = f.regions[0].center
            return f"merkez ({c[0]:.0f}, {c[1]:.0f}, {c[2]:.0f}) mm"
    return None


# --------------------------------------------------------------------------- answers


def parse_answer(reply: str, count: int, capped: bool) -> tuple[str, list[int]]:
    """``(decision, 1-based picks)``; decision is accept, apply, stop or note."""
    text = _norm(reply)
    if text.startswith(_norm(P.FB_STOP)):
        return "stop", []
    if text.startswith(_norm(P.FB_ACCEPT)) or text in ("onayla", "tamam", "evet"):
        return "accept", []
    if text.startswith((_norm(P.FB_APPLY), "uygula")):
        if capped:
            return "note", []
        nums = [int(n) for n in re.findall(r"\d+", text)]
        if not nums or "hepsi" in text or "tumu" in text:
            return "apply", list(range(1, count + 1))
        if all(1 <= n <= count for n in nums):
            return "apply", sorted(set(nums))
    return "note", []


# --------------------------------------------------------------------------- the station


class FeedbackStation(Station):
    id = StationId.FEEDBACK

    def __init__(self, slicer_provider: SlicerProvider | None = None) -> None:
        """``slicer_provider`` (optional) lets the station drop a setting suggestion the slicer
        would refuse; without it SLICE reports such a setting when it runs."""
        self._provider = slicer_provider

    def run(self, ctx: StationContext) -> StationOutcome:
        if model_only(ctx.run):
            return StationOutcome(skipped_reason=SKIPPED_MODEL_ONLY)
        doc, _ = load_slice(ctx)
        report, _ = load_printability(ctx)

        pending = self._pending(ctx, doc, report)
        if pending:
            return StationOutcome(gate=self._rerun_gate(pending, doc))

        brief_appearance, notes = _intent(ctx)
        accepted_ids = {s.id for s in accepted_suggestions(ctx.run)}
        suggestions = [
            s
            for s in build_suggestions(doc, report, brief_appearance, notes)
            if s.id not in accepted_ids and self._usable(s, report)
        ]
        r = doc.report
        fraction = (r.support_filament_mm or 0.0) / r.filament_mm if r.filament_mm > 0 else 0.0
        summary = P.feedback_summary_text(
            r.print_time_s, r.filament_mm, r.filament_g, fraction, r.support_used
        )
        feedback = FeedbackReport(
            print_time_s=r.print_time_s,
            filament_g=r.filament_g,
            support_fraction=min(max(fraction, 0.0), 1.0),
            suggestions=tuple(suggestions),
            summary=summary,
        )
        arts = self._write(ctx, feedback)
        if not suggestions:
            check = _ok("feedback.suggestions", "Geri besleme önerisi", actual=0)
            gate = GateResult(checks=(check,), summary=P.no_suggestion_summary(summary))
            return StationOutcome(gate=gate, artifacts=arts)

        past = decisions(ctx.run)
        rounds = len(past) + 1
        applied = sum(1 for d in past if d.get("decision") == "apply")
        capped = applied >= MAX_FEEDBACK_ROUNDS
        digest = hashlib.sha256("|".join(s.id for s in suggestions).encode()).hexdigest()[:6]
        qid = f"{QUESTION_PREFIX}{rounds}.{digest}"
        reply = ctx.answers.get(qid, "").strip()
        if not reply:
            items = [
                " ".join(x for x in (s.title + ".", s.why, s.effect or "") if x)
                for s in suggestions
            ]
            options = [P.FB_ACCEPT]
            if not capped:
                picks = ", ".join(str(i) for i in range(1, len(suggestions) + 1))
                options.append(f"{P.FB_APPLY}: {picks}")
            options.append(P.FB_STOP)
            question = Question(
                id=qid,
                text=P.feedback_question(summary, items, capped),
                options=tuple(options),
            )
            return StationOutcome(questions=(question,), artifacts=arts)
        return self._decide(ctx, reply, suggestions, rounds, capped, arts)

    # ------------------------------------------------------------------ decisions

    def _decide(
        self,
        ctx: StationContext,
        reply: str,
        suggestions: list[Suggestion],
        rounds: int,
        capped: bool,
        arts: tuple,
    ) -> StationOutcome:
        decision, picks = parse_answer(reply, len(suggestions), capped)
        chosen = [suggestions[i - 1] for i in picks]
        record: dict[str, Any] = {
            "decision": decision,
            "round": rounds,
            "offered": [{"id": s.id, "title": s.title} for s in suggestions],
            "accepted": [_compact(s) for s in chosen],
            "build_attempts": len(ctx.run.station(StationId.BUILD).attempts),
        }
        if decision == "note":
            record["text"] = reply[:300]
        checks = [_ok(DECISION_CHECK, P.LABEL_DECISION, actual=record)]
        if decision == "accept":
            gate = GateResult(
                checks=tuple(checks), summary="Geri besleme: kullanıcı böyle basılmasını istedi."
            )
            return StationOutcome(gate=gate, artifacts=arts)
        if decision == "stop":
            checks.append(
                Check(
                    id="feedback.stopped",
                    label=P.LABEL_STOPPED,
                    status=CheckStatus.FAILED,
                    message=P.stopped_message(),
                    fix_hint=P.STOPPED_HINT,
                    fix_station=StationId.FEEDBACK,
                )
            )
            return StationOutcome(
                gate=GateResult(checks=tuple(checks), summary=P.stopped_message()), artifacts=arts
            )
        if decision == "note":
            checks.append(
                Check(
                    id="feedback.note",
                    label=P.LABEL_NOTE,
                    status=CheckStatus.FAILED,
                    message=P.note_message(reply[:300]),
                    fix_hint=P.NOTE_HINT,
                    fix_station=StationId.FEEDBACK,
                )
            )
            return StationOutcome(
                gate=GateResult(checks=tuple(checks), summary="Geri besleme: yanıt yorumlanmalı."),
                artifacts=arts,
            )
        accepted = [
            AcceptedSuggestion(
                s.id, s.kind.value, s.title, dict(s.change), rounds, record["build_attempts"]
            )
            for s in chosen
        ]
        checks.append(self._rerun_check(accepted))
        return StationOutcome(
            gate=GateResult(
                checks=tuple(checks),
                summary="Geri besleme: kabul edilen öneriler uygulanmak üzere bekliyor.",
            ),
            artifacts=arts,
        )

    @staticmethod
    def _rerun_check(pending: list[AcceptedSuggestion]) -> Check:
        station = min((_STATION_OF_KIND[p.kind] for p in pending), key=STATION_ORDER.index)
        design = [p for p in pending if p.kind == SuggestionKind.DESIGN.value]
        hints = [p.change.get("hint", "") for p in design]
        return Check(
            id="feedback.rerun",
            label=P.LABEL_RERUN,
            status=CheckStatus.FAILED,
            message=P.rerun_message([p.title for p in pending], P_STATION[station.value]),
            fix_hint=P.rerun_hint(
                station.value, bool(design) and station is StationId.BUILD, hints
            ),
            fix_station=station,
        )

    def _rerun_gate(self, pending: list[AcceptedSuggestion], doc: SliceDoc) -> GateResult:
        return GateResult(
            checks=(self._rerun_check(pending),),
            summary="Geri besleme: kabul edilen öneriler henüz uygulanmadı.",
        )

    # ------------------------------------------------------------------ helpers

    @staticmethod
    def _pending(
        ctx: StationContext, doc: SliceDoc, report: PrintabilityReport
    ) -> list[AcceptedSuggestion]:
        """Accepted suggestions the current upstream output does not show yet."""
        pending: list[AcceptedSuggestion] = []
        wanted = accepted_overrides(ctx.run)
        for s in accepted_suggestions(ctx.run):
            if s.kind == SuggestionKind.SETTING.value:
                pairs = {s.change["key"]: s.change["value"], **(s.change.get("also") or {})}
                latest = all(wanted.get(k, (v, ""))[0] == v for k, v in pairs.items())
                if latest and not all(
                    k in doc.overrides and _same_value(doc.overrides[k], v)
                    for k, v in pairs.items()
                ):
                    pending.append(s)
            elif s.kind == SuggestionKind.ORIENTATION.value:
                last = accepted_orientation(ctx.run)  # only the latest accepted one counts
                if (
                    last is not None
                    and same_rpy(last[0], tuple(s.change["rpy_deg"]))
                    and not same_rpy(report.chosen.rpy_deg, last[0])
                ):
                    pending.append(s)
            elif (
                s.kind == SuggestionKind.DESIGN.value
                and len(ctx.run.station(StationId.BUILD).attempts) <= s.build_attempts
            ):
                pending.append(s)
        return pending

    def _usable(self, s: Suggestion, report: PrintabilityReport) -> bool:
        """A setting the slicer would refuse is not offered (only checkable with a provider)."""
        if s.kind is not SuggestionKind.SETTING or self._provider is None:
            return True
        from cadai_core.slicer.overrides import validate_overrides

        try:
            backend = self._provider()
            machine = backend.resolve(report.setup.machine).values
            process = backend.resolve(report.setup.process).values
            validate_overrides(
                {s.change["key"]: s.change["value"], **(s.change.get("also") or {})},
                machine,
                process,
            )
        except Exception:  # noqa: BLE001 - not a valid action: do not offer it
            return False
        return True

    @staticmethod
    def _write(ctx: StationContext, feedback: FeedbackReport) -> tuple:
        data = ctx.attempt_dir / "feedback.json"
        data.write_text(feedback.model_dump_json(indent=2), encoding="utf-8")
        md = ctx.attempt_dir / "feedback.md"
        lines = ["# Geri besleme", "", feedback.summary, ""]
        if feedback.suggestions:
            lines.append("## Öneriler")
            lines.append("")
            for i, s in enumerate(feedback.suggestions, 1):
                lines.append(f"{i}. {s.title}. {s.why}" + (f" {s.effect}" if s.effect else ""))
        else:
            lines.append("Ölçülen verilerden çıkan bir öneri yok.")
        md.write_text("\n".join(lines) + "\n", encoding="utf-8")
        from cadai_core.contracts import ArtifactKind

        return (
            ctx.add_artifact(data, ArtifactKind.REPORT, {"role": ROLE_FEEDBACK}),
            ctx.add_artifact(md, ArtifactKind.REPORT, {"role": "feedback_md"}),
        )


P_STATION = {
    "build": "Üretim",
    "printability": "Basılabilirlik",
    "slice": "Dilimleme",
}


def _intent(ctx: StationContext) -> tuple[bool, str | None]:
    from ._brief_io import load_brief

    brief = load_brief(ctx)
    return brief.intent.appearance_matters, (brief.intent.orientation_notes or None)

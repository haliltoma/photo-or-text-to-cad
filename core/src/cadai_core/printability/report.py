"""``analyze``: measure one model against one printer/material/process; ``summarize``: its text."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh

from cadai_core.backends.api import PrinterLimits
from cadai_core.brief import PrintIntent
from cadai_core.printability import findings as fd
from cadai_core.printability import orient as O
from cadai_core.printability._geom import MeshProblem, load_model, rotation_from_rpy
from cadai_core.printability.suggest import build_plan, finalize_findings
from cadai_core.printability.thresholds import MAX_CANDIDATES
from cadai_core.printing import (
    Calibration,
    Finding,
    FindingKind,
    Orientation,
    PrintabilityReport,
    PrintSetup,
    Severity,
    Suggestion,
    SuggestionKind,
)
from cadai_core.verify.messages import num

BIG_MESH_FACES = 150_000
SUMMARY_LIMIT = 900
_SEV_ORDER = {
    Severity.BLOCKING: 0,
    Severity.NEEDS_SETTING: 1,
    Severity.WARNING: 2,
    Severity.INFO: 3,
}


def default_calibration(setup: PrintSetup) -> Calibration:
    return Calibration(machine=setup.machine, filament=setup.filament)


def _mesh_report(
    path: Path, why: str, setup: PrintSetup, limits: PrinterLimits, cal: Calibration
) -> PrintabilityReport:
    height = 1e-3
    try:
        m = trimesh.load(str(path), force="mesh", process=False)
        height = max(float(np.ptp(m.vertices[:, 2])), 1e-3)
    except Exception:  # noqa: BLE001, S110 - an unreadable file has no height to report
        pass
    finding = Finding(
        id="mesh.1",
        kind=FindingKind.MESH,
        severity=Severity.BLOCKING,
        message=why + ".",
        method="trimesh: okunabilirlik, su geçirmezlik, yüz yönü tutarlılığı, hacim işareti",
    )
    sug = Suggestion(
        id="design.mesh.1",
        kind=SuggestionKind.DESIGN,
        title="Mesh'i kapalı hale getir",
        why=why,
        change={
            "hint": "modeli su geçirmez (kapalı, manifold) bir katı olarak yeniden üret ya da onar",
            "station": "build",
        },
    )
    orient = Orientation(
        rpy_deg=(0.0, 0.0, 0.0),
        label="analiz edilemedi",
        support_volume_mm3=0.0,
        overhang_area_mm2=0.0,
        bed_contact_mm2=0.0,
        height_mm=height,
        fits=False,
        score=0.0,
        reason="Mesh geçersiz olduğu için yön değerlendirilemedi.",
    )
    return PrintabilityReport(
        setup=setup,
        limits=limits,
        calibration=cal,
        orientations=(orient,),
        chosen=orient,
        findings=(finding.model_copy(update={"suggestion_ids": (sug.id,)}),),
        suggestions=(sug,),
    )


def analyze(
    mesh_path: Path,
    setup: PrintSetup,
    limits: PrinterLimits,
    calibration: Calibration | None = None,
    intent: PrintIntent | None = None,
    *,
    orientation: Orientation | None = None,
) -> PrintabilityReport:
    """Measure printability of an STL (mm) with the chosen printer/material/process.

    Pure: no I/O besides reading ``mesh_path``; same input gives the same report (sampling is
    seeded). Without ``orientation`` the best candidate orientation is chosen and reported.
    """
    cal = calibration or default_calibration(setup)
    try:
        model = load_model(mesh_path)
    except MeshProblem as exc:
        return _mesh_report(Path(mesh_path), str(exc), setup, limits, cal)
    load = O.parse_load(intent.load if intent else None)
    bed = np.asarray(limits.build_volume_mm, float)
    cands = O.make_candidates(
        model, bed, MAX_CANDIDATES if len(model.faces) <= BIG_MESH_FACES else 12
    )
    given = None
    if orientation is not None:
        given = O.Candidate(rotation_from_rpy(orientation.rpy_deg), orientation.label)
        cands.append(given)
    coarse = [O.analyse_pose(model, c.rot, c.label, limits, cal, load, fine=False) for c in cands]
    modelled = coarse[0]
    O.apply_scores(coarse, model, intent)
    refined: dict[int, O.PoseAnalysis] = {}
    pool = list(coarse)
    chosen_i = len(coarse) - 1 if given is not None else 0
    if given is None:
        for _ in range(3):
            order = sorted(range(len(pool)), key=lambda i: (pool[i].score, i))
            top = order[0]
            if top in refined:
                break
            refined[top] = O.analyse_pose(
                model, cands[top].rot, cands[top].label, limits, cal, load, fine=True
            )
            pool[top] = refined[top]
            O.apply_scores(pool, model, intent)
        chosen_i = min(range(len(pool)), key=lambda i: (pool[i].score, i))
    if chosen_i not in refined:
        refined[chosen_i] = O.analyse_pose(
            model, cands[chosen_i].rot, cands[chosen_i].label, limits, cal, load, fine=True
        )
        pool[chosen_i] = refined[chosen_i]
        O.apply_scores(pool, model, intent)
    chosen = pool[chosen_i]
    modelled = pool[0]
    ranked = O.rank(pool)
    best = ranked[0]
    reported = O.pick_reported(ranked, chosen, modelled)
    notes = intent.orientation_notes if intent else None
    orients = []
    for a in reported:
        reason = O.reason_for(a, best, load)
        if a is chosen:
            if intent and intent.load and not load.parsed:
                reason += " Yük yönü metinden okunamadı; puana katılmadı."
            if notes:
                reason += f" Kullanıcı notu (puana katılmaz): {notes}"
        orients.append(O.to_orientation(a, reason))
    chosen_o = orients[reported.index(chosen)]

    # ---- findings on the chosen orientation
    none_fits = not any(a.fits for a in pool)
    findings: list[Finding] = []
    findings += fd.check_build_volume(chosen, limits, none_fits)
    walls = fd.check_walls(chosen.pose, limits)
    findings += walls.findings
    findings += fd.check_overhang(chosen, cal)
    findings += fd.check_bridges(chosen, cal)
    findings += fd.check_floating(chosen)
    findings += fd.check_bed_and_stability(chosen, model.volume)
    findings += fd.check_small_holes(chosen.pose, cal)
    findings += fd.check_warping(chosen, setup)
    findings += fd.check_layer_height(limits)
    order = list(FindingKind)
    findings.sort(key=lambda f: (_SEV_ORDER[f.severity], order.index(f.kind), f.id))

    plan = build_plan(findings, chosen, modelled, best, given is None, cal, limits, intent, load)
    final = finalize_findings(findings, plan)
    return PrintabilityReport(
        setup=setup,
        limits=limits,
        calibration=cal,
        orientations=tuple(orients),
        chosen=chosen_o,
        findings=final,
        suggestions=tuple(plan.suggestions),
        overrides=dict(plan.overrides),
        override_reasons=dict(plan.override_reasons),
    )


# --------------------------------------------------------------------------- summary

_TAG = {
    Severity.BLOCKING: "ENGEL",
    Severity.NEEDS_SETTING: "AYAR",
    Severity.WARNING: "UYARI",
}


def _clip(text: str, n: int) -> str:
    if len(text) <= n:
        return text
    cut = text[: n - 1].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:(") + "…"


def verdict(report: PrintabilityReport) -> str:
    sev = {f.severity for f in report.findings}
    if Severity.BLOCKING in sev:
        return "BASILAMAZ"
    if Severity.NEEDS_SETTING in sev:
        return "AYAR GEREKLİ"
    if Severity.WARNING in sev:
        return "UYARILI"
    return "UYGUN"


def summarize(report: PrintabilityReport) -> str:
    """Turkish digest (at most 900 characters): verdict, non-info findings, orientation, settings."""
    counts = {s: sum(1 for f in report.findings if f.severity is s) for s in _TAG}
    head = (
        f"Hüküm: {verdict(report)} — {counts[Severity.BLOCKING]} engelleyici, "
        f"{counts[Severity.NEEDS_SETTING]} ayar gerekli, {counts[Severity.WARNING]} uyarı."
    )
    shown = [f for f in report.findings if f.severity in _TAG]
    c = report.chosen
    tail = [f"Yön: {c.label} (rpy {', '.join(num(x, 0) for x in c.rpy_deg)}°): {c.reason}"]
    if report.overrides:
        tail.append(
            "Ayarlar: " + ", ".join(f"{k}={_val(v)}" for k, v in report.overrides.items()) + "."
        )
    ori = next((s for s in report.suggestions if s.kind is SuggestionKind.ORIENTATION), None)
    if ori is not None and ori.effect:
        tail.append(f"Öneri: {ori.title} ({ori.effect}).")
    for width in (170, 130, 100, 70):
        for keep in range(len(shown), -1, -1):
            lines = [head]
            lines += [f"- [{_TAG[f.severity]}] {_clip(f.message, width)}" for f in shown[:keep]]
            if keep < len(shown):
                lines.append(f"- … {len(shown) - keep} bulgu daha.")
            tail2 = [_clip(tail[0], 230), *tail[1:]]
            text = "\n".join(lines + tail2)
            if len(text) <= SUMMARY_LIMIT:
                return text
    return _clip("\n".join([head, *tail]), SUMMARY_LIMIT)


def _val(v: object) -> str:
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float):
        return num(v, 2).rstrip("0").rstrip(",")
    return str(v)

"""DELIVER station: copy the verified files to ``<run>/deliverables/`` and say what was done.

The report (``delivery.json`` for machines, ``delivery.md`` for people) lists every file with
its size and SHA-256, which stations were skipped or passed with a warning and why, and every
check the user accepted. Three checks guard the hand-over:

* ``deliver.files``: every file exists, is not empty and has the hash its artifact record has;
* ``deliver.traceable``: the STL that ships is the STL numeric verification measured and passed;
* ``deliver.mesh``: the copied STL bytes are loaded again and must be a closed, consistently
  wound, positive-volume mesh with the expected body count (the same strict test the build
  worker applied after cleaning).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import unicodedata
from pathlib import Path, PurePosixPath

import cadai_core.stations._text_p as TP
import cadai_core.stations._text_y as T
from cadai_core.backends.sandbox import LIMITED_WARNING_TR
from cadai_core.brief import DesignBrief
from cadai_core.contracts import (
    ADVANCING,
    STATION_ORDER,
    Artifact,
    ArtifactKind,
    Check,
    CheckStatus,
    GateResult,
    StationId,
    StationOutcome,
    StationStatus,
)
from cadai_core.line.api import Station, StationContext
from cadai_core.verify.messages import num

from ._brief_io import load_brief
from ._print_io import (
    DECISION_CHECK,
    ROLE_SLICE_MD,
    SliceDoc,
    accepted_suggestions,
    last_artifact,
    load_printability,
    load_slice,
)
from ._visual_extra import unlisted_features
from .build import BuiltModel, load_built

DELIVERABLES_DIR = "deliverables"
_TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
_FILES = (
    ("source", ".py", "CAD kaynağı"),
    ("step", ".step", "STEP"),
    ("stl", ".stl", "STL"),
    ("glb", ".glb", "GLB (önizleme)"),
)


def safe_name(title: str, limit: int = 60) -> str:
    """A file-name stem from a brief title: ASCII letters, digits and underscores."""
    text = unicodedata.normalize("NFKD", title.translate(_TR)).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:limit].strip("_")
    return slug or "model"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _run_dir(ctx: StationContext, art: Artifact) -> Path:
    """The run directory: the artifact's absolute path minus its run-relative path."""
    return ctx.artifact_path(art).parents[len(PurePosixPath(art.path).parts) - 1]


def strict_mesh_problem(data: bytes, expected_bodies: int) -> str | None:
    """None if the STL bytes load as one closed, consistently wound, positive-volume mesh with
    the expected number of bodies and no zero-area triangle; otherwise why not."""
    import io

    import trimesh

    try:
        raw = trimesh.load(io.BytesIO(data), file_type="stl", process=False, force="mesh")
        mesh = trimesh.load(io.BytesIO(data), file_type="stl", process=True, force="mesh")
    except Exception as exc:  # noqa: BLE001 - any unreadable file is a failed delivery
        return f"dosya okunamadı ({type(exc).__name__})."
    if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
        return "dosyada üçgen yok."
    flat = int((raw.area_faces <= 1e-10).sum())
    if flat:
        return f"{flat} sıfır alanlı üçgen var."
    if not mesh.is_watertight:
        return "ağ kapalı değil."
    if not mesh.is_winding_consistent:
        return "yüzey yönleri tutarsız."
    if not mesh.volume > 0:
        return "hacim pozitif değil."
    bodies = len(mesh.split(only_watertight=False))
    if bodies != expected_bodies:
        return f"{bodies} gövde var, {expected_bodies} bekleniyordu."
    return None


class DeliverStation(Station):
    id = StationId.DELIVER

    def run(self, ctx: StationContext) -> StationOutcome:
        brief = load_brief(ctx)
        built = load_built(ctx)
        items: list[tuple[str, str, Artifact | None]] = [
            (
                suffix,
                label,
                {"source": built.source, "step": built.step, "stl": built.stl, "glb": built.glb}[
                    key
                ],
            )
            for key, suffix, label in _FILES
        ]
        print_state = self._print_state(ctx)
        if print_state["status"] == "sliced":
            items += self._print_files(ctx)
        run_dir = _run_dir(ctx, built.stl)
        target = run_dir / DELIVERABLES_DIR
        if target.is_symlink():
            raise RuntimeError(f"{target} is a link; refusing to deliver into it")
        target.mkdir(exist_ok=True)
        for (
            old
        ) in target.iterdir():  # our own folder: a rerun with a new title leaves no stale file
            if old.is_file() or old.is_symlink():
                old.unlink()

        stem = safe_name(brief.title)
        missing: list[str] = []
        mismatch: list[str] = []
        delivered: list[dict] = []
        for suffix, label, art in items:
            name = stem + suffix
            if art is None:
                missing.append(name)
                continue
            src = ctx.artifact_path(art)
            if not src.is_file() or src.stat().st_size == 0:
                missing.append(name)
                continue
            if _sha256(src) != art.sha256:  # the stored evidence no longer matches its record
                mismatch.append(name)
                continue
            dst = target / name
            tmp = target / f".{name}.tmp"
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)
            sha, size = _sha256(dst), dst.stat().st_size
            if size == 0:
                missing.append(name)
            elif sha != art.sha256:
                mismatch.append(name)
            delivered.append(
                {
                    "name": name,
                    "label": label,
                    "kind": art.kind.value,
                    "artifact": art.id,
                    "path": f"{DELIVERABLES_DIR}/{name}",
                    "sha256": sha,
                    "size_bytes": size,
                }
            )
        checks = [self._files_check(missing, mismatch)]
        checks.append(self._traceable_check(ctx, built, delivered))
        checks.append(self._mesh_check(target, built, delivered))
        if print_state["status"] == "sliced":
            checks.append(self._gcode_check(ctx, delivered, print_state))
        gate = GateResult(
            checks=tuple(checks),
            summary=(
                T.DELIVERED_SUMMARY
                if all(c.status is CheckStatus.PASSED for c in checks)
                else "Teslim doğrulanamadı: "
                + ", ".join(c.label for c in checks if c.status is not CheckStatus.PASSED)
                + "."
            ),
        )
        stations = self._station_notes(ctx)
        data = {
            "title": brief.title,
            "directory": DELIVERABLES_DIR,
            "files": delivered,
            "volume_mm3": {
                "measured": built.measurements.volume_mm3,
                "expected": brief.expectations.volume_mm3,
            },
            "stations": stations,
            "features_exhaustive": brief.expectations.features_exhaustive,
            "unlisted_features": unlisted_features(ctx.run),
            "sandbox": self._sandbox_note(ctx),
            "print": print_state["report"],
            "ok": gate.passed,
        }
        json_path = ctx.attempt_dir / "delivery.json"
        json_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        md_path = ctx.attempt_dir / "delivery.md"
        md_path.write_text(self._markdown(brief, built, data), encoding="utf-8")
        arts = (
            ctx.add_artifact(json_path, ArtifactKind.REPORT, {"role": "delivery"}),
            ctx.add_artifact(md_path, ArtifactKind.REPORT, {"role": "delivery_md"}),
        )
        return StationOutcome(gate=gate, artifacts=arts)

    # ------------------------------------------------------------------ the print stations

    @staticmethod
    def _print_state(ctx: StationContext) -> dict:
        """What the print stations did, for the checks and the report."""
        latest = ctx.run.station(StationId.SLICE).latest
        if latest is None:
            return {"status": "none", "report": None, "doc": None}
        if latest.status is StationStatus.SKIPPED:
            return {
                "status": "skipped",
                "report": {"status": "skipped", "reason": latest.skipped_reason},
                "doc": None,
            }
        doc, _ = load_slice(ctx)
        report, _ = load_printability(ctx)
        r = doc.report
        return {
            "status": "sliced",
            "doc": doc,
            "report": {
                "status": "sliced",
                "machine": doc.machine,
                "filament": doc.filament,
                "process": doc.process,
                "bed_type": doc.bed_type,
                "orientation": report.chosen.label,
                "slicer_version": doc.slicer_version,
                "print_time_s": r.print_time_s,
                "filament_mm": r.filament_mm,
                "filament_g": r.filament_g,
                "layers": r.layers,
                "layer_height_mm": doc.layer_height_mm,
                "support_used": r.support_used,
                "overrides": [
                    {"key": k, "value": v, "reason": doc.override_reasons.get(k)}
                    for k, v in doc.overrides.items()
                ],
                "verification": {"ok": doc.verified, "mismatches": doc.mismatches},
                "temperatures": {
                    k: r.effective.get(k)
                    for k in (
                        "nozzle_temperature",
                        "nozzle_temperature_initial_layer",
                        "bed_temperature",
                        "bed_temperature_initial_layer",
                    )
                },
                "gcode_sha256": doc.gcode_sha256,
                "feedback": DeliverStation._feedback_note(ctx),
            },
        }

    @staticmethod
    def _feedback_note(ctx: StationContext) -> dict:
        accepted = [
            {"id": s.id, "title": s.title, "kind": s.kind} for s in accepted_suggestions(ctx.run)
        ]
        taken = {a["id"] for a in accepted}
        offered: list[dict] = []
        latest = ctx.run.station(StationId.FEEDBACK).latest
        if latest is not None and latest.gate is not None:
            for check in latest.gate.checks:
                if check.id == DECISION_CHECK and isinstance(check.actual, dict):
                    offered = [o for o in check.actual.get("offered", []) if o["id"] not in taken]
        return {"accepted": accepted, "not_accepted": offered}

    @staticmethod
    def _print_files(ctx: StationContext) -> list[tuple[str, str, Artifact | None]]:
        def last(kind: ArtifactKind) -> Artifact | None:
            found = ctx.artifacts(kind, station=StationId.SLICE)
            return found[-1] if found else None

        items: list[tuple[str, str, Artifact | None]] = [
            (".gcode", "G-code", last(ArtifactKind.GCODE)),
        ]
        project = last(ArtifactKind.THREEMF)
        if project is not None:
            items.append(("_project.3mf", "Dilimleyici proje dosyası (3MF)", project))
        items.append(
            (
                "_slice_report.md",
                "Dilimleme raporu",
                last_artifact(ctx, ArtifactKind.REPORT, StationId.SLICE, ROLE_SLICE_MD),
            )
        )
        return items

    @staticmethod
    def _gcode_check(ctx: StationContext, delivered: list[dict], state: dict) -> Check:
        """The G-code that ships is the one SLICE verified, cut from the STL that ships."""
        doc: SliceDoc = state["doc"]
        gcode = next((d for d in delivered if d["kind"] == ArtifactKind.GCODE.value), None)
        stl = next((d for d in delivered if d["kind"] == ArtifactKind.STL.value), None)
        why = None
        if gcode is None:
            why = "G-code teslim edilemedi."
        elif gcode["sha256"] != doc.gcode_sha256:
            why = "teslim edilen G-code'un özeti doğrulananla uyuşmuyor."
        elif stl is None or stl["sha256"] != doc.stl_sha256:
            why = "G-code, teslim edilen STL'den dilimlenmemiş."
        elif not doc.verified:
            why = "G-code doğrulaması uyuşmazlık buldu."
        if why is None:
            return Check(
                id="deliver.gcode", label=TP.LABEL_DELIVER_GCODE, status=CheckStatus.PASSED
            )
        return Check(
            id="deliver.gcode",
            label=TP.LABEL_DELIVER_GCODE,
            status=CheckStatus.FAILED,
            message=TP.gcode_not_traceable(why),
            fix_hint=TP.GCODE_TRACE_HINT,
            fix_station=StationId.SLICE,
        )

    # ------------------------------------------------------------------ checks

    @staticmethod
    def _files_check(missing: list[str], mismatch: list[str]) -> Check:
        if not missing and not mismatch:
            return Check(id="deliver.files", label=T.LABEL_FILES, status=CheckStatus.PASSED)
        message = " ".join(
            m
            for m in (
                T.files_missing(missing) if missing else "",
                T.files_mismatch(mismatch) if mismatch else "",
            )
            if m
        )
        return Check(
            id="deliver.files",
            label=T.LABEL_FILES,
            status=CheckStatus.FAILED,
            message=message,
            fix_hint=T.FILES_HINT,
            fix_station=StationId.BUILD,
        )

    @staticmethod
    def _traceable_check(ctx: StationContext, built: BuiltModel, delivered: list[dict]) -> Check:
        stl = next((d for d in delivered if d["kind"] == ArtifactKind.STL.value), None)
        reports = [
            a
            for a in ctx.artifacts(ArtifactKind.REPORT, station=StationId.NUMERIC_VERIFY)
            if a.meta.get("role") == "numeric"
        ]
        why = None
        if stl is None:
            why = "STL teslim edilemedi."
        elif not reports:
            why = "sayısal doğrulama kaydı bulunamadı."
        elif ctx.run.station(StationId.NUMERIC_VERIFY).status not in ADVANCING:
            why = "sayısal doğrulama geçmedi."
        elif reports[-1].meta.get("stl_sha256") != stl["sha256"]:
            why = "doğrulanan STL'in özeti teslim edilenden farklı."
        if why is None:
            return Check(id="deliver.traceable", label=T.LABEL_TRACEABLE, status=CheckStatus.PASSED)
        return Check(
            id="deliver.traceable",
            label=T.LABEL_TRACEABLE,
            status=CheckStatus.FAILED,
            message=T.not_traceable(why),
            fix_hint=T.TRACEABLE_HINT,
            fix_station=StationId.BUILD,
        )

    @staticmethod
    def _mesh_check(target: Path, built: BuiltModel, delivered: list[dict]) -> Check:
        """Re-load the bytes that were copied and test them strictly: what ships is closed."""
        stl = next((d for d in delivered if d["kind"] == ArtifactKind.STL.value), None)
        why = None
        if stl is None:
            why = "STL teslim edilemedi."
        else:
            why = strict_mesh_problem(
                (target / stl["name"]).read_bytes(), built.measurements.solids
            )
        if why is None:
            return Check(id="deliver.mesh", label=T.LABEL_DELIVER_MESH, status=CheckStatus.PASSED)
        return Check(
            id="deliver.mesh",
            label=T.LABEL_DELIVER_MESH,
            status=CheckStatus.FAILED,
            message=T.deliver_mesh_failed(why),
            fix_hint=T.DELIVER_MESH_HINT,
            fix_station=StationId.BUILD,
        )

    # ------------------------------------------------------------------ report

    @staticmethod
    def _sandbox_note(ctx: StationContext) -> dict:
        """Which isolation the model code ran in; limited mode gets its warning here too."""
        latest = ctx.run.station(StationId.BUILD).latest
        check = next(
            (
                c
                for c in (latest.gate.checks if latest and latest.gate else ())
                if c.id == "build.sandbox"
            ),
            None,
        )
        mode = check.actual if check is not None else None
        return {
            "mode": mode,
            "limited": mode == "weak",
            "warning": LIMITED_WARNING_TR if mode == "weak" else None,
        }

    @staticmethod
    def _station_notes(ctx: StationContext) -> list[dict]:
        notes = []
        for sid in STATION_ORDER:
            if sid is StationId.DELIVER:
                continue
            latest = ctx.run.station(sid).latest
            if latest is None:
                continue
            warnings = [
                {"check": c.id, "label": c.label, "message": c.message}
                for c in (latest.gate.checks if latest.gate else ())
                if c.status is not CheckStatus.PASSED and not c.required
            ]
            notes.append(
                {
                    "id": sid.value,
                    "status": latest.status.value,
                    "skipped_reason": latest.skipped_reason,
                    "waivers": [{"check": w.check_id, "reason": w.reason} for w in latest.waivers],
                    "warnings": warnings,
                }
            )
        return notes

    @staticmethod
    def _markdown(brief: DesignBrief, built: BuiltModel, data: dict) -> str:
        lines = [f"# Teslim raporu: {brief.title}", "", brief.summary, ""]
        if data["sandbox"]["warning"]:
            lines += [f"**UYARI: {data['sandbox']['warning']}**", ""]
        lines += ["## Teslim edilen dosyalar", "", "| Dosya | Boyut | SHA-256 |", "|---|---|---|"]
        for f in data["files"]:
            lines.append(
                f"| {f['path']} ({f['label']}) | {T.fmt_size(f['size_bytes'])} | `{f['sha256']}` |"
            )
        m = built.measurements
        size = tuple(hi - lo for lo, hi in zip(m.bbox_min, m.bbox_max, strict=True))
        lines += ["", "## Model", ""]
        lines.append(f"- Ölçülen boyut: {' x '.join(num(s) for s in size)} mm")
        expected = brief.expectations.volume_mm3
        volume = f"- Hacim: {num(m.volume_mm3)} mm³"
        lines.append(volume + (f" (özetteki beklenen: {num(expected)} mm³)" if expected else ""))
        lines.append(
            "- Tam liste: "
            + ("evet" if data["features_exhaustive"] else "hayır (özet tüm özellikleri saymıyor)")
        )
        if data["unlisted_features"]:
            lines.append(
                f"- Modelde özetin saymadığı {data['unlisted_features']} özellik var "
                "(listelenmemiş delik)."
            )
        lines += _print_markdown(data["print"])
        lines += ["", "## İstasyonlar", ""]
        for s in data["stations"]:
            status = T.STATUS_TR.get(s["status"], s["status"])
            line = f"- {T.STATION_TR[s['id']]}: {status}"
            if s["skipped_reason"]:
                line += f" ({s['skipped_reason']})"
            lines.append(line)
            lines += [
                f"  - Kullanıcı kabulü: {w['check']}, gerekçe: {w['reason']}" for w in s["waivers"]
            ]
            lines += [f"  - Uyarı: {w['label']}: {w['message']}" for w in s["warnings"]]
        accepted = [w for s in data["stations"] for w in s["waivers"]]
        if not accepted:
            lines += ["", "Kullanıcı tarafından kabul edilen başarısız kontrol yok."]
        if brief.assumptions:
            lines += ["", "## Varsayımlar", ""] + [f"- {a}" for a in brief.assumptions]
        return "\n".join(lines) + "\n"


def _print_markdown(report: dict | None) -> list[str]:
    if report is None:
        return []
    lines = ["", "## Baskı", ""]
    if report["status"] == "skipped":
        return lines + [f"- Dilimleme yapılmadı: {report['reason']}."]
    seconds, grams = report["print_time_s"], report["filament_g"]
    lines += [
        f"- Yazıcı: {report['machine']}",
        f"- Filament: {report['filament']}",
        f"- Süreç: {report['process']} (katman {num(report['layer_height_mm'])} mm)",
        f"- Tabla tipi: {report['bed_type']}; yön: {report['orientation']}",
        f"- Tahmini süre: {TP.duration(seconds)}",
        f"- Filament: {TP.filament_amount(report['filament_mm'], grams)}; katman: {report['layers']}",
        f"- Destek: {'var' if report['support_used'] else 'yok'}",
        f"- Dilimleyici: OrcaSlicer {report['slicer_version']}",
    ]
    ver = report["verification"]
    lines.append(
        "- G-code doğrulaması: "
        + ("profillerle birebir uyumlu" if ver["ok"] else f"{len(ver['mismatches'])} uyuşmazlık")
    )
    lines += [f"  - {t}" for t in TP.effective_temperature_lines(report["temperatures"])]
    lines += ["", "### Uygulanan ayarlar", ""]
    if report["overrides"]:
        for o in report["overrides"]:
            lines.append(
                f"- {TP.setting_line(o['key'], o['value'])}"
                + (f": {o['reason']}" if o["reason"] else "")
            )
    else:
        lines.append("- Profil ayarlarına dokunulmadı.")
    fb = report["feedback"]
    lines += ["", "### Geri besleme", ""]
    if not fb["accepted"] and not fb["not_accepted"]:
        lines.append("- Öneri çıkmadı.")
    lines += [f"- Kabul edildi: {a['title']}" for a in fb["accepted"]]
    lines += [f"- Kabul edilmedi: {o['title']}" for o in fb["not_accepted"]]
    return lines

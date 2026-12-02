"""DELIVER station: files, hashes, traceability and the Turkish report."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import trimesh

from cadai_core.contracts import (
    ArtifactKind,
    Check,
    CheckStatus,
    GateResult,
    RunStatus,
    StationId,
    StationOutcome,
)
from cadai_core.line.api import Station, StationContext
from cadai_core.stations.deliver import DeliverStation, safe_name

from ._y_support import GOLDEN, GOLDEN_VOLUME, Rig

S = StationId
V = S.VISUAL_VERIFY


def finish(rig: Rig) -> None:
    rig.submit_source(GOLDEN)
    rig.advance()
    rig.submit_verdict()
    rig.advance()


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --------------------------------------------------------------------------- names


@pytest.mark.parametrize(
    ("title", "stem"),
    [
        ("L braket", "l_braket"),
        ("Çelik Şişe Tutucu (v2)!", "celik_sise_tutucu_v2"),
        ("İğne ÖĞÜTÜCÜ", "igne_ogutucu"),
        ("../../etc/passwd", "etc_passwd"),
        ("", "model"),
        ("???", "model"),
        ("x" * 200, "x" * 60),
    ],
)
def test_safe_name(title: str, stem: str) -> None:
    assert safe_name(title) == stem


# --------------------------------------------------------------------------- the happy path


def test_delivers_four_files_with_matching_hashes_and_a_valid_stl(rig: Rig) -> None:
    finish(rig)
    assert rig.run.status is RunStatus.COMPLETED
    folder = rig.store.run_dir(rig.rid) / "deliverables"
    assert sorted(p.name for p in folder.iterdir()) == [
        "l_braket.glb",
        "l_braket.py",
        "l_braket.step",
        "l_braket.stl",
    ]
    records = {
        a.kind: a
        for a in rig.store.get_artifacts(rig.rid).values()
        if a.station is S.BUILD
        and a.kind
        in (ArtifactKind.STL, ArtifactKind.STEP, ArtifactKind.GLB, ArtifactKind.CAD_SOURCE)
    }
    for kind, suffix in (
        (ArtifactKind.STL, ".stl"),
        (ArtifactKind.STEP, ".step"),
        (ArtifactKind.GLB, ".glb"),
        (ArtifactKind.CAD_SOURCE, ".py"),
    ):
        delivered = folder / f"l_braket{suffix}"
        assert delivered.stat().st_size > 0
        assert sha(delivered) == records[kind].sha256
    mesh = trimesh.load(folder / "l_braket.stl")
    assert mesh.is_watertight
    assert mesh.volume == pytest.approx(GOLDEN_VOLUME, rel=0.01)
    assert mesh.volume == pytest.approx(rig.brief.expectations.volume_mm3, rel=0.01)
    assert (folder / "l_braket.py").read_text() == GOLDEN
    checks = rig.checks(S.DELIVER)
    assert checks["deliver.files"].status is CheckStatus.PASSED
    assert checks["deliver.traceable"].status is CheckStatus.PASSED


def test_the_report_lists_files_hashes_and_what_was_skipped(rig: Rig) -> None:
    finish(rig)
    reports = {a.meta.get("role"): a for a in rig.artifacts(ArtifactKind.REPORT, S.DELIVER)}
    data = json.loads(rig.read(reports["delivery"]))
    folder = rig.store.run_dir(rig.rid) / "deliverables"
    assert data["ok"] is True and data["title"] == "L braket"
    by_name = {f["name"]: f for f in data["files"]}
    assert set(by_name) == {"l_braket.stl", "l_braket.step", "l_braket.glb", "l_braket.py"}
    stl = by_name["l_braket.stl"]
    assert stl["sha256"] == sha(folder / "l_braket.stl")
    assert stl["size_bytes"] == (folder / "l_braket.stl").stat().st_size
    assert stl["path"] == "deliverables/l_braket.stl"
    status = {s["id"]: s for s in data["stations"]}
    assert status["mesh_prep"]["skipped_reason"] == "Yalnızca mesh yolunda çalışır"
    assert status["printability"]["skipped_reason"] == "Baskı ortamı yapılandırılmamış"
    assert status["build"]["status"] == "passed" and "deliver" not in status
    assert data["volume_mm3"]["expected"] == pytest.approx(rig.brief.expectations.volume_mm3)

    md = rig.read(reports["delivery_md"])
    assert md.startswith("# Teslim raporu: L braket")
    assert "l_braket.stl" in md and stl["sha256"] in md
    assert "Basılabilirlik: atlandı (Baskı ortamı yapılandırılmamış)" in md
    assert "Mesh hazırlığı: atlandı (Yalnızca mesh yolunda çalışır)" in md
    assert "Kullanıcı tarafından kabul edilen başarısız kontrol yok." in md
    assert "Hacim: 6812,19 mm³" in md


def test_a_waived_check_and_a_warning_are_in_the_report(rig: Rig) -> None:
    rig.submit_source(GOLDEN)
    rig.advance()
    bad = {
        "bad": {"shape": "yanlış"},
        "issues": ({"what": "yüzey pürüzlü", "where": "üst", "severity": "minor"},),
    }
    rig.submit_verdict(**bad)
    rig.advance()
    rig.engine.rerun_from(rig.rid, V)  # a judged verdict is spent: the AI hands in a new one
    rig.submit_verdict(**bad)
    rig.advance()  # the second failed attempt
    rig.engine.rerun_from(rig.rid, V)  # the user is asked
    rig.engine.answer(rig.rid, {"visual_review": "Devam et (geçerli say)"})
    rig.engine.waive(rig.rid, V, ["visual.items.shape"], "Parça doğru, liste yanlış")
    run = rig.advance()
    assert run.status is RunStatus.COMPLETED
    md = rig.read(
        next(
            a
            for a in rig.artifacts(ArtifactKind.REPORT, S.DELIVER)
            if a.meta["role"] == "delivery_md"
        )
    )
    assert "Görsel doğrulama: kullanıcı kabulüyle geçti" in md
    assert "Kullanıcı kabulü: visual.items.shape, gerekçe: Parça doğru, liste yanlış" in md
    assert "Uyarı: Görselde küçük sorunlar" in md and "yüzey pürüzlü" in md
    assert "kabul edilen başarısız kontrol yok" not in md


# --------------------------------------------------------------------------- the two checks


class Tamper(Station):
    """MESH_PREP stand-in that damages the build STL on disk before DELIVER runs."""

    id = S.MESH_PREP

    def __init__(self, how: str) -> None:
        self.how = how

    def run(self, ctx: StationContext) -> StationOutcome:
        stl = ctx.artifacts(ArtifactKind.STL, station=S.BUILD)[-1]
        path = ctx.artifact_path(stl)
        path.write_bytes(b"" if self.how == "empty" else path.read_bytes() + b"tampered")
        return StationOutcome(skipped_reason="test")


@pytest.mark.parametrize(("how", "needle"), [("empty", "yok ya da boş"), ("changed", "uyuşmuyor")])
def test_a_damaged_or_changed_file_fails_deliver_files(
    store, clock, backend, brief, how: str, needle: str
) -> None:
    rig = Rig(store, clock, backend, override={S.MESH_PREP: Tamper(how)})
    rig.start(brief)
    finish(rig)
    assert rig.status(S.DELIVER) == "failed"
    c = rig.checks(S.DELIVER)["deliver.files"]
    assert c.status is CheckStatus.FAILED and needle in c.message and "l_braket.stl" in c.message
    assert c.fix_station is S.BUILD and not c.waivable


class LyingNumeric(Station):
    """Passes, but its record names a different STL than the one the build made."""

    id = S.NUMERIC_VERIFY

    def run(self, ctx: StationContext) -> StationOutcome:
        path = ctx.attempt_dir / "numeric.json"
        path.write_text("{}", encoding="utf-8")
        art = ctx.add_artifact(
            path, ArtifactKind.REPORT, {"role": "numeric", "stl_sha256": "0" * 64}
        )
        gate = GateResult(
            checks=(Check(id="x", label="x", status=CheckStatus.PASSED),), summary="ok"
        )
        return StationOutcome(gate=gate, artifacts=(art,))


def test_a_stl_that_numeric_verification_did_not_measure_is_not_delivered_as_verified(
    store, clock, backend, brief
) -> None:
    rig = Rig(store, clock, backend, override={S.NUMERIC_VERIFY: LyingNumeric()})
    rig.start(brief)
    finish(rig)
    assert rig.status(S.DELIVER) == "failed"
    c = rig.checks(S.DELIVER)["deliver.traceable"]
    assert c.status is CheckStatus.FAILED and "farklı" in c.message and not c.waivable
    assert rig.checks(S.DELIVER)["deliver.files"].status is CheckStatus.PASSED


def test_redelivery_leaves_no_stale_file_of_an_old_title(rig: Rig) -> None:
    folder = rig.store.run_dir(rig.rid) / "deliverables"
    folder.mkdir(parents=True)
    (folder / "old_name.stl").write_text("stale")
    finish(rig)
    assert not (folder / "old_name.stl").exists()


def test_a_link_in_place_of_the_folder_is_refused(rig: Rig, tmp_path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (rig.store.run_dir(rig.rid) / "deliverables").symlink_to(elsewhere, target_is_directory=True)
    finish(rig)
    assert rig.status(S.DELIVER) == "failed"
    assert "link" in (rig.latest(S.DELIVER).error or "")
    assert list(elsewhere.iterdir()) == []


def test_deliver_is_a_real_station_with_the_right_id() -> None:
    assert DeliverStation().id is S.DELIVER


# --------------------------------------------------------------------------- the strict mesh check


def _stl(mesh: trimesh.Trimesh) -> bytes:
    return mesh.export(file_type="stl")


def test_strict_mesh_problem_accepts_a_closed_box_and_names_every_defect(monkeypatch) -> None:
    from cadai_core.stations.deliver import strict_mesh_problem

    box = trimesh.creation.box(extents=(2, 3, 4))
    assert strict_mesh_problem(_stl(box), 1) is None
    assert "2 bekleniyordu" in (strict_mesh_problem(_stl(box), 2) or "")
    open_mesh = trimesh.Trimesh(box.vertices, box.faces[:-1], process=False)
    assert "kapalı değil" in (strict_mesh_problem(_stl(open_mesh), 1) or "")
    tris = list(box.triangles) + [[[1, 1, 1], [1, 1, 1], [1.2, 1, 1]]]
    soup = trimesh.Trimesh(
        vertices=[v for t in tris for v in t],
        faces=[[3 * i, 3 * i + 1, 3 * i + 2] for i in range(len(tris))],
        process=False,
    )
    assert "sıfır alanlı" in (strict_mesh_problem(_stl(soup), 1) or "")
    inside_out = trimesh.Trimesh(box.vertices, box.faces[:, ::-1], process=False)
    assert "hacim" in (strict_mesh_problem(_stl(inside_out), 1) or "")
    assert strict_mesh_problem(b"nope", 1) == "dosyada üçgen yok."  # not a mesh at all

    def refuse(*_a, **_k):
        raise ValueError("bad header")

    monkeypatch.setattr(trimesh, "load", refuse)  # a loader that gives up is a failed delivery
    assert strict_mesh_problem(_stl(box), 1) == "dosya okunamadı (ValueError)."


def test_delivery_re_checks_the_copied_stl_file(rig: Rig) -> None:
    finish(rig)
    assert rig.status(S.DELIVER) == "passed"
    assert rig.checks(S.DELIVER)["deliver.mesh"].status is CheckStatus.PASSED

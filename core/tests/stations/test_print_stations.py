"""PRINTABILITY, SLICE and DELIVER of the print part of the line, driven through the engine with the
real build, the REAL OrcaSlicer (shared test home) and a mesh-based analyzer standing in for the
printability library (see ``_print_support``). FEEDBACK has its own file."""

from __future__ import annotations

import json

from cadai_core.backends.api import SettingMismatch, SliceRequest
from cadai_core.contracts import ArtifactKind, CheckStatus, StationId

from ._print_env import Env, finish
from ._print_support import SimpleAnalyzer, pick_setup

S = StationId


# --------------------------------------------------------------------------- printability


def test_without_a_setup_the_ai_is_asked_to_ask_the_user(env: Env) -> None:
    env.to_printability()
    latest = env.rig.latest(S.PRINTABILITY)
    assert env.status(S.PRINTABILITY) == "waiting_agent"
    work = latest.work[0]
    assert work.id == "print_setup" and len(work.instructions) <= 1200
    assert "ASK THE USER" in work.instructions and "project printers" in work.instructions
    assert "propose" in work.instructions
    assert env.analyzer.calls == []


def test_an_unconfirmed_setup_is_asked_as_one_turkish_card(env: Env) -> None:
    env.print_store.save_setup(env.setup)
    env.to_printability()
    assert env.status(S.PRINTABILITY) == "waiting_user"
    q = env.rig.latest(S.PRINTABILITY).questions[0]
    assert q.options == ("Onayla",)
    for needle in (
        "Önerilen baskı kurulumu (henüz onaylanmadı)",
        "Yazıcı: Prusa MK4S 0.4 nozzle (Prusa)",
        "Nozül: 0,40 mm",
        "Tabla hacmi: 250 x 210 x 220 mm",
        "Filament: Generic PLA @Prusa MK4S",
        "Süreç: 0.20mm SPEED @MK4S 0.4 (katman 0,20 mm)",
        "Tabla tipi: Textured PEI Plate",
        "Bu kurulumla devam edilsin mi?",
    ):
        assert needle in q.text, needle
    assert env.analyzer.calls == []  # nothing is measured against an unconfirmed setup


def test_a_setup_confirmed_before_is_asked_again_in_every_run(env: Env) -> None:
    env.print_store.save_setup(env.setup.model_copy(update={"confirmed": True}))
    env.to_printability()
    q = env.rig.latest(S.PRINTABILITY).questions[0]
    assert "Geçen seferki baskı kurulumu (onaylanmış)" in q.text
    assert env.status(S.PRINTABILITY) == "waiting_user"


def test_confirming_runs_the_analysis_and_publishes_the_artifacts(env: Env) -> None:
    env.to_slice()
    assert env.status(S.PRINTABILITY) == "passed", env.rig.latest(S.PRINTABILITY).gate
    assert len(env.analyzer.calls) == 1 and env.analyzer.calls[0]["intent"].purpose
    # the confirmation is remembered as the app-wide default
    assert env.print_store.load_setup().confirmed is True
    arts = {
        a.meta.get("role"): a
        for a in env.rig.store.get_artifacts(env.rig.rid).values()
        if a.station is S.PRINTABILITY
    }
    assert {"printability", "printability_md", "printability_heatmap", "print_setup"} <= set(arts)
    saved = json.loads(env.rig.store.artifact_path(env.rig.rid, arts["print_setup"]).read_text())
    assert saved["confirmed"] is True and saved["machine"]["name"] == env.setup.machine.name
    md = env.rig.store.artifact_path(env.rig.rid, arts["printability_md"]).read_text("utf-8")
    assert "Basılabilirlik raporu" in md and "ölçülmemiş" in md  # the calibration is named


def test_a_reply_in_other_words_goes_back_to_the_ai(env: Env) -> None:
    env.print_store.save_setup(env.setup)
    env.to_printability()
    qid = env.rig.latest(S.PRINTABILITY).questions[0].id
    env.rig.engine.answer(env.rig.rid, {qid: "0.6 nozul olsun"})
    assert env.status(S.PRINTABILITY) == "waiting_agent"
    work = env.rig.latest(S.PRINTABILITY).work[0]
    assert "0.6 nozul olsun" in work.instructions and "print_setup" in work.instructions


def test_a_changed_setup_is_confirmed_again(env: Env, slicer_backend) -> None:
    env.print_store.save_setup(env.setup)
    env.to_printability()
    env.confirm()
    assert env.status(S.PRINTABILITY) == "passed"
    env.print_store.save_setup(pick_setup(slicer_backend, "bambu"))
    env.rig.engine.rerun_from(env.rig.rid, S.PRINTABILITY)
    q = env.rig.latest(S.PRINTABILITY).questions[0]
    assert "Bambu Lab A1" in q.text


def test_without_a_ready_slicer_the_gate_stays_and_says_how_to_install(env: Env) -> None:
    env.print_store.save_setup(env.setup)
    env.provider.backend = None
    env.to_printability()
    assert env.status(S.PRINTABILITY) == "failed"
    c = env.check(S.PRINTABILITY, "printability.slicer")
    assert c.status is CheckStatus.FAILED and c.waivable is False
    assert "POST /v1/print/slicer/update" in c.fix_hint and "Ayarlar" in c.fix_hint
    assert "etkin sürüm yok" in c.message
    # nothing was installed silently and nothing else ran
    assert env.analyzer.calls == [] and env.status(S.SLICE) == "pending"


def test_proven_incompatible_profiles_keep_the_gate(env: Env, slicer_backend) -> None:
    prusa = env.setup
    bad = prusa.model_copy(
        update={"process": pick_setup(slicer_backend, "bambu").process}  # a BBL process
    )
    env.print_store.save_setup(bad)
    env.to_printability()
    assert env.status(S.PRINTABILITY) == "failed"
    c = env.check(S.PRINTABILITY, "printability.compat")
    assert c.required and c.waivable is False and "uyumlu değil" in c.message
    assert "project printers" in c.fix_hint


def test_unknown_compatibility_is_a_warning_not_a_stop(env: Env) -> None:
    env.wrapped.compat = "unknown"
    env.to_slice()
    assert env.status(S.PRINTABILITY) == "passed"
    c = env.check(S.PRINTABILITY, "printability.compat")
    assert c.status is CheckStatus.NOT_CHECKED and c.required is False
    assert "uyumluluk doğrulanamadı" in c.message.lower() or "doğrulanamadı" in c.message


def test_an_unknown_profile_in_the_setup_goes_back_to_the_ai(env: Env) -> None:
    broken = env.setup.model_copy(
        update={"filament": env.setup.filament.model_copy(update={"name": "Yok Böyle Filament"})}
    )
    env.print_store.save_setup(broken)
    env.to_printability()
    assert env.status(S.PRINTABILITY) == "waiting_agent"
    assert "Yok Böyle Filament" in env.rig.latest(S.PRINTABILITY).work[0].instructions


def test_a_damaged_setup_file_goes_back_to_the_ai(env: Env) -> None:
    env.print_store.setup_path.parent.mkdir(parents=True)
    env.print_store.setup_path.write_text("{not json", encoding="utf-8")
    env.to_printability()
    assert env.status(S.PRINTABILITY) == "waiting_agent"
    assert "cannot be used" in env.rig.latest(S.PRINTABILITY).work[0].instructions


def test_a_part_that_does_not_fit_keeps_the_gate_and_names_axis_and_amount(
    env: Env, slicer_backend
) -> None:
    small = slicer_backend.search_profiles
    # a printer whose bed is smaller than the 40 x 30 x 40 mm bracket cannot be had from the stock
    # list, so squeeze the limits the way a small printer would
    from cadai_core.backends.api import PrinterLimits

    real_limits = env.wrapped._real.limits

    def tiny(machine, process):
        lim = real_limits(machine, process)
        return PrinterLimits(**{**lim.model_dump(), "build_volume_mm": (200.0, 200.0, 25.0)})

    env.wrapped.limits = tiny  # type: ignore[method-assign]
    env.to_slice()
    assert small is not None and env.status(S.PRINTABILITY) == "failed"
    c = env.check(S.PRINTABILITY, "printability.build_volume.1")
    assert c.required and c.waivable is False and c.fix_station is S.ANALYSIS
    assert "Z ekseninde" in c.message and "15,0 mm" in c.message
    assert "analysis" in c.fix_hint and "print_setup" in c.fix_hint


def test_a_needed_setting_is_applied_by_the_line_and_shown(env: Env) -> None:
    original = env.analyzer.__call__

    def with_support(*a, **kw):
        report = original(*a, **kw)
        return report.model_copy(
            update={
                "overrides": {"enable_support": True},
                "override_reasons": {"enable_support": "çıkıntı destek gerektiriyor"},
            }
        )

    env.rig.stations[S.PRINTABILITY]._analyzer = with_support  # type: ignore[attr-defined]
    env.to_slice()
    assert env.status(S.PRINTABILITY) == "passed"
    c = env.check(S.PRINTABILITY, "printability.apply.enable_support")
    assert c.status is CheckStatus.PASSED
    assert "Şu ayar uygulanacak: destek: açık" in c.message and "çıkıntı" in c.message


def test_a_warning_never_blocks_and_the_calibration_gap_is_named(env: Env) -> None:
    env.rig.stations[S.PRINTABILITY]._analyzer = SimpleAnalyzer(brim_warning=True)  # type: ignore[attr-defined]
    env.to_slice()
    assert env.status(S.PRINTABILITY) == "passed"
    c = env.check(S.PRINTABILITY, "printability.bed_contact.1")
    assert c.required is False and c.status is CheckStatus.FAILED


def test_the_orientation_is_asked_once_when_two_scores_are_close(env: Env) -> None:
    analyzer = env.analyzer
    first = analyzer.__call__

    def close(*a, **kw):
        report = first(*a, **kw)
        a0, a1, *rest = report.orientations
        a1 = a1.model_copy(update={"score": a0.score * 1.05 + 0.0001, "fits": True})
        return report.model_copy(update={"orientations": (a0, a1, *rest)})

    env.rig.stations[S.PRINTABILITY]._analyzer = close  # type: ignore[attr-defined]
    env.to_slice()
    assert env.status(S.PRINTABILITY) == "waiting_user"
    q = env.rig.latest(S.PRINTABILITY).questions[0]
    assert q.id == "printability.orientation" and len(q.options) >= 2
    assert q.options[0].startswith("1. ") and "destek" in q.text
    other = q.options[1]
    env.rig.engine.answer(env.rig.rid, {q.id: other})
    assert env.status(S.PRINTABILITY) == "passed"
    chosen = env.rig.latest(S.PRINTABILITY).gate
    assert chosen is not None and "sizin seçiminiz" in " ".join(
        c.message or "" for c in chosen.checks
    )


def test_the_orientation_is_not_asked_when_the_best_is_clear(env: Env) -> None:
    env.to_slice()  # the bracket has one clear best orientation
    assert env.status(S.PRINTABILITY) == "passed"
    assert all(q.id != "printability.orientation" for q in env.rig.latest(S.PRINTABILITY).questions)


def test_an_orientation_note_makes_the_station_ask(env: Env, brief) -> None:
    noted = brief.model_copy(
        update={"intent": brief.intent.model_copy(update={"orientation_notes": "taban düz kalsın"})}
    )
    env.rig.engine.submit(env.rig.rid, S.ANALYSIS, "design_brief", noted.model_dump_json())
    env.print_store.save_setup(env.setup)
    env.rig.brief = noted
    env.to_printability()
    env.confirm()
    q = env.rig.latest(S.PRINTABILITY).questions[0]
    assert q.id == "printability.orientation" and "taban düz kalsın" in q.text


# --------------------------------------------------------------------------- model only


def test_model_only_skips_the_three_print_stations_and_delivery_says_so(env: Env) -> None:
    env.print_store.save_setup(env.setup)
    env.rig.engine.submit(env.rig.rid, S.PRINTABILITY, "options", json.dumps({"print": False}))
    env.to_printability()
    run = env.rig.run
    assert run.status.value == "completed", run.status
    for sid in (S.PRINTABILITY, S.SLICE, S.FEEDBACK):
        assert env.status(sid) == "skipped"
        assert env.rig.latest(sid).skipped_reason == "Kullanıcı yalnızca model istedi"
    assert env.analyzer.calls == [] and env.wrapped.slice_calls == []
    files = sorted(
        p.suffix for p in (env.rig.store.run_dir(env.rig.rid) / "deliverables").iterdir()
    )
    assert ".gcode" not in files
    md = (env.rig.store.run_dir(env.rig.rid) / "deliverables").parent
    delivery = next(
        a
        for a in env.rig.store.get_artifacts(env.rig.rid).values()
        if a.meta.get("role") == "delivery"
    )
    data = json.loads(env.rig.store.artifact_path(env.rig.rid, delivery).read_text())
    assert data["print"] == {"status": "skipped", "reason": "Kullanıcı yalnızca model istedi"}
    assert md.is_dir()


def test_print_defaults_to_on_without_the_option(env: Env) -> None:
    env.print_store.save_setup(env.setup)
    env.to_printability()
    assert env.status(S.PRINTABILITY) == "waiting_user"


# --------------------------------------------------------------------------- slice


def test_the_slice_makes_verified_gcode_with_the_profile_temperatures(env: Env) -> None:
    env.to_slice()
    assert env.status(S.SLICE) == "passed", env.rig.latest(S.SLICE).gate
    gate = env.rig.latest(S.SLICE).gate
    assert gate is not None
    ids = {c.id: c for c in gate.checks}
    for cid in ("slice.ok", "slice.verify", "slice.gcode.volume", "slice.layers", "slice.filament"):
        assert ids[cid].status is CheckStatus.PASSED, ids[cid]
    kinds = {
        a.kind: a for a in env.rig.store.get_artifacts(env.rig.rid).values() if a.station is S.SLICE
    }
    assert ArtifactKind.GCODE in kinds and ArtifactKind.THREEMF in kinds
    gcode = env.rig.store.artifact_path(env.rig.rid, kinds[ArtifactKind.GCODE]).read_text()
    nozzle = env.wrapped.resolve(env.setup.filament).values["nozzle_temperature"]
    want = int(float(nozzle[0] if isinstance(nozzle, list) else nozzle))
    assert f"M104 S{want}" in gcode or f"M109 S{want}" in gcode
    doc = json.loads(
        env.rig.store.artifact_path(
            env.rig.rid,
            next(
                a
                for a in env.rig.store.get_artifacts(env.rig.rid).values()
                if a.meta.get("role") == "slice"
            ),
        ).read_text()
    )
    assert doc["verified"] is True and doc["machine"] == env.setup.machine.name
    assert doc["slicer_version"] and doc["report"]["layers"] > 10


def test_slice_md_is_turkish_and_complete(env: Env) -> None:
    env.to_slice()
    art = next(
        a
        for a in env.rig.store.get_artifacts(env.rig.rid).values()
        if a.meta.get("role") == "slice_md"
    )
    md = env.rig.store.artifact_path(env.rig.rid, art).read_text("utf-8")
    for needle in (
        "# Dilimleme raporu",
        "Yazıcı: Prusa MK4S 0.4 nozzle",
        "Tahmini süre:",
        "Filament:",
        "Katman:",
        "Destek: yok",
        "OrcaSlicer 2.5.3",
        "Uygulanan ayarlar",
        "birebir uyuşuyor",
    ):
        assert needle in md, needle


def test_a_gcode_made_with_the_wrong_profile_is_never_delivered(env: Env, slicer_backend) -> None:
    """The slice is run with ANOTHER filament than requested; verify reads the temperatures out
    of the G-code and finds the difference; the check stays and cannot be waived."""
    other = next(
        r
        for r, _ in slicer_backend.compatible_profiles(
            env.setup.machine, env.setup.filament.kind, "PETG", 30
        )
        if r.name != env.setup.filament.name
        and slicer_backend.resolve(r).values["nozzle_temperature"]
        != slicer_backend.resolve(env.setup.filament).values["nozzle_temperature"]
    )
    env.print_store.save_setup(env.setup)

    original = env.wrapped.slice

    def wrong(request: SliceRequest, out_dir, timeout_s=600.0):
        env.wrapped.slice_with = request.model_copy(update={"filament": other})
        try:
            return original(request, out_dir, timeout_s)
        finally:
            env.wrapped.slice_with = None

    env.wrapped.slice = wrong  # type: ignore[method-assign]
    env.to_printability()
    env.confirm()
    assert env.status(S.SLICE) == "failed"
    gate = env.rig.latest(S.SLICE).gate
    assert gate is not None
    bad = [c for c in gate.checks if c.id.startswith("slice.verify.")]
    assert bad and all(c.required and c.waivable is False for c in bad)
    temp = next(c for c in bad if c.id == "slice.verify.nozzle_temperature")
    assert temp.expected is not None and temp.actual is not None and temp.expected != temp.actual
    assert "teslim edilmez" in temp.message and str(temp.expected) in temp.message
    assert env.status(S.DELIVER) == "pending"
    # the spoiled G-code is kept as evidence, marked unverified
    art = next(
        a for a in env.rig.store.get_artifacts(env.rig.rid).values() if a.kind is ArtifactKind.GCODE
    )
    assert art.meta["verified"] is False


def test_a_slicer_failure_keeps_the_gate_with_its_reason(env: Env) -> None:
    env.wrapped.force_error = "parça tablaya sığmıyor: 400.0x30.0 mm, tabla 250x210 mm"
    env.to_slice()
    assert env.status(S.SLICE) == "failed"
    c = env.check(S.SLICE, "slice.ok")
    assert "tablaya sığmıyor" in c.message and c.fix_station is S.PRINTABILITY
    env.wrapped.force_error = "model dosyası okunamadı (x.stl)"
    env.rig.engine.retry(env.rig.rid, S.SLICE)
    assert env.check(S.SLICE, "slice.ok").fix_station is S.BUILD


def test_support_that_the_analysis_did_not_ask_for_is_caught(env: Env) -> None:
    """The analysis asks for support the model does not need: the G-code has none and the
    check says the expectation and the file disagree."""
    original = env.analyzer.__call__

    def wants_support(*a, **kw):
        report = original(*a, **kw)
        return report.model_copy(
            update={
                "overrides": {"enable_support": True},
                "override_reasons": {"enable_support": "x"},
            }
        )

    env.rig.stations[S.PRINTABILITY]._analyzer = wants_support  # type: ignore[attr-defined]
    env.to_slice()
    assert env.status(S.SLICE) == "failed"
    c = env.check(S.SLICE, "slice.support")
    assert "destek açtı ama G-code'da destek yok" in c.message and c.waivable is False


def test_a_profile_with_support_on_is_switched_off_when_the_analysis_wants_none(
    env: Env, slicer_backend
) -> None:
    real_resolve = env.wrapped._real.resolve

    def resolve(ref):
        r = real_resolve(ref)
        if ref.kind.value == "process":
            return r.model_copy(update={"values": {**r.values, "enable_support": "1"}})
        return r

    env.wrapped.resolve = resolve  # type: ignore[method-assign]
    env.to_slice()
    doc_art = next(
        a
        for a in env.rig.store.get_artifacts(env.rig.rid).values()
        if a.meta.get("role") == "slice"
    )
    assert doc_art.meta["overrides"]["enable_support"] is False


# --------------------------------------------------------------------------- deliver


def test_delivery_carries_the_verified_gcode_and_the_slice_report(env: Env) -> None:
    finish(env)
    assert env.rig.run.status.value == "completed", env.rig.run.halted_at
    folder = env.rig.store.run_dir(env.rig.rid) / "deliverables"
    names = sorted(p.name for p in folder.iterdir() if not p.name.startswith("."))
    assert any(n.endswith(".gcode") for n in names)
    assert any(n.endswith("_slice_report.md") for n in names)
    assert any(n.endswith("_project.3mf") for n in names)
    slice_art = next(
        a for a in env.rig.store.get_artifacts(env.rig.rid).values() if a.kind is ArtifactKind.GCODE
    )
    gcode = next(p for p in folder.iterdir() if p.suffix == ".gcode")
    assert gcode.read_bytes() == env.rig.store.artifact_path(env.rig.rid, slice_art).read_bytes()
    delivery = next(
        a
        for a in env.rig.store.get_artifacts(env.rig.rid).values()
        if a.meta.get("role") == "delivery"
    )
    data = json.loads(env.rig.store.artifact_path(env.rig.rid, delivery).read_text())
    p = data["print"]
    assert p["status"] == "sliced" and p["machine"] == env.setup.machine.name
    assert p["verification"]["ok"] is True and p["slicer_version"] == "2.5.3"
    assert p["print_time_s"] > 0 and p["gcode_sha256"] == slice_art.sha256
    md = (
        env.rig.store.artifact_path(
            env.rig.rid,
            next(
                a
                for a in env.rig.store.get_artifacts(env.rig.rid).values()
                if a.meta.get("role") == "delivery_md"
            ),
        )
    ).read_text("utf-8")
    assert "## Baskı" in md and "Tahmini süre" in md and "Geri besleme" in md
    check = env.check(S.DELIVER, "deliver.gcode")
    assert check.status is CheckStatus.PASSED


def test_a_gcode_changed_after_the_slice_is_not_delivered(env: Env) -> None:
    finish(env)
    art = next(
        a for a in env.rig.store.get_artifacts(env.rig.rid).values() if a.kind is ArtifactKind.GCODE
    )
    path = env.rig.store.artifact_path(env.rig.rid, art)
    path.write_text(path.read_text() + "\nM104 S300\n")
    env.rig.engine.rerun_from(env.rig.rid, S.DELIVER)
    assert env.status(S.DELIVER) == "failed"
    c = env.check(S.DELIVER, "deliver.files")
    assert c.status is CheckStatus.FAILED and ".gcode" in c.message


def test_three_printers_of_three_vendors_use_the_same_code(
    tmp_path, slicer_backend, store, clock, backend, brief
) -> None:
    """Printer independence: the same stations, three vendors' profiles, three verified G-codes
    whose temperatures are each profile's own."""
    seen = {}
    for key in ("prusa", "creality", "bambu"):
        env = Env(tmp_path / key, slicer_backend, store, clock, backend, brief)
        env.print_store.save_setup(pick_setup(slicer_backend, key))
        env.to_printability()
        env.confirm()
        assert env.status(S.SLICE) == "passed", (key, env.rig.latest(S.SLICE).gate)
        art = next(
            a for a in store.get_artifacts(env.rig.rid).values() if a.kind is ArtifactKind.GCODE
        )
        text = store.artifact_path(env.rig.rid, art).read_text()
        profile = slicer_backend.resolve(pick_setup(slicer_backend, key).filament).values
        temp = profile["nozzle_temperature"]
        temp = temp[0] if isinstance(temp, list) else temp
        assert f"S{int(float(temp))}" in text
        seen[key] = art.sha256
    assert len(set(seen.values())) == 3


def test_verify_mismatch_type_is_the_contract_one() -> None:
    m = SettingMismatch(key="nozzle_temperature", expected=220, actual=250)
    assert (m.key, m.expected, m.actual) == ("nozzle_temperature", 220, 250)


# --------------------------------------------------------------------------- the bed plate


def gcode_text(env: Env) -> str:
    art = next(
        a for a in env.rig.store.get_artifacts(env.rig.rid).values() if a.kind is ArtifactKind.GCODE
    )
    return env.rig.store.artifact_path(env.rig.rid, art).read_text()


def bed_commands(text: str) -> set[float]:
    import re

    return {float(x) for x in re.findall(r"^M1[49]0 S(\d+)", text, re.MULTILINE)} - {0.0}


def test_the_old_trial_setup_is_warned_on_the_card_and_in_every_report(
    env: Env, slicer_backend
) -> None:
    """The trial that printed PETG on a 45 C bed: the plate was picked by default. Named that way
    (it is what an AI or an old setup file can still say) the user now sees it, in numbers."""
    old = pick_setup(slicer_backend, "prusa_petg")  # bed: the printer's fallback, Textured PEI
    assert old.bed_type == "Textured PEI Plate"
    env.to_slice(setup=old)
    # (to_slice already confirmed: look at the card that was shown)
    card = next(q.text for a in env.rig.run.station(S.PRINTABILITY).attempts for q in a.questions)
    assert "Tabla sıcaklığı (Textured PEI Plate): tanımsız (filament profili tanımlamıyor)" in card
    assert "Nozül sıcaklığı: 240 °C" in card
    assert "Uyarı: Seçili tabla tipi (Textured PEI Plate) için filament profili sıcaklık" in card
    assert "High Temp Plate (90 °C)" in card  # the way out is named on the card itself
    # printability: a warning that does not stop the line
    c = env.check(S.PRINTABILITY, "printability.temp.bed_undefined")
    assert c.required is False and c.status is CheckStatus.FAILED
    # the file commands 45 C for PETG: the slice warns, in the G-code's own numbers
    assert bed_commands(gcode_text(env)) == {45.0}
    w = env.check(S.SLICE, "slice.plausible.tabla")
    assert w.required is False and "Tabla 45 °C; PETG için alışılmış aralık 70–90 °C" in w.message
    assert "Tabla tipi yanlış seçilmiş olabilir" in w.message
    while env.rig.run.status.value == "waiting_user":
        env.rig.answer_questions()
    assert env.rig.run.status.value == "completed"
    # and it can not be delivered quietly: the report carries the warning
    md_art = next(
        a
        for a in env.rig.store.get_artifacts(env.rig.rid).values()
        if a.meta.get("role") == "delivery_md"
    )
    md = env.rig.store.artifact_path(env.rig.rid, md_art).read_text("utf-8")
    assert "Uyarı: Sıcaklık malzemeye uygun: Tabla 45 °C; PETG" in md
    assert "Tabla sıcaklığı: 45 °C" in md and "Nozül sıcaklığı: 240 °C" in md


def test_a_plate_the_profile_decides_is_chosen_with_the_reason_and_heats_the_bed(
    env: Env, slicer_backend
) -> None:
    env.to_slice(setup=pick_setup(slicer_backend, "prusa_petg", bed=""))
    assert env.status(S.SLICE) == "passed", env.rig.latest(S.SLICE).gate
    card = next(q.text for a in env.rig.run.station(S.PRINTABILITY).attempts for q in a.questions)
    assert "Tabla tipi: High Temp Plate" in card
    assert "Tabla sıcaklığı (High Temp Plate): 90 °C (ilk katman 85 °C)" in card
    assert "Uyarı" not in card
    bed = env.check(S.PRINTABILITY, "printability.bed")
    assert bed.status is CheckStatus.PASSED and bed.actual == "High Temp Plate"
    assert "filament profili yalnızca bu tip için sıcaklık tanımlıyor" in bed.message
    assert env.analyzer.calls[0]["mesh"]  # the analysis ran with the plate decided
    assert bed_commands(gcode_text(env)) == {90.0, 85.0}
    assert not [
        c for c in env.rig.latest(S.SLICE).gate.checks if c.id.startswith("slice.plausible")
    ]
    # the reports say the temperatures and the reason
    arts = {a.meta.get("role"): a for a in env.rig.store.get_artifacts(env.rig.rid).values()}
    pmd = env.rig.store.artifact_path(env.rig.rid, arts["printability_md"]).read_text("utf-8")
    assert "Tabla tipi: High Temp Plate (tabla tipi: High Temp Plate — filament profili" in pmd
    assert "Tabla sıcaklığı (High Temp Plate): 90 °C (ilk katman 85 °C)" in pmd
    smd = env.rig.store.artifact_path(env.rig.rid, arts["slice_md"]).read_text("utf-8")
    assert "Nozül sıcaklığı: 240 °C" in smd and "Tabla sıcaklığı: 90 °C (ilk katman 85 °C)" in smd
    # the saved default now names the plate that was decided
    assert env.print_store.load_setup().bed_type == "High Temp Plate"


def test_an_unclear_plate_is_asked_with_each_temperature_and_never_guessed(
    env: Env, slicer_backend
) -> None:
    env.print_store.save_setup(pick_setup(slicer_backend, "prusa_pla", bed=""))
    env.to_printability()
    q = env.rig.latest(S.PRINTABILITY).questions[0]
    assert q.id.startswith("print_bed_") and env.analyzer.calls == []
    assert q.options == ("Cool Plate — 35 °C", "High Temp Plate — 60 °C")
    assert "Hat bunu kendi seçmedi" in q.text and "birden çok tabla tipi" in q.text
    env.rig.engine.answer(env.rig.rid, {q.id: "High Temp Plate — 60 °C"})
    card = env.rig.latest(S.PRINTABILITY).questions[0]
    assert card.id.startswith("print_setup_") and "Tabla tipi: High Temp Plate" in card.text
    assert "Tabla sıcaklığı (High Temp Plate): 60 °C" in card.text
    env.confirm()
    assert env.status(S.SLICE) == "passed"
    assert bed_commands(gcode_text(env)) == {60.0}
    bed = env.check(S.PRINTABILITY, "printability.bed")
    assert "kullanıcı seçti" in bed.message
    assert env.print_store.load_setup().bed_type == "High Temp Plate"


def test_an_unreadable_plate_answer_goes_back_to_the_ai(env: Env, slicer_backend) -> None:
    env.print_store.save_setup(pick_setup(slicer_backend, "prusa_pla", bed=""))
    env.to_printability()
    q = env.rig.latest(S.PRINTABILITY).questions[0]
    env.rig.engine.answer(env.rig.rid, {q.id: "bilmem"})
    assert env.status(S.PRINTABILITY) == "waiting_agent"
    assert "bilmem" in env.rig.latest(S.PRINTABILITY).work[0].instructions


def test_the_limits_given_to_the_analysis_never_carry_a_silent_plate(
    env: Env, slicer_backend
) -> None:
    env.to_slice(setup=pick_setup(slicer_backend, "prusa_petg", bed=""))
    seen = env.analyzer.calls[0]
    assert env.rig.run.station(S.PRINTABILITY).status.value == "passed" and seen["mesh"]
    report = json.loads(
        env.rig.store.artifact_path(
            env.rig.rid,
            next(
                a
                for a in env.rig.store.get_artifacts(env.rig.rid).values()
                if a.meta.get("role") == "printability"
            ),
        ).read_text()
    )
    assert report["limits"]["bed_type"] == "High Temp Plate" == report["setup"]["bed_type"]

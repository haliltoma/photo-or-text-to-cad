"""Suggestions stay inside the closed set; the summary stays short; runs are repeatable."""

from __future__ import annotations

import pytest
import trimesh
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from cadai_core.printability import analyze, overhang_faces, summarize, thin_wall_regions, verdict
from cadai_core.printing import FindingKind, Severity, SuggestionKind
from cadai_core.slicer.overrides import ALLOWED, validate_overrides

from . import _parts as P


def _assert_closed_set(rep) -> None:
    for s in rep.suggestions:
        if s.kind is SuggestionKind.SETTING:
            assert s.change["key"] in ALLOWED, s
            validate_overrides({s.change["key"]: s.change["value"]}, {}, {})
        elif s.kind is SuggestionKind.ORIENTATION:
            assert len(s.change["rpy_deg"]) == 3
        elif s.kind is SuggestionKind.DESIGN:
            assert s.change["station"] in ("build", "analysis") and s.change["hint"]
        elif s.kind is SuggestionKind.CALIBRATE:
            assert s.change["fields"]
    assert set(rep.overrides) <= set(ALLOWED)
    assert set(rep.override_reasons) == set(rep.overrides)
    validate_overrides(rep.overrides, {}, {})
    ids = {s.id for s in rep.suggestions}
    assert len(ids) == len(rep.suggestions)
    for f in rep.findings:
        assert set(f.suggestion_ids) <= ids
        assert len(f.regions) <= 8


@pytest.mark.parametrize(
    "part",
    [P.ramp(60), P.t_part(), P.box(5, 5, 80), P.box(300, 300, 300), P.cylinder(10, 60)],
    ids=["ramp", "t", "bar", "huge", "cylinder"],
)
def test_suggestions_use_allowed_keys_only(run, part):
    _assert_closed_set(run(part, orientation=P.modelled()))
    _assert_closed_set(run(part))


def _shape(kind: int, a: float, b: float, c: float) -> trimesh.Trimesh:
    if kind == 0:
        return P.box(a, b, c)
    if kind == 1:
        return P.cylinder(max(a / 2, 0.3), c, axis="xyz"[int(b) % 3])
    return trimesh.creation.icosphere(subdivisions=2, radius=max(a / 2, 0.5))


@settings(
    max_examples=12, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(
    parts=st.lists(
        st.tuples(
            st.integers(0, 2),
            st.floats(0.5, 40),
            st.floats(0.5, 40),
            st.floats(0.5, 40),
            st.tuples(st.floats(0, 40), st.floats(0, 40), st.floats(0, 30)),
        ),
        min_size=1,
        max_size=3,
    ),
    fil=st.sampled_from(["Generic PLA", "Generic ABS", "Mystery"]),
    layer=st.sampled_from([0.1, 0.2, 0.3, 0.5]),
)
def test_random_meshes_never_leave_the_allowed_set(run, parts, fil, layer):
    shapes = []
    for kind, a, b, c, at in parts:
        s = _shape(kind, a, b, c)
        s.apply_translation(at)
        shapes.append(s)
    mesh = shapes[0]
    for s in shapes[1:]:
        mesh = trimesh.boolean.union([mesh, s], engine="manifold")
    if not mesh.is_watertight or mesh.volume <= 1e-3 or len(mesh.faces) < 4:
        return
    rep = run(mesh, setup=P.setup(fil), lim=P.limits(layer_height_mm=layer))
    _assert_closed_set(rep)


def test_two_runs_give_the_same_report(run):
    part = P.union(P.t_part(), P.box(60, 30, 0.8))  # has thin-wall sampling in play
    a = run(part)
    b = run(part)
    assert a.model_dump() == b.model_dump()


def test_summary_is_short_turkish_and_has_the_essentials(run):
    rep = run(P.t_part(), orientation=P.modelled())
    text = summarize(rep)
    assert len(text) <= 900
    assert text.startswith("Hüküm: AYAR GEREKLİ")
    assert "enable_support" in text and "Yön:" in text
    assert "Öneri: Yönü değiştir" in text
    assert verdict(rep) == "AYAR GEREKLİ"


def test_summary_of_a_clean_part_lists_no_findings(run):
    text = summarize(run(P.box(30, 30, 10), orientation=P.modelled()))
    assert text.startswith("Hüküm: UYGUN") and "[ENGEL]" not in text and "- [" not in text


def test_summary_stays_under_900_chars_with_many_findings(run):
    # thin walls + overhang + tall + big flat base + bad layer height all at once
    part = P.union(
        P.difference(P.box(150, 100, 20), P.box(149.2, 99.2, 20, at=(0.4, 0.4, 0.4))),
        P.box(5, 5, 80, at=(10, 10, 20)),
        P.box(40, 20, 3, at=(60, 40, 60)),
    )
    rep = run(
        part, setup=P.setup("ABS"), lim=P.limits(layer_height_mm=0.5), orientation=P.modelled()
    )
    assert len(rep.findings) >= 4
    text = summarize(rep)
    assert len(text) <= 900
    assert text.startswith("Hüküm: BASILAMAZ") and "[ENGEL]" in text


def test_summary_of_an_open_mesh(tmp_path):
    m = P.box(20, 20, 20)
    m.update_faces([i for i in range(len(m.faces)) if i not in (3, 4)])
    rep = analyze(P.save(m, tmp_path, "o"), P.setup(), P.limits())
    text = summarize(rep)
    assert "BASILAMAZ" in text and "su geçirmez değil" in text and len(text) <= 900


def test_every_finding_cites_its_threshold_source(run):
    rep = run(P.union(P.t_part(), P.box(5, 5, 80, at=(60, 0, 0))), orientation=P.modelled())
    assert rep.findings
    for f in rep.findings:
        assert f.method
        if f.kind in (FindingKind.THIN_WALL, FindingKind.OVERHANG, FindingKind.STABILITY):
            assert "araştırma 05" in f.method or "kalibrasyon" in f.method


# ------------------------------------------------------------------ heat-map data


def test_overhang_heat_data_is_compact_and_consistent(tmp_path):
    import base64
    import zlib

    import numpy as np

    path = P.save(P.t_part(), tmp_path, "t")
    cal = P.calibration()
    d = overhang_faces(path, P.modelled(), cal)
    angles = np.frombuffer(zlib.decompress(base64.b64decode(d["angles_u8_zlib_b64"])), np.uint8)
    assert len(angles) == d["face_count"] == len(trimesh.load(path).faces)
    assert d["flagged_area_mm2"] == pytest.approx(600, rel=0.03)
    deg = angles * d["angle_scale_deg"]
    flagged = np.array(d["flagged"])
    assert len(flagged) == d["flagged_count"] > 0
    assert np.all(deg[flagged] > 44.9) and np.allclose(deg[flagged], 90, atol=0.4)  # flat ceilings
    assert len(d["angles_u8_zlib_b64"]) < 2000  # a handful of bytes for a dozen faces
    flipped = overhang_faces(path, P.at_rpy((180, 0, 0)), cal)
    assert flipped["flagged_count"] == 0


def test_thin_wall_heat_data(tmp_path):
    part = P.difference(P.box(30, 30, 20), P.box(29.2, 29.2, 20, at=(0.4, 0.4, 0.4)))
    d = thin_wall_regions(P.save(part, tmp_path, "w"), P.limits())
    assert d["blocking_below_mm"] == pytest.approx(0.45) and d["warning_below_mm"] == pytest.approx(
        0.9
    )
    assert d["regions"] and d["regions"][0]["thickness_mm"] == pytest.approx(0.4, abs=0.05)
    assert d["points"] and len(d["points"]) <= 1500
    assert all(abs(p[3] - 0.4) < 0.06 for p in d["points"])


def test_severity_ordering_in_report(run):
    rep = run(P.box(5, 5, 80), setup=P.setup("ABS"), lim=P.limits(layer_height_mm=0.5))
    order = [f.severity for f in rep.findings]
    rank = {Severity.BLOCKING: 0, Severity.NEEDS_SETTING: 1, Severity.WARNING: 2, Severity.INFO: 3}
    assert [rank[s] for s in order] == sorted(rank[s] for s in order)
    assert rep.blocking and rep.blocking[0].kind is FindingKind.LAYER_HEIGHT

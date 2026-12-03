"""Orientation candidates, ranking and the intent terms."""

from __future__ import annotations

import pytest

from cadai_core.brief import PrintIntent
from cadai_core.printing import SuggestionKind

from . import _parts as P


def _l_bracket():
    return P.union(P.box(40, 20, 5), P.box(5, 20, 30))


def _by_label(rep, start):
    return next(o for o in rep.orientations if o.label.startswith(start))


def test_modelled_orientation_is_always_listed_and_labelled(run):
    for part in (_l_bracket(), P.t_part(), P.cylinder(10, 60), P.box(30, 30, 30)):
        rep = run(part)
        assert any(o.label.startswith("modellendiği gibi") for o in rep.orientations)
        assert len(rep.orientations) <= 6
        scores = [o.score for o in rep.orientations]
        assert scores == sorted(scores)  # best first
        assert rep.chosen.score == scores[0]
        assert all(o.reason for o in rep.orientations)


def test_l_bracket_best_orientation_needs_no_support(run):
    rep = run(_l_bracket())
    assert rep.chosen.support_volume_mm3 == 0
    assert rep.chosen.overhang_area_mm2 == 0
    mod = _by_label(rep, "modellendiği gibi")
    assert mod.support_volume_mm3 == 0  # support-free as drawn: not punished for support
    assert mod.score < 0.3
    # upside down the foot overhangs: a worse, supported candidate exists in the list
    assert max(o.support_volume_mm3 for o in rep.orientations) > 0


def test_t_part_flipped_needs_no_support_and_the_suggestion_finds_it(run):
    rep = run(P.t_part(), orientation=P.modelled())
    assert rep.chosen.support_volume_mm3 > 10_000  # as modelled: two blocks under the bar
    sug = next(s for s in rep.suggestions if s.kind is SuggestionKind.ORIENTATION)
    assert "destek hacmi 18,0 cm³ → 0" in sug.effect
    # the suggested rotation really is support free: analyse it
    better = run(P.t_part(), orientation=P.at_rpy(sug.change["rpy_deg"]))
    assert better.chosen.support_volume_mm3 == 0
    assert better.chosen.overhang_area_mm2 == 0
    flipped = _by_label(rep, "+Z yüzü")  # bar flat on the bed, stem up
    # +180 and -180 degrees are the same flip; the sign of zero differs between platforms
    assert flipped.support_volume_mm3 == 0 and abs(flipped.rpy_deg[0]) == pytest.approx(180)
    assert sug.id in next(f for f in rep.findings if f.kind.value == "overhang").suggestion_ids


def test_auto_choice_for_t_part_is_supportless_and_suggested_over_modelled(run):
    rep = run(P.t_part())
    assert rep.chosen.support_volume_mm3 == 0
    assert not rep.chosen.label.startswith("modellendiği")
    assert any(s.kind is SuggestionKind.ORIENTATION for s in rep.suggestions)
    assert rep.findings == () or all(f.kind.value != "overhang" for f in rep.findings)


def test_cylinder_stands_rather_than_rolls(run):
    rep = run(P.cylinder(10, 60))  # axis along Z
    assert rep.chosen.label.startswith("modellendiği")
    assert rep.chosen.bed_contact_mm2 == pytest.approx(314.0, rel=0.02)
    lying = [o for o in rep.orientations if o.height_mm < 25]
    assert lying, "a horizontal candidate must be reported"
    assert all(o.score > rep.chosen.score for o in lying)
    assert all(o.bed_contact_mm2 < 0.5 * 314 for o in lying)  # one or two facets, not a face
    # and the horizontal cylinder drawn along X is turned upright by the ranking
    flat = run(P.cylinder(10, 60, axis="x"))
    assert flat.chosen.height_mm == pytest.approx(60, abs=0.5)


def test_load_axis_moves_the_ranking(run):
    cube = P.box(30, 30, 30)
    plain = run(cube)
    assert plain.chosen.rpy_deg == (0.0, 0.0, 0.0)  # all faces tie: the model as drawn wins
    loaded = run(cube, intent=PrintIntent(purpose="kol", load="Z ekseninde çekme"))
    assert loaded.chosen.rpy_deg != (0.0, 0.0, 0.0)
    assert "yüke paralel" in loaded.chosen.reason
    mod = _by_label(loaded, "modellendiği gibi")
    assert mod.score == pytest.approx(plain.chosen.score + 0.30, abs=1e-3)  # weights['load']
    assert mod.score > loaded.chosen.score


def test_unreadable_load_text_is_said_not_scored(run):
    cube = P.box(30, 30, 30)
    rep = run(cube, intent=PrintIntent(purpose="x", load="hafif bir yük taşır"))
    assert "okunamadı" in rep.chosen.reason
    assert rep.chosen.rpy_deg == (0.0, 0.0, 0.0)


def test_horizontal_load_prefers_standing_the_load_in_the_layer_plane(run):
    rep = run(
        P.box(20, 20, 60),
        intent=PrintIntent(purpose="x", load="yatay yük"),
        orientation=P.modelled(),
    )
    assert rep.chosen.score < 0.5  # modelled: horizontal axes X, Y stay horizontal: no penalty


def test_appearance_penalises_supported_candidates_more(run):
    part = P.t_part()
    plain = run(part)
    shown = run(part, intent=PrintIntent(purpose="vitrin", appearance_matters=True))
    up = (_by_label(plain, "modellendiği gibi"), _by_label(shown, "modellendiği gibi"))
    flipped = (_by_label(plain, "+Z yüzü"), _by_label(shown, "+Z yüzü"))
    delta_up = up[1].score - up[0].score
    delta_flat = flipped[1].score - flipped[0].score
    assert delta_up > 0.01  # scars on the overhang
    assert delta_up > delta_flat + 0.01  # more than the support-free candidate


def test_orientation_notes_are_shown_but_do_not_change_scores(run):
    part = P.t_part()
    a = run(part)
    b = run(part, intent=PrintIntent(purpose="x", orientation_notes="üst yüz düz kalsın"))
    assert [o.score for o in a.orientations] == [o.score for o in b.orientations]
    assert "üst yüz düz kalsın" in b.chosen.reason and "düz kalsın" not in a.chosen.reason


def test_reasons_name_the_difference_to_the_best(run):
    rep = run(P.t_part())
    worse = next(
        o for o in rep.orientations if o is not rep.orientations[0] and o.support_volume_mm3 > 0
    )
    assert "puan geride" in worse.reason and "destek hacmi" in worse.reason


def test_given_orientation_is_kept_and_listed(run):
    rep = run(P.t_part(), orientation=P.at_rpy((180, 0, 0)))
    assert rep.chosen.rpy_deg == (180.0, 0.0, 0.0)
    assert rep.chosen in rep.orientations
    assert rep.chosen.support_volume_mm3 == 0

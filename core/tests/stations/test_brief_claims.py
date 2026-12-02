"""The summary must not promise what nothing measures, and "user" must be the user's word.

Covers the coverage line of the approval card, the feature-word consistency gate, the minimum
verifiability gate and the ``source: "user"`` claim check, against hand-made cases and the
genuine briefs and recipes of the line evaluation (``tests/fixtures/real_parts``).
"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from cadai_core.brief import DesignBrief
from cadai_core.contracts import CheckStatus, StationId, StationStatus
from cadai_core.stations import _text as T
from cadai_core.stations._feature_words import FEATURE_KINDS, _mentions, missing_features
from cadai_core.stations._user_claims import numbers_in, said
from cadai_core.stations.analysis import MAX_QUESTIONS, demote_unverified_claims
from tests.stations._x_fixtures import Rig, derived, edit, plate

REAL = Path(__file__).resolve().parents[1] / "fixtures" / "real_parts"
KINDS = {k.key: k for k in FEATURE_KINDS}


def real_pairs() -> list[tuple[str, DesignBrief, str]]:
    out = []
    for part in sorted(REAL.iterdir()):
        text = (part / "input.md").read_text("utf-8")
        for f in sorted(part.glob("brief*.json")):
            out.append(
                (f"{part.name}/{f.name}", DesignBrief.model_validate_json(f.read_text()), text)
            )
    return out


PAIRS = real_pairs()
IDS = [p[0] for p in PAIRS]


# =========================================================================== feature words


@pytest.mark.parametrize(
    "kind,text",
    [
        ("hole", "40x20x5 mm plaka, boydan boya delikli."),
        ("hole", "Plakada iki delik açılacak"),
        ("hole", "M3 havşalı vida"),
        ("hole", "a plate with two holes"),
        ("hole", "Delik çapı 4,5 mm"),
        ("slot", "üst yüzde üç havalandırma yuvası"),
        ("slot", "an oblong slot and a pocket"),
        ("slot", "yanlarda kanallar var"),
        ("slot", "altta bir cep bulunur"),
        ("thread", "M4 vida dişi"),
        ("thread", "a threaded rod"),
        ("hollow", "içi boş kutu"),
        ("hollow", "a hollow shell"),
        ("hollow", "ince kabuk"),
    ],
)
def test_a_feature_word_is_found_in_its_inflected_forms(kind: str, text: str) -> None:
    assert _mentions(KINDS[kind], text)


@pytest.mark.parametrize(
    "kind,text",
    [
        ("hole", "Deliksiz düz plaka"),
        ("hole", "Parçada delik yok."),
        ("hole", "Hiç delik içermez"),
        ("hole", "no holes, solid block"),
        ("hole", "without holes"),
        ("slot", "cep telefonu standı"),
        ("thread", "dış çap 30 mm"),  # "dış" is not "diş"
        ("hole", "40x20x5 mm dolu blok"),
        ("hollow", "dolu katı gövde"),
    ],
)
def test_a_negated_or_unrelated_word_is_not_a_feature_claim(kind: str, text: str) -> None:
    assert not _mentions(KINDS[kind], text)


def test_the_word_list_is_data_with_a_satisfier_for_every_kind() -> None:
    assert {k.key for k in FEATURE_KINDS} == {"hole", "slot", "thread", "hollow"}
    for k in FEATURE_KINDS:
        assert k.satisfied_by and k.tr_plural and k.tr_missing


@pytest.mark.parametrize("name,brief,text", PAIRS, ids=IDS)
def test_the_real_briefs_of_the_line_evaluation_raise_no_false_alarm(
    name: str, brief: DesignBrief, text: str
) -> None:
    assert missing_features(brief, [text]) == []


def test_the_real_check_is_not_vacuous() -> None:
    """Most real summaries do name features; with their expectations stripped each is caught."""
    caught = 0
    for _name, brief, text in PAIRS:
        ex = brief.expectations
        bare = brief.model_copy(
            update={
                "expectations": ex.model_copy(
                    update={
                        "holes": (), "slots": (), "solid_points": (), "void_points": (),
                        "sections": (), "walls": (), "min_wall_mm": None,
                    }
                )
            }
        )  # fmt: skip
        caught += bool(missing_features(bare, [text]))
    assert caught >= len(PAIRS) - 2


def test_the_summary_that_names_holes_with_no_hole_expectation_is_missing_them() -> None:
    brief = DesignBrief.model_validate(
        edit(
            plate(),
            **{"expectations.holes": [], "expectations.void_points": []},
        )
    )
    (m,) = missing_features(brief)
    assert m.kind.key == "hole" and "delikli" in m.quote


def test_an_empty_probe_point_in_the_hole_satisfies_the_hole_word() -> None:
    brief = DesignBrief.model_validate(edit(plate(), **{"expectations.holes": []}))
    assert missing_features(brief) == []  # void_points still probe the holes


# =========================================================================== numbers


@pytest.mark.parametrize(
    "text,value",
    [
        ("Ø4,5 delik", 4.5),
        ("4.5 mm", 4.5),
        ("4,50mm", 4.5),
        ("0,45 cm", 4.5),
        ("40x20x5 plaka", 20.0),
        ("X −30 … 30", 30.0),
        ("iki delik", 2.0),
        ("four holes", 4.0),
        ("M3 vida", 3.0),
        ("R1.8 köşe", 1.8),
    ],
)
def test_a_number_is_found_however_it_is_written(text: str, value: float) -> None:
    assert said(value, numbers_in([text]))
    assert said(-value, numbers_in([text]))  # a position's sign does not matter


@pytest.mark.parametrize("text,value", [("4,5 mm", 4.6), ("27.8 mm", 55.6), ("bir parça", 1.0)])
def test_a_different_or_computed_number_is_not_the_users_word(text: str, value: float) -> None:
    assert not said(value, numbers_in([text]))


# =========================================================================== demotion


def _brief(**changes) -> DesignBrief:
    return DesignBrief.model_validate(edit(plate(), **changes))


def test_a_user_value_the_user_never_wrote_is_asked_like_an_estimate() -> None:
    brief = _brief()
    out, marked = demote_unverified_claims(brief, ["40x20x5 plaka"], {})
    assert marked == {"holes.h1.diameter"}  # h2 has the same 4.5: one question per value
    assert out.unconfirmed() == ("holes.h1.diameter",)
    assert brief.unconfirmed() == ()


def test_a_value_the_user_wrote_in_any_format_is_left_alone() -> None:
    _out, marked = demote_unverified_claims(_brief(), ["40x20x5 mm, delikler Ø4,5"], {})
    assert not marked and _out == _brief()


def test_a_value_in_a_reply_counts_as_the_users_word() -> None:
    _out, marked = demote_unverified_claims(_brief(), ["40x20x5"], {"x": "Evet, 4,5 mm"})
    assert not marked


def test_a_value_already_answered_is_never_asked_again() -> None:
    _out, marked = demote_unverified_claims(
        _brief(), ["40x20x5"], {"brief.confirm.holes.h2.diameter": "Evet"}
    )
    assert not marked


def test_derived_and_standard_values_are_never_asked() -> None:
    _out, marked = demote_unverified_claims(DesignBrief.model_validate(derived(plate())), [], {})
    assert not marked


def test_an_image_input_has_no_written_dimensions_so_every_user_value_is_asked() -> None:
    _out, marked = demote_unverified_claims(_brief(), [], {})
    assert {"size.x", "size.y", "size.z", "holes.h1.diameter"} == set(marked)


@pytest.mark.parametrize("name,brief,text", PAIRS, ids=IDS)
def test_the_cost_of_the_user_claim_rule_on_real_briefs_stays_small(
    name: str, brief: DesignBrief, text: str
) -> None:
    _out, marked = demote_unverified_claims(brief, [text], {})
    assert len(marked) <= 2 * MAX_QUESTIONS  # at most two rounds of questions, ever


def test_the_mean_cost_on_real_briefs_is_a_couple_of_questions() -> None:
    sizes = [len(demote_unverified_claims(b, [t], {})[1]) for _n, b, t in PAIRS]
    assert sum(sizes) / len(sizes) < 3


# =========================================================================== the card


def test_the_card_says_what_will_be_measured_and_what_will_not() -> None:
    text = T.brief_text(DesignBrief.model_validate(plate()), markdown=False)
    assert "Bu model şunlara karşı ölçülecek: dış ölçüler (3), hacim (var)" in text
    assert "delikler (2)" in text and "nokta kontrolleri (1 dolu / 2 boş)" in text
    assert "Listelenmeyen özellikler ÖLÇÜLMEYECEK." in text
    assert "Tam liste: hayır" in text and "UYARI" not in text


def test_a_brief_with_only_outer_dimensions_gets_a_loud_warning_on_the_card() -> None:
    bare = DesignBrief.model_validate(
        edit(
            plate(),
            **{
                "expectations.holes": [],
                "expectations.void_points": [],
                "expectations.solid_points": [],
                "expectations.volume_mm3": None,
            },
        )
    )
    text = T.brief_text(bare, markdown=False)
    assert "hacim (YOK)" in text
    assert "UYARI: Yalnızca dış ölçüler denetlenecek; iç şekil doğrulanmayacak." in text


def test_the_exhaustive_flag_is_visible_on_the_card() -> None:
    brief = DesignBrief.model_validate(edit(plate(), **{"expectations.features_exhaustive": True}))
    assert "Tam liste: evet" in T.approval_text(brief)


def test_the_coverage_stays_on_the_card_when_the_card_is_shortened() -> None:
    many = DesignBrief.model_validate(plate(holes=5))
    text = T.approval_text(many)
    assert len(text) <= T.APPROVAL_LIMIT and "Bu model şunlara karşı ölçülecek" in text


# =========================================================================== the gate


def _stripped() -> dict:
    b = copy.deepcopy(plate())
    b["expectations"].update(holes=[], solid_points=[], void_points=[], volume_mm3=None)
    return b


def test_the_review_probe_now_stops_at_the_analysis_gate(store, clock) -> None:
    rig = Rig(store, clock)
    rig.text()
    rig.advance()
    rig.submit_and_advance(_stripped())
    assert rig.status() is StationStatus.FAILED
    checks = rig.checks()
    for cid in ("brief.consistent.features_missing", "brief.consistent.verifiable"):
        c = checks[cid]
        assert c.status is CheckStatus.FAILED and c.required
        assert c.fix_station is StationId.ANALYSIS and c.waivable is False
    assert (
        "deliklerden söz ediyor ama denetlenecek delik"
        in checks["brief.consistent.features_missing"].message
    )
    assert not rig.questions()  # no approval card for a brief that promises what nothing checks


def test_an_honest_summary_for_the_same_part_reaches_the_approval_card(store, clock) -> None:
    rig = Rig(store, clock)
    rig.text()
    rig.advance()
    rig.submit_and_advance(plate())
    (q,) = rig.questions()
    assert q.id.startswith("brief.approve.") and "Bu model şunlara karşı ölçülecek" in q.text


def test_a_solid_block_needs_only_its_volume(store, clock) -> None:
    rig = Rig(store, clock)
    rig.text("40x20x5 mm dolu blok")
    rig.advance()
    block = edit(
        plate(holes=0),
        summary="40x20x5 mm dolu blok.",
        **{"expectations.volume_mm3": 4000.0},
    )
    rig.submit_and_advance(block)
    assert rig.status() is StationStatus.WAITING_USER


def test_a_solid_block_with_no_volume_and_no_point_cannot_pass(store, clock) -> None:
    rig = Rig(store, clock)
    rig.text("40x20x5 mm dolu blok")
    rig.advance()
    block = edit(
        plate(holes=0),
        summary="40x20x5 mm dolu blok.",
        **{"expectations.volume_mm3": None, "expectations.solid_points": []},
    )
    rig.submit_and_advance(block)
    assert rig.checks()["brief.consistent.verifiable"].status is CheckStatus.FAILED


def test_a_user_value_not_in_the_users_text_is_asked_once_and_then_stands(store, clock) -> None:
    rig = Rig(store, clock)
    rig.text("40x20x5 mm plaka, iki delikli")  # no hole diameter written
    rig.advance()
    rig.submit_and_advance(plate())
    (q,) = rig.questions()
    assert q.id == "brief.confirm.holes.h1.diameter"
    assert q.text.startswith("Bu değer sizin yazdığınız metinde bulunamadı: Delik h1 çapı 4,5 mm")
    rig.answer({q.id: "Evet, 4,5 mm"})
    (q2,) = rig.questions()
    assert q2.id.startswith("brief.approve.")  # h2's 4.5 was not asked again


def test_a_photo_only_run_asks_for_the_dimensions_the_ai_calls_user(store, clock) -> None:
    rig = Rig(store, clock)
    rig.image()
    rig.advance()
    rig.submit_and_advance(plate())
    ids = {q.id for q in rig.questions()}
    assert "brief.confirm.size.x" in ids and len(ids) <= MAX_QUESTIONS


# =========================================================================== visual: unlisted


def test_holes_the_summary_did_not_count_make_the_general_visual_item_mandatory() -> None:
    from cadai_core.stations.visual import OTHER_FEATURES_ID, build_checklist

    brief = DesignBrief.model_validate(plate())
    assert OTHER_FEATURES_ID not in {i.id for i in build_checklist(brief)}
    items = {i.id: i for i in build_checklist(brief, unlisted=2)}
    item = items[OTHER_FEATURES_ID]
    assert item.required and "2 özellik" in item.tr and "features_exhaustive is false" in item.en


def _numeric_gate(*checks: tuple[str, CheckStatus]):
    from types import SimpleNamespace

    from cadai_core.contracts import Check

    gate = SimpleNamespace(
        checks=tuple(
            Check(id=i, label=i, status=st, message=None if st is CheckStatus.PASSED else "x")
            for i, st in checks
        )
    )
    latest = SimpleNamespace(gate=gate)
    run = SimpleNamespace(station=lambda _sid: SimpleNamespace(latest=latest))
    return SimpleNamespace(run=run)


def test_only_features_the_numbers_really_measured_may_drop_out_after_two_unseen() -> None:
    from cadai_core.stations.visual import ChecklistItem, VisualVerifyStation

    holes = ChecklistItem("hole_count", "n", "n", ("h1", "h2"))
    cavity = ChecklistItem("cavity", "c", "c", ("cavity",))
    shape = ChecklistItem("shape", "s", "s")
    P, N = CheckStatus.PASSED, CheckStatus.NOT_CHECKED
    ctx = _numeric_gate(
        ("hole.h1.diameter", P), ("hole.h2.position", P), ("points.void", N), ("volume", P)
    )
    got = VisualVerifyStation._measured_items(ctx, (holes, cavity, shape))
    assert got == {"hole_count"}  # the cavity's point check was not run; nothing general counts
    half = _numeric_gate(("hole.h1.diameter", P), ("hole.h2.diameter", N))
    assert VisualVerifyStation._measured_items(half, (holes,)) == frozenset()

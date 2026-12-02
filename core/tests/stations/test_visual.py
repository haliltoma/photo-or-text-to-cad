"""VISUAL_VERIFY station: checklist, renders, verdict checks, the two-round rule."""

from __future__ import annotations

import json
import struct

import pytest

from cadai_core.brief import DesignBrief, Hole, Source
from cadai_core.contracts import ArtifactKind, CheckStatus, RunStatus, StationId, StationStatus
from cadai_core.line.engine import InvalidOperation
from cadai_core.stations.visual import RENDER_ID_RE, build_checklist, parse_verdict

from ._y_support import GOLDEN, Rig

S = StationId
V = S.VISUAL_VERIFY


def at_visual(rig: Rig) -> None:
    """Build and verify the golden part, up to the visual station's work request."""
    rig.submit_source(GOLDEN)
    rig.advance()
    assert rig.status(V) == "waiting_agent", rig.run.halted_at


def judge(rig: Rig, **kw) -> None:
    rig.submit_verdict(**kw)
    rig.advance()


# --------------------------------------------------------------------------- checklist


def test_the_checklist_is_derived_from_the_brief(brief: DesignBrief) -> None:
    items = {c.id: c for c in build_checklist(brief)}
    # the probe points of the golden brief sit inside its holes: no cavity item
    assert list(items) == ["shape", "proportions", "placement", "hole_count", "holes_neg_z"]
    assert items["shape"].en == "overall shape: L braket"
    assert items["hole_count"].en == "hole count: 2"
    assert items["hole_count"].tr == "Delik sayısı: 2"
    assert (
        "40 x 30 x 40" in items["proportions"].en
        and "40,00 x 30,00 x 40,00" in items["proportions"].tr
    )
    assert items["placement"].en.startswith("placement: axis directions")
    assert "base on Z=0" in items["placement"].en and "Z=0" in items["placement"].tr
    assert items["holes_neg_z"].en == "2 hole(s) drilled along -Z"
    # a void point away from every hole is a cavity only if the model encloses it: see
    # test_visual_cavity.py (the open space of this very L bracket is not one)


def test_holes_are_grouped_by_direction_and_the_photo_item_is_added(brief: DesignBrief) -> None:
    from cadai_core.brief import Dim

    def hole(i: str, axis: tuple[float, float, float]) -> Hole:
        return Hole(id=i, diameter=Dim(value=4, source=Source.USER), position=(1, 2, 3), axis=axis)

    ex = brief.expectations.model_copy(
        update={
            "holes": (
                hole("a", (0, 0, -1)),
                hole("b", (0, 0, -1)),
                hole("c", (1, 0, 0)),
                hole("d", (0.5, 0.5, 0.7)),
            ),
            "void_points": (),
            "walls": (),
        }
    )
    items = {
        c.id: c
        for c in build_checklist(brief.model_copy(update={"expectations": ex}), with_photo=True)
    }
    assert items["hole_count"].en == "hole count: 4"
    assert "2 hole(s) drilled along -Z" == items["holes_neg_z"].en
    assert "1 hole(s) drilled along +X" == items["holes_pos_x"].en
    assert "oblique" in items["holes_oblique"].en
    assert "cavity" not in items and "input_photo" in items
    assert items["input_photo"].tr == "Girdi fotoğrafıyla genel benzerlik"


def test_a_brief_without_holes_or_cavities_has_a_short_list(brief: DesignBrief) -> None:
    ex = brief.expectations.model_copy(update={"holes": (), "void_points": (), "walls": ()})
    plain = brief.model_copy(update={"expectations": ex, "summary": "40x30x40 mm L braket."})
    assert [c.id for c in build_checklist(plain)] == ["shape", "proportions", "placement"]
    # a summary that names holes the brief does not list is not "plain": the general item asks
    wordy = brief.model_copy(update={"expectations": ex})
    assert "hole" in brief.summary or "delik" in brief.summary
    assert [c.id for c in build_checklist(wordy)][-1] == "other_features"


# --------------------------------------------------------------------------- the request


def test_each_attempt_renders_and_asks_for_a_verdict_on_that_render(rig: Rig) -> None:
    at_visual(rig)
    latest = rig.latest(V)
    work = latest.work[0]
    assert work.id == "visual_verdict" and work.kind.value == "visual_verdict"
    renders = rig.artifacts(ArtifactKind.RENDER, V)
    # the golden brief's void points sit in holes: no cavity, so no section sheet
    assert [r.meta["sheet"] for r in renders] == ["overview"]
    rid = renders[0].meta["render_id"]
    assert RENDER_ID_RE.fullmatch(rid)
    text = work.instructions
    assert len(text) <= 1200
    assert rid in text and rig.rid in text
    assert all(r.id in text for r in renders)
    assert "topic:'visual_verdict'" in text and "action:'view'" in text
    ck = [
        a for a in rig.artifacts(ArtifactKind.REPORT, V) if a.meta.get("role") == "visual_checklist"
    ]
    assert len(ck) == 1 and ck[0].id in text  # the full checklist is an artifact the request names
    body = rig.read(ck[0])
    for item in build_checklist(rig.brief):
        assert item.id in text  # every id in the (short) request
        assert f"## {item.id}" in body and item.en in body  # the whole line in the checklist
    assert "ok:false" in text  # the honesty rule is in the request itself


def test_the_overview_sheet_fits_one_full_image(rig: Rig) -> None:
    at_visual(rig)
    for art in rig.artifacts(ArtifactKind.RENDER, V):
        path = rig.store.artifact_path(rig.rid, art)
        head = path.read_bytes()[:24]
        assert head[:8] == b"\x89PNG\r\n\x1a\n"
        w, h = struct.unpack(">II", head[16:24])
        assert max(w, h) <= 1092 and max(w, h) >= 900
        assert (art.meta["width"], art.meta["height"]) == (w, h)


def test_no_section_sheet_without_cavities(store, clock, backend, brief) -> None:
    ex = brief.expectations.model_copy(update={"void_points": (), "walls": ()})
    plain = brief.model_copy(update={"expectations": ex})
    rig = Rig(store, clock, backend)
    rig.start(plain)
    at_visual(rig)
    assert [r.meta["sheet"] for r in rig.artifacts(ArtifactKind.RENDER, V)] == ["overview"]


def test_input_photos_are_named_in_the_request_and_checked(store, clock, backend, brief) -> None:
    rig = Rig(store, clock, backend)
    photo = rig.add_image()
    rig.start(brief)
    at_visual(rig)
    text = rig.latest(V).work[0].instructions
    assert photo in text and "input_photo" in text
    judge(rig, skip=("input_photo",))
    assert rig.checks(V)["visual.items.input_photo"].status is CheckStatus.NOT_CHECKED
    assert rig.status(V) == "failed"


# --------------------------------------------------------------------------- verdicts


def test_a_complete_honest_verdict_passes(rig: Rig) -> None:
    at_visual(rig)
    judge(rig)
    assert rig.status(V) == "passed", rig.latest(V).gate
    checks = rig.checks(V)
    assert {"visual.verdict.valid", "visual.issues", "visual.matches"} <= set(checks)
    assert all(c.status is CheckStatus.PASSED for c in checks.values())
    assert "visual.items.shape" in checks and "visual.items.placement" in checks
    assert rig.status(StationId.DELIVER) == "passed"  # the rest of the line ran to the end
    assert rig.run.status is RunStatus.COMPLETED


def test_an_item_the_verdict_leaves_out_is_not_checked_and_blocks(rig: Rig) -> None:
    at_visual(rig)
    judge(rig, skip=("placement", "hole_count"))
    assert rig.status(V) == "failed"
    checks = rig.checks(V)
    for cid in ("visual.items.placement", "visual.items.hole_count"):
        c = checks[cid]
        assert c.status is CheckStatus.NOT_CHECKED and c.required and not c.waivable
        assert "kontrol etmedi" in c.message and c.fix_station is V
    assert checks["visual.items.shape"].status is CheckStatus.PASSED
    assert {c.id for c in rig.latest(V).gate.blocking} == {
        "visual.items.placement",
        "visual.items.hole_count",
    }


def test_a_failed_item_carries_the_note_and_points_at_build(rig: Rig) -> None:
    at_visual(rig)
    judge(rig, bad={"hole_count": "3 delik görüyorum"})
    c = rig.checks(V)["visual.items.hole_count"]
    assert c.status is CheckStatus.FAILED and "3 delik görüyorum" in c.message
    assert c.fix_station is S.BUILD and not c.waivable
    assert rig.run.halted_at is V


def test_a_blocking_issue_fails_and_a_minor_one_is_only_a_warning(rig: Rig) -> None:
    at_visual(rig)
    judge(rig, issues=({"what": "kanat deliği yok", "where": "kanat", "severity": "blocking"},))
    c = rig.checks(V)["visual.issues"]
    assert c.status is CheckStatus.FAILED and "kanat deliği yok" in c.message
    assert c.fix_station is S.BUILD
    rig.submit_verdict(issues=({"what": "yüzey pürüzlü", "where": "üst", "severity": "minor"},))
    rig.engine.rerun_from(rig.rid, V)
    assert rig.status(V) == "passed"
    minor = rig.checks(V)["visual.minor"]
    assert minor.status is CheckStatus.FAILED and not minor.required
    assert "yüzey pürüzlü" in minor.message
    assert rig.checks(V)["visual.issues"].status is CheckStatus.PASSED


def test_matches_false_fails_the_gate(rig: Rig) -> None:
    at_visual(rig)
    judge(rig, matches=False)
    c = rig.checks(V)["visual.matches"]
    assert c.status is CheckStatus.FAILED and c.fix_station is S.BUILD
    assert rig.status(V) == "failed"


def test_a_verdict_for_an_older_render_is_not_evidence_and_asks_again(rig: Rig) -> None:
    at_visual(rig)
    current = rig.render_ids()[-1]
    stale = "rv_" + "0" * 10  # a well-formed id of some earlier render of an earlier model
    assert stale != current
    rig.submit_verdict(render_id=stale)
    run = rig.advance()
    assert run.status is RunStatus.WAITING_AGENT and rig.status(V) == "waiting_agent"
    work = rig.latest(V).work[0]
    assert stale in work.instructions and "older render" in work.instructions
    assert current in work.instructions
    # answering about the current render is accepted
    judge(rig)
    assert rig.status(V) == "passed"


def test_the_render_id_follows_the_model_not_the_attempt(rig: Rig) -> None:
    at_visual(rig)
    first = rig.render_ids()[-1]
    rig.advance()  # a second attempt of the same model renders again
    assert rig.render_ids()[-1] == first
    stl = rig.artifacts(ArtifactKind.STL, S.BUILD)[0]
    assert first == "rv_" + stl.sha256[:10]


def test_a_render_id_that_is_not_a_render_id_is_invalid(rig: Rig) -> None:
    at_visual(rig)
    judge(rig, render_id="a_0123456789abcdef01234567")
    c = rig.checks(V)["visual.verdict.valid"]
    assert c.status is CheckStatus.FAILED and "rv_" in c.message and c.fix_station is V
    assert list(rig.checks(V)) == ["visual.verdict.valid"]


@pytest.mark.parametrize(
    ("content", "needle"),
    [
        ("not json at all", "verdict"),
        ('{"render_id": "rv_0000000000", "matches": "yes", "items": []}', "matches"),
        ('{"render_id": "rv_0000000000", "matches": true, "items": [{"item": "shape"}]}', "items"),
        ('{"render_id": "x", "matches": true, "items": [], "extra": 1}', "extra"),
        (
            (
                '{"render_id": "x", "matches": true, "issues": '
                '[{"what": "w", "where": "", "severity": "huge"}]}'
            ),
            "severity",
        ),
    ],
)
def test_a_malformed_verdict_fails_valid_with_the_reason(
    rig: Rig, content: str, needle: str
) -> None:
    at_visual(rig)
    rig.engine.submit(rig.rid, V, "visual_verdict", content)
    rig.advance()
    c = rig.checks(V)["visual.verdict.valid"]
    assert c.status is CheckStatus.FAILED and needle in c.message and "guide" in c.fix_hint


def test_parse_verdict_tolerates_a_markdown_fence_and_nothing_else() -> None:
    body = json.dumps({"render_id": "rv_0123456789", "matches": True, "items": []})
    v, why = parse_verdict(f"```json\n{body}\n```")
    assert v is not None and why is None and v.matches is True
    assert parse_verdict(body + " trailing")[0] is None


# --------------------------------------------------------------------------- two rounds, then the user


def fail_twice(rig: Rig) -> None:
    at_visual(rig)
    judge(rig, bad={"shape": "yanlış"})
    assert rig.status(V) == "failed"
    # a verdict is spent once a gate was decided on it: the AI must hand in a new one
    rig.engine.rerun_from(rig.rid, V)
    assert rig.status(V) == "waiting_agent"
    judge(rig, bad={"shape": "yanlış"})  # a second failed attempt
    assert rig.status(V) == "failed"


def test_after_two_failures_the_user_is_asked_not_the_ai(rig: Rig) -> None:
    fail_twice(rig)
    run = rig.engine.rerun_from(rig.rid, V)
    assert run.status is RunStatus.WAITING_USER and rig.status(V) == "waiting_user"
    q = rig.latest(V).questions[0]
    assert q.id == "visual_review"
    assert q.text == (
        "Görsel doğrulama iki kez kaldı. Görsellere bakıp karar verin: "
        "Devam et (geçerli say) / Durdur"
    )
    assert q.options == ("Devam et (geçerli say)", "Durdur")
    assert not rig.latest(V).work  # not a request to the AI
    assert rig.artifacts(ArtifactKind.RENDER, V)  # the user can look at the renders


def test_continue_does_not_pass_it_only_makes_the_blocking_checks_waivable(rig: Rig) -> None:
    fail_twice(rig)
    rig.engine.rerun_from(rig.rid, V)
    run = rig.engine.answer(rig.rid, {"visual_review": "Devam et (geçerli say)"})
    assert run.status is RunStatus.HALTED and rig.status(V) == "failed"
    gate = rig.latest(V).gate
    assert not gate.passed
    blocking = gate.blocking
    assert [c.id for c in blocking] == ["visual.items.shape"] and all(c.waivable for c in blocking)
    # a human accepts it, with a reason: the only way past
    run = rig.engine.waive(rig.rid, V, ["visual.items.shape"], "Parça doğru, listeyi yanlış okudu")
    assert run.station(V).status is StationStatus.PASSED_WAIVED
    run = rig.advance()
    assert run.status is RunStatus.COMPLETED
    assert run.station(V).latest.waivers[0].reason.startswith("Parça doğru")


def test_continue_with_no_verdict_still_needs_one_from_the_ai(rig: Rig) -> None:
    fail_twice(rig)
    rig.engine.rerun_from(rig.rid, V)
    run = rig.engine.answer(rig.rid, {"visual_review": "Devam et (geçerli say)"})
    assert run.status is RunStatus.HALTED  # the standing bad verdict is judged, never skipped
    assert rig.checks(V)["visual.items.shape"].waivable


def test_stop_ends_the_visual_check_for_good(rig: Rig) -> None:
    fail_twice(rig)
    rig.engine.rerun_from(rig.rid, V)
    run = rig.engine.answer(rig.rid, {"visual_review": "Durdur"})
    assert run.status is RunStatus.HALTED and rig.status(V) == "failed"
    c = rig.checks(V)["visual.stopped"]
    assert c.status is CheckStatus.FAILED and not c.waivable and c.required
    with pytest.raises(InvalidOperation):
        rig.engine.waive(rig.rid, V, ["visual.stopped"], "olsun")
    assert rig.run.status is RunStatus.HALTED


def test_an_unknown_answer_asks_again(rig: Rig) -> None:
    fail_twice(rig)
    rig.engine.rerun_from(rig.rid, V)
    run = rig.engine.answer(rig.rid, {"visual_review": "belki"})
    assert run.status is RunStatus.WAITING_USER


def test_waiting_for_a_verdict_is_not_a_failure(rig: Rig) -> None:
    at_visual(rig)
    for _ in range(3):
        rig.advance()  # asks again each time, never counts as a failed round
    assert rig.status(V) == "waiting_agent"
    judge(rig, bad={"shape": "x"})
    assert rig.status(V) == "failed"  # first real failure, so the AI is still the one asked

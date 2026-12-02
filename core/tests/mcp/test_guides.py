"""The authoring guides: size, content, and a model-source example that really builds."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from cadai_core.backends.build123d_backend import Build123dBackend
from cadai_core.mcp.guides import GUIDE_TOPICS, read_guide
from cadai_core.stations.visual import RENDER_ID_RE, parse_verdict

MINE = ("model_source", "visual_verdict", "workflow")
LIMIT = 3000


@pytest.mark.parametrize("topic", GUIDE_TOPICS)
def test_every_existing_guide_fits_the_limit(topic: str) -> None:
    text = read_guide(topic)
    assert text is not None, f"the {topic} guide is missing"
    assert 500 < len(text) <= LIMIT, f"{topic}: {len(text)} characters"


@pytest.mark.parametrize("topic", MINE)
def test_the_guides_of_this_part_exist(topic: str) -> None:
    assert read_guide(topic) is not None


def test_unknown_topic_is_refused() -> None:
    with pytest.raises(ValueError):
        read_guide("poems")


def test_model_source_guide_states_the_contract_and_the_traps() -> None:
    text = read_guide("model_source") or ""
    for needle in (
        "PARAMS",
        "`result`",
        "millimetres",
        "Z is up",
        "No file writing",
        "Compute the numbers first",
        "Hole()",
        "path.wire()",
        "make_sphere",
        "insert",
        "filter_by",
        "rerun",
    ):
        assert needle in text, needle


def test_the_model_source_example_builds_with_the_real_backend(tmp_path: Path) -> None:
    text = read_guide("model_source") or ""
    blocks = re.findall(r"```python\n(.*?)```", text, re.DOTALL)
    assert len(blocks) == 1
    source = blocks[0]
    result = Build123dBackend().build(
        source, tmp_path / "out", params={"base": 40.0, "hole_d": 5.0}
    )
    assert result.ok, result.error
    m = result.measurements
    assert m is not None and m.solids == 1
    assert (m.bbox_max[0] - m.bbox_min[0], m.bbox_max[2] - m.bbox_min[2]) == pytest.approx(
        (40.0, 40.0), abs=0.01
    )
    assert sum(f.kind == "cylinder_hole" for f in result.features) == 2
    assert m.volume_mm3 == pytest.approx(
        40 * 30 * 3 + 3 * 30 * 37 - 2 * 3.14159265 * 6.25 * 3, rel=1e-3
    )


def test_visual_verdict_guide_example_is_a_valid_verdict_shape() -> None:
    text = read_guide("visual_verdict") or ""
    example = re.search(r"```json\n(.*?)```", text, re.DOTALL).group(1)  # type: ignore[union-attr]
    verdict, why = parse_verdict(example)
    assert verdict is not None, why
    assert RENDER_ID_RE.fullmatch(verdict.render_id)
    assert {i.item for i in verdict.items} == {"shape", "hole_count"}
    assert verdict.issues[0].severity == "blocking"
    for needle in ("NOT CHECKED", "ok: false", "render_id", "blocking", "minor", "Honesty rule"):
        assert needle in text, needle


def test_workflow_guide_covers_every_stop_and_the_human_only_rule() -> None:
    text = read_guide("workflow") or ""
    for needle in (
        "project create",
        "project new_run",
        "line add_input",
        "line advance",
        "line wait",
        "line answer",
        "line submit",
        "line rerun",
        "line retry",
        "waiting for the user",
        "waiting for YOUR work",
        "halted",
        "completed",
        "Only the USER can accept",
        "waivable",
        "line view",
        "line artifacts",
        "topic=brief",
        "topic=model_source",
        "topic=visual_verdict",
        "deliverables/",
    ):
        assert needle in text, needle


def test_workflow_guide_carries_the_lessons_of_the_first_real_run() -> None:
    text = read_guide("workflow") or ""
    assert "in FULL" in text and "do not summarize" in text
    assert "answer in the app" in text and "`line wait` then shows the progress" in text
    assert "no `advance` after it" in text and "waits for the user" in text
    assert "changes a value" in text and "resubmit" in text


def test_brief_guide_makes_guessed_positions_inferred_parameters() -> None:
    text = read_guide("brief") or ""
    assert "position_from" in text and "inferred" in text
    assert "did NOT give is an `inferred` parameter" in text


def test_workflow_guide_gives_the_add_input_forms_and_the_numeric_gate_rule() -> None:
    text = read_guide("workflow") or ""
    assert '{kind:"text",text:' in text and '{kind:"image"|"file",path:' in text
    assert "the SUMMARY, not the model" in text
    assert "line rerun station=analysis" in text and "design_brief" in text
    assert "(same request as before)" in text


def test_visual_verdict_guide_explains_unseen_and_the_view_references() -> None:
    text = read_guide("visual_verdict") or ""
    assert '"ok": "unseen"' in text and "NOT a failure" in text
    assert "visual_followup" in text and "`s1:bottom`" in text
    assert "Z=0" in text and "numerically" in text


def test_model_source_guide_says_what_the_export_cleans_and_what_it_does_not() -> None:
    text = read_guide("model_source") or ""
    assert "Zero-area triangles at sphere poles are removed automatically" in text
    assert "cuts through itself" in text and "zero thickness" in text


def test_the_new_brief_features_guide_is_a_topic() -> None:
    assert "brief_features" in GUIDE_TOPICS
    text = read_guide("brief_features")
    assert text is not None and len(text) <= LIMIT


# ----------------------------------------------------------- guide claims tied to behaviour


def _first_json(topic: str) -> dict:
    text = read_guide(topic) or ""
    return json.loads(re.search(r"```json\n(.*?)```", text, re.DOTALL).group(1))  # type: ignore[union-attr]


def test_the_brief_guide_example_passes_the_gates_the_guide_describes() -> None:
    """The example is the guide's promise of a brief the line accepts: valid, consistent, and
    every `user` number is in what that user would have written (here: its own summary)."""
    from cadai_core.brief import DesignBrief
    from cadai_core.stations._user_claims import numbers_in
    from cadai_core.stations.analysis import check_consistency, demote_unverified_claims

    raw = _first_json("brief")
    brief = DesignBrief.model_validate(raw)
    assert not [c for c in check_consistency(brief) if c.required]
    user_text = f"{brief.summary} 40x20x5"  # the user also wrote the box size
    _out, marked = demote_unverified_claims(brief, [user_text], {})
    assert not marked
    assert brief.expectations.features_exhaustive is True
    assert numbers_in([brief.summary])  # the summary is checkable text


def test_the_brief_guide_rule_about_outer_sizes_only_is_enforced() -> None:
    """The guide says a brief of outer sizes alone is stopped; so it is."""
    from cadai_core.brief import DesignBrief
    from cadai_core.stations.analysis import check_consistency

    raw = _first_json("brief")
    raw["summary"] = "40x20x5 mm dolu blok."
    ex = raw["expectations"]
    ex.update(holes=[], solid_points=[], void_points=[])
    ex.pop("volume_mm3")
    bad = {c.id for c in check_consistency(DesignBrief.model_validate(raw)) if c.required}
    assert bad == {"brief.consistent.verifiable"}
    ex["volume_mm3"] = 4000.0  # "a solid block too": its volume is enough
    assert not [c for c in check_consistency(DesignBrief.model_validate(raw)) if c.required]
    text = read_guide("brief") or ""
    assert "volume_mm3 (a solid block too)" in text and "gate stops" in text


def test_the_brief_features_guide_example_is_a_brief_the_gate_accepts() -> None:
    from cadai_core.brief import DesignBrief
    from cadai_core.stations.analysis import check_consistency

    text = read_guide("brief_features") or ""
    blocks = re.findall(r"\{\"schema_version\".*\}", text)
    assert blocks
    brief = DesignBrief.model_validate_json(blocks[-1])
    assert not [c for c in check_consistency(brief) if c.required]
    assert brief.expectations.features_exhaustive and brief.expectations.slots


def test_the_visual_verdict_guide_item_ids_are_the_ids_the_checklist_uses() -> None:
    """The guide's example answers `shape` and `hole_count`; the real checklist asks them."""
    from cadai_core.brief import DesignBrief
    from cadai_core.stations.visual import build_checklist

    brief = DesignBrief.model_validate(_first_json("brief"))
    ids = {i.id for i in build_checklist(brief)}
    verdict = _first_json("visual_verdict")
    assert {i["item"] for i in verdict["items"]} <= ids


def test_the_visual_verdict_guide_unseen_rule_matches_the_station() -> None:
    """"Unseen twice ... drops only if the numeric gate measured that feature": checked on the
    station's own evaluation, with and without a numeric measurement."""
    from cadai_core.stations.visual import ChecklistItem, Verdict, VisualVerifyStation

    text = read_guide("visual_verdict") or ""
    assert "only if the numeric gate measured" in text
    item = ChecklistItem("hole_count", "hole count: 2", "Delik sayısı: 2", ("h1", "h2"))
    verdict = Verdict(render_id="rv_0123456789", matches=True, items=(), issues=())
    ev = VisualVerifyStation._evaluate
    for measured, required in ((frozenset({"hole_count"}), False), (frozenset(), True)):
        checks = ev(verdict, (item,), True, frozenset({"hole_count"}), measured)
        got = next(c for c in checks if c.id == "visual.items.hole_count")
        assert got.required is required
        assert got.status.value in ("not_checked", "failed")

"""The authoring guides: size, content, and a model-source example that really builds."""

from __future__ import annotations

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
    if text is None:
        pytest.skip(f"{topic} guide is written by another part of the build")
    print(f"\n{topic}: {len(text)} characters")
    assert 500 < len(text) <= LIMIT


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

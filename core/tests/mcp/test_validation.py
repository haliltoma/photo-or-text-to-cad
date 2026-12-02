"""Argument validation: strict shapes, corrective errors with an example call."""

from __future__ import annotations

from typing import Any

import pytest

from cadai_core.mcp import tools
from cadai_core.mcp.errors import ToolError

RID = "r_0123456789abcdef01234567"
PID = "p_0123456789abcdef01234567"


def bad(tool: str, args: dict[str, Any]) -> str:
    with pytest.raises(ToolError) as info:
        tools.validate(tool, args)
    return str(info.value)


def test_valid_calls_pass_and_are_normalised() -> None:
    assert tools.validate("project", {"action": "create", "name": "  Bracket "}) == {
        "action": "create",
        "name": "Bracket",
    }
    assert tools.validate("line", {"action": "wait", "run_id": RID, "timeout_s": 5}) == {
        "action": "wait",
        "run_id": RID,
        "timeout_s": 5.0,
    }
    assert tools.validate("line", {"action": "answer", "run_id": RID, "answers": {"q": 2.5}})[
        "answers"
    ] == {"q": "2.5"}
    assert tools.validate("line", {"action": "retry", "run_id": RID, "station": None}) == {
        "action": "retry",
        "run_id": RID,
    }


@pytest.mark.parametrize(
    ("tool", "args", "needle"),
    [
        ("project", {"action": "create"}, "project.create needs 'name'"),
        ("project", {"action": "get"}, "project.get needs 'project_id'"),
        ("project", {"action": "new_run"}, "project.new_run needs 'project_id'"),
        ("line", {"action": "rerun", "run_id": RID}, "line.rerun needs 'station'"),
        ("line", {"action": "answer", "run_id": RID}, "line.answer needs 'answers'"),
        ("line", {"action": "add_input", "run_id": RID}, "line.add_input needs 'input'"),
        ("line", {"action": "status"}, "'run_id' is required"),
    ],
)
def test_missing_argument_says_what_is_missing_and_gives_an_example(
    tool: str, args: dict[str, Any], needle: str
) -> None:
    message = bad(tool, args)
    assert (
        needle in message and "Example: {" in message and f'"action": "{args["action"]}"' in message
    )


def test_unknown_action_lists_valid_ones() -> None:
    message = bad("line", {"action": "explode", "run_id": RID})
    assert (
        "must be one of: status, add_input, advance, retry, rerun, answer, submit, cancel, wait"
        in message
    )
    assert "Example:" in message
    assert "must be one of: list, create, get, new_run" in bad("project", {})


def test_arguments_of_another_action_are_refused() -> None:
    message = bad("line", {"action": "status", "run_id": RID, "timeout_s": 5})
    assert "does not take 'timeout_s'" in message and "it takes: run_id, detail" in message
    assert "does not take 'name'" in bad("project", {"action": "list", "name": "x"})


@pytest.mark.parametrize("run_id", ["", "../x", "r 1", "a/b", "x" * 65, 5, None])
def test_run_id_must_look_like_an_id(run_id: Any) -> None:
    args = {"action": "status", "run_id": run_id}
    if run_id is None:
        message = bad("line", {"action": "status", "run_id": None})
    else:
        message = bad("line", args)
    assert "run_id" in message and "Example:" in message


def test_station_must_be_a_known_station() -> None:
    message = bad("line", {"action": "rerun", "run_id": RID, "station": "welding"})
    assert "'station' must be one of: intake, analysis" in message and "deliver" in message


@pytest.mark.parametrize("value", [0, -1, 301, "60", True, None])
def test_timeout_bounds(value: Any) -> None:
    message = bad("line", {"action": "wait", "run_id": RID, "timeout_s": value})
    assert "'timeout_s' must be a number above 0 and at most 300" in message


def test_detail_is_summary_or_full() -> None:
    assert "'detail' must be 'summary' or 'full'" in bad(
        "line", {"action": "status", "run_id": RID, "detail": "verbose"}
    )


@pytest.mark.parametrize(
    ("raw", "needle"),
    [
        ({"kind": "video", "path": "/a"}, "'input.kind' must be"),
        ("hello", "'input.kind' must be"),
        ({"kind": "text"}, "needs a non-empty 'text'"),
        ({"kind": "text", "text": "  "}, "needs a non-empty 'text'"),
        ({"kind": "text", "text": "a", "path": "/x"}, "no 'path'"),
        ({"kind": "image"}, "needs an absolute 'path'"),
        ({"kind": "file", "path": "relative/part.step"}, "needs an absolute 'path'"),
        ({"kind": "image", "path": "/a.png", "text": "x"}, "no 'text'"),
        ({"kind": "text", "text": "a", "url": "x"}, "does not take 'url'"),
    ],
)
def test_input_shapes(raw: Any, needle: str) -> None:
    assert needle in bad("line", {"action": "add_input", "run_id": RID, "input": raw})


def test_good_inputs() -> None:
    ok = tools.validate(
        "line",
        {"action": "add_input", "run_id": RID, "input": {"kind": "image", "path": "/tmp/a.png"}},
    )
    assert ok["input"] == {"kind": "image", "path": "/tmp/a.png"}


@pytest.mark.parametrize("answers", [{}, "3", {"q": None}, {"q": True}, {"q": ["a"]}])
def test_answers_shape(answers: Any) -> None:
    assert "answers" in bad("line", {"action": "answer", "run_id": RID, "answers": answers})


def test_name_limits() -> None:
    assert "'name'" in bad("project", {"action": "create", "name": "   "})
    assert "'name'" in bad("project", {"action": "create", "name": "x" * 201})


def test_waive_is_not_an_action_and_not_in_any_schema() -> None:
    assert "waive" not in tools.LINE_ACTIONS and "waive" not in tools.PROJECT_ACTIONS
    assert "waive" in bad("line", {"action": "waive", "run_id": RID}).split("got")[1]
    dumped = " ".join(t.model_dump_json(by_alias=True) for t in tools.TOOLS).lower()
    assert "waive" not in dumped.replace("waivable", "")
    assert "waive" not in tools.SERVER_INSTRUCTIONS.lower()


def test_no_source_of_the_mcp_layer_calls_the_waive_endpoint() -> None:
    from pathlib import Path

    import cadai_core.mcp as pkg

    for path in Path(pkg.__file__).parent.glob("*.py"):
        assert "/waive" not in path.read_text(), path.name


SUBMIT = {
    "action": "submit",
    "run_id": RID,
    "station": "analysis",
    "work_id": "brief",
    "content": "{}",
}


def test_submit_is_validated_and_passes_content_through_untouched() -> None:
    out = tools.validate("line", {**SUBMIT, "content": "  keep my spaces \n"})
    assert out == {
        "action": "submit",
        "run_id": RID,
        "station": "analysis",
        "work_id": "brief",
        "content": "  keep my spaces \n",
    }
    assert tools.validate("line", {**SUBMIT, "detail": "full"})["detail"] == "full"


@pytest.mark.parametrize(
    ("args", "needle"),
    [
        ({"station": None}, "line.submit needs 'station'"),
        ({"work_id": None}, "line.submit needs 'work_id'"),
        ({"content": None}, "line.submit needs 'content'"),
        ({"station": "nowhere"}, "'station' must be one of"),
        ({"work_id": "Brief"}, "'work_id' must be the id of a requested work item"),
        ({"work_id": 3}, "'work_id' must be"),
        ({"content": ""}, "'content' must be the work itself"),
        ({"content": "  \n"}, "'content' must be the work itself"),
        ({"content": {"a": 1}}, "'content' must be the work itself"),
        ({"content": "x" * (tools.MAX_CONTENT_BYTES + 1)}, "limit is 1048576"),
        ({"content": "\ud800"}, "valid UTF-8"),
        ({"answers": {"q": "1"}}, "does not take 'answers'"),
    ],
)
def test_a_bad_submit_says_what_to_fix_and_shows_an_example(
    args: dict[str, Any], needle: str
) -> None:
    call = {k: v for k, v in {**SUBMIT, **args}.items() if v is not None}
    message = bad("line", call)
    assert needle in message and 'Example: {"action": "submit"' in message


def test_submit_content_exactly_at_the_limit_is_valid() -> None:
    out = tools.validate("line", {**SUBMIT, "content": "é" * (tools.MAX_CONTENT_BYTES // 2)})
    assert len(out["content"].encode()) == tools.MAX_CONTENT_BYTES

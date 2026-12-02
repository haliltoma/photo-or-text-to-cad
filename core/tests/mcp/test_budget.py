"""Token budget: tool definitions and typical answers stay small (tokens ~ characters / 4).

The bounds are real measurements plus headroom; they must not be loosened silently. The test
prints the numbers (``pytest -s tests/mcp/test_budget.py``).
"""

from __future__ import annotations

import json

import pytest

from cadai_core.mcp import tools
from cadai_core.mcp.render import render_summary

from . import samples as s

MAX_DEFINITIONS = 3000  # two tool definitions + server instructions, compact JSON
MAX_TOOL_DESCRIPTION = 600
MAX_INSTRUCTIONS = 500
MAX_STATUS = 700  # 11 stations, nothing blocking
MAX_HALTED = 1200  # one blocking check
MAX_WAITING_AGENT = 1000  # one work request, ~200 characters of instructions (measured 834)
MAX_WORK_WORST_CASE = 6000  # four requests, longest allowed instructions (measured 5558)
# waiting for the user shows every question in full (cut at MAX_QUESTION_CHARS each):
MAX_WAITING_USER = 800  # one short question (measured 636; was 481 when the text was cut at 200)
MAX_WAITING_APPROVAL = 1300  # a ~400-char approval summary, whole (measured 1104; was ~900)
MAX_WAITING_USER_WORST_CASE = 18500  # 8 questions of 2000 characters each (measured 18003)


def size(text: str) -> str:
    return f"{len(text)} chars, ~{len(text) // 4} tokens"


def definitions_text() -> str:
    parts = [
        json.dumps(t.model_dump(by_alias=True, exclude_none=True), separators=(",", ":"))
        for t in tools.TOOLS
    ]
    return "".join(parts) + tools.SERVER_INSTRUCTIONS


def test_tool_definitions_and_instructions_fit_the_budget() -> None:
    text = definitions_text()
    print(f"\ndefinitions + instructions: {size(text)}")
    for t in tools.TOOLS:
        full = json.dumps(t.model_dump(by_alias=True, exclude_none=True), separators=(",", ":"))
        print(f"  {t.name}: description {len(t.description or '')} chars, whole tool {size(full)}")
    print(f"  instructions: {size(tools.SERVER_INSTRUCTIONS)}")
    assert len(text) <= MAX_DEFINITIONS


def test_descriptions_and_instructions_are_short() -> None:
    for t in tools.TOOLS:
        assert len(t.description or "") <= MAX_TOOL_DESCRIPTION, t.name
    assert len(tools.SERVER_INSTRUCTIONS) <= MAX_INSTRUCTIONS


@pytest.mark.parametrize(
    ("name", "payload", "limit"),
    [
        ("status, 11 stations, nothing blocking", s.running(), MAX_STATUS),
        ("status, nothing started", s.idle(), MAX_STATUS),
        ("status, completed", s.completed(), MAX_STATUS),
        ("halted, one blocking check", s.halted(), MAX_HALTED),
        ("waiting for the user, one question", s.waiting(), MAX_WAITING_USER),
        ("waiting for the AI, one 200-char request", s.waiting_agent(), MAX_WAITING_AGENT),
        ("cancelling", s.cancelling(), MAX_STATUS),
    ],
)
def test_typical_answers_fit_the_budget(name: str, payload: dict, limit: int) -> None:
    text = render_summary(payload)
    print(f"\n{name}: {size(text)} (limit {limit})")
    assert len(text) <= limit


def test_an_approval_question_is_given_whole_and_stays_small() -> None:
    summary = (
        "Plaka\n\nBir L braket\n\nAna ölçüler\n- X 60 mm, Y 40 mm, Z 34 mm\n"
        "- Taban delik Y: 25 mm (tahmin)\n- Beklenen hacim: 12345 mm³\n\nDelikler\n"
        "- h1: Ø4,5 mm, konum (8,00; 25,00; 5,00), boydan boya\n"
        "- h2: Ø4,5 mm, konum (52,00; 25,00; 5,00), boydan boya\n\nVarsayımlar\n"
        "- Malzeme PLA\n- Köşe yarıçapı yok\n\nAmaç\nDuvara asılan braket\n\n"
        'Bu özet doğru mu? Doğruysa "Onayla" seçeneğini seçin; değilse neyin değişmesi '
        "gerektiğini yazın."
    )
    q = [{"id": "brief.approve.0123456789ab", "text": summary, "options": ["Onayla"], "unit": None}]
    b = s.blocking("analysis", [], q, text="1 question(s) need an answer")
    text = render_summary(
        s.summary("waiting_user", s.stations(analysis="waiting_user:1"), "analysis", b)
    )
    print(f"\nwaiting for the user, approval summary: {size(text)} (limit {MAX_WAITING_APPROVAL})")
    assert len(text) <= MAX_WAITING_APPROVAL
    assert "Z 34 mm" in text and "truncated" not in text


def test_a_worst_case_question_list_stays_bounded() -> None:
    q = [
        {
            "id": f"brief.confirm.parameters.p{i}",
            "text": "Parametre özet satırı. " * 200,
            "options": ["Evet, 4,5 mm"],
            "unit": "mm",
        }
        for i in range(12)
    ]
    b = s.blocking("analysis", [], q, text="12 question(s) need an answer")
    text = render_summary(
        s.summary("waiting_user", s.stations(analysis="waiting_user:1"), "analysis", b)
    )
    print(f"\nworst case questions (12 of 4600 chars, 8 shown, cut at 2000): {size(text)}")
    assert len(text) <= MAX_WAITING_USER_WORST_CASE
    assert text.count("[truncated: the full text is in the app]") == 8
    assert "+4 more questions" in text


def test_a_worst_case_halt_stays_bounded() -> None:
    checks = [
        s.check(
            id=f"check.{i}",
            message="m" * 400,
            fix_hint="h" * 400,
            expected="e" * 400,
            actual="a" * 400,
        )
        for i in range(20)
    ]
    payload = s.summary(
        "halted", s.stations(numeric_verify="failed:3"), "numeric_verify", s.blocking(checks=checks)
    )
    text = render_summary(payload)
    print(f"\nworst case halt (20 huge checks): {size(text)}")
    assert len(text) <= 3000


def test_a_worst_case_work_request_stays_bounded_and_shows_the_instructions_in_full() -> None:
    work = [
        {"id": f"item_{i}", "kind": "model_source", "instructions": "i" * 1200} for i in range(9)
    ]
    text = render_summary(s.waiting_agent(work))
    print(f"\nworst case work request (9 items, 1200 chars each): {size(text)}")
    assert len(text) <= MAX_WORK_WORST_CASE
    assert text.count("i" * 1200) == 4  # four shown, never clipped


# ---- phase 2 additions: guide, view, artifacts

MAX_GUIDE = 3000
MAX_VIEW_LINE = 200  # the text that accompanies a picture
MAX_ARTIFACT_LIST = 2500  # 40 lines (the cap)


@pytest.mark.anyio
async def test_guide_view_and_artifact_list_answers_fit_the_budget() -> None:
    from . import test_view as v

    for topic in ("model_source", "visual_verdict", "workflow"):
        text, _ = await v.call(v.FakeDaemon([]), "project", action="guide", topic=topic)
        print(f"\nguide {topic}: {size(text)} (limit {MAX_GUIDE})")
        assert len(text) <= MAX_GUIDE
    daemon = v.FakeDaemon([v.art("render", meta={"sheet": "overview"})], {v.AID: v.png(1092, 1092)})
    result = await v.call(daemon, "line", action="view", run_id=v.RID, artifact_id=v.AID)
    print(
        f"view of a render: text {size(result[0])}; the picture is 1092x1092 px "
        "(~1590 image tokens, docs/research/06 section 2)"
    )
    assert len(result[0]) <= MAX_VIEW_LINE
    items = [v.art("render", f"a_{i:024x}", station="visual_verify") for i in range(60)]
    listing, _ = await v.call(v.FakeDaemon(items), "line", action="artifacts", run_id=v.RID)
    print(f"artifacts list (capped at 40 lines): {size(listing)} (limit {MAX_ARTIFACT_LIST})")
    assert len(listing) <= MAX_ARTIFACT_LIST


# ---- 2.8-F2: no repeated work request, a short submit answer, a bounded detail=full

LONG_REQUEST = "Judge the model renders. " + "checklist line. " * 70  # about 1150 characters


def _long_waiting() -> dict:
    return s.waiting_agent(
        [{"id": "visual_verdict", "kind": "visual_verdict", "instructions": LONG_REQUEST[:1190]}]
    )


@pytest.mark.anyio
async def test_a_submit_answer_is_one_short_line_and_never_repeats_the_request() -> None:
    from . import test_handlers as h

    backend = h.FakeBackend(_long_waiting())
    text, _ = await tools.call(
        backend,
        "line",
        {
            "action": "submit",
            "run_id": h.RID,
            "station": "analysis",
            "work_id": "visual_verdict",
            "content": "{}",
        },
    )
    before = len(render_summary(_long_waiting())) + 100  # the old answer: prefix + whole summary
    print(f"\nsubmit answer: {len(text)} chars (before: about {before})")
    assert len(text) <= 160 and LONG_REQUEST[:60] not in text


@pytest.mark.anyio
async def test_the_same_work_request_is_shown_once_per_session() -> None:
    from . import test_handlers as h

    backend = h.FakeBackend(_long_waiting())
    first, _ = await tools.call(backend, "line", {"action": "status", "run_id": h.RID})
    second, data = await tools.call(backend, "line", {"action": "wait", "run_id": h.RID})
    third, _ = await tools.call(backend, "line", {"action": "status", "run_id": h.RID})
    print(f"\nwaiting for the AI: first {len(first)} chars, repeat {len(second)} chars")
    assert LONG_REQUEST[:60] in first
    assert LONG_REQUEST[:60] not in second and LONG_REQUEST[:60] not in third
    assert "visual_verdict" in second and "same request as before" in second
    assert "detail=full" in second and len(second) <= 800
    assert data["blocking"]["work"][0]["instructions"].startswith("(same request")
    full, _ = await tools.call(
        backend, "line", {"action": "status", "run_id": h.RID, "detail": "full"}
    )
    assert LONG_REQUEST[:60] in full


@pytest.mark.anyio
async def test_a_changed_request_is_shown_again() -> None:
    from . import test_handlers as h

    backend = h.FakeBackend(_long_waiting())
    await tools.call(backend, "line", {"action": "status", "run_id": h.RID})
    changed = _long_waiting()
    changed["blocking"]["work"][0]["instructions"] = "A different request. " * 5
    backend.summary = changed
    text, _ = await tools.call(backend, "line", {"action": "status", "run_id": h.RID})
    assert "A different request." in text


MAX_FULL = 6200


@pytest.mark.anyio
async def test_detail_full_shows_every_blocking_check_but_stays_bounded() -> None:
    from . import test_handlers as h

    checks = [s.check(id=f"check.{i}", message="m" * 400, fix_hint="h" * 400) for i in range(20)]
    payload = s.summary(
        "halted", s.stations(numeric_verify="failed:3"), "numeric_verify", s.blocking(checks=checks)
    )
    backend = h.FakeBackend(payload)
    text, data = await tools.call(
        backend, "line", {"action": "status", "run_id": h.RID, "detail": "full"}
    )
    print(f"\ndetail=full, 20 huge checks: {len(text)} chars")
    assert len(text) <= MAX_FULL and "check.0" in text and "check.5" in text
    assert "more blocking checks" not in text  # all of them are listed, up to the cut
    assert "passed_checks" in data

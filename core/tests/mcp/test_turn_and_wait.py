"""``turn`` / ``since`` of the run summary and the "stop, do not poll" behaviour of ``line wait``
while the user's decision is pending in the app."""

from __future__ import annotations

from typing import Any

import pytest

from cadai_core.mcp import tools

from . import samples as s

pytestmark = pytest.mark.anyio
RID = s.RID
DECISION = {
    "id": "print_setup_ab12",
    "text": "Bu kurulumla devam edilsin mi?",
    "options": ["Onayla"],
    "decision": True,
}
INFO = {"id": "wall", "text": "Duvar kaç mm?", "options": [], "decision": False}


def summary(
    questions: list[dict[str, Any]], mode: str = "app_only", rev: int = 7
) -> dict[str, Any]:
    base = s.waiting()
    base["revision"] = rev
    base["blocking"]["questions"] = questions
    base["human_decisions"] = mode
    return base


class FakeDaemon(tools.Backend):
    def __init__(self, state: dict[str, Any]) -> None:
        self.state = state
        self.calls = 0

    async def request(self, method: str, path: str, body: Any | None = None) -> Any:
        if path.endswith("/summary"):
            self.calls += 1
            return self.state
        return {"id": RID, "status": self.state["status"]}

    async def wait_for_run(self, rid: str, timeout_s: float) -> tuple[dict[str, Any], bool, bool]:
        self.calls += 1
        return self.state, False, False


async def line(d: FakeDaemon, action: str, **kw: Any):
    return await tools.call(d, "line", {"action": action, "run_id": RID, **kw})


@pytest.mark.parametrize("action", ["wait", "status"])
async def test_a_pending_decision_says_stop_and_does_not_invite_polling(action: str) -> None:
    d = FakeDaemon(summary([DECISION]))
    text, data = await line(d, action)
    assert "tell them in one sentence that their decision is pending in the app, then STOP" in text
    assert "Do not call line wait or status in a loop" in text
    assert "the app will tell you when it is your turn again" in text
    assert "line wait (it returns" not in text and "Then line wait" not in text
    assert data["status"] == "waiting_user"


async def test_the_second_look_at_the_same_state_is_one_line() -> None:
    d = FakeDaemon(summary([DECISION]))
    first, _ = await line(d, "wait")
    second, data = await line(d, "wait")
    third, _ = await line(d, "status")
    assert len(first) > 300
    expected = (
        f"Run {RID}: still waiting for the user's decision in the app; stop and wait for the "
        "app's message."
    )
    assert second == expected and third == expected and "\n" not in second
    assert data["status"] == "waiting_user"  # the structured answer is unchanged
    # a NEW state (the revision moved) is shown in full again
    d.state = summary([DECISION], rev=9)
    again, _ = await line(d, "wait")
    assert again == first.replace("rev 7", "rev 9")


async def test_information_questions_and_relay_mode_keep_todays_text() -> None:
    mixed, _ = await line(FakeDaemon(summary([DECISION, INFO])), "wait")
    assert "line answer with" in mixed and '"wall"' in mixed
    relay_d = FakeDaemon(summary([DECISION], mode="relay"))
    first, _ = await line(relay_d, "wait")
    second, _ = await line(relay_d, "wait")
    assert "line answer with" in first and second == first  # never shortened
    only_info = FakeDaemon(summary([INFO]))
    one, _ = await line(only_info, "wait")
    two, _ = await line(only_info, "wait")
    assert one == two and "line answer with" in one


async def test_other_runs_do_not_share_the_short_answer() -> None:
    a, b = FakeDaemon(summary([DECISION])), FakeDaemon(summary([DECISION]))
    await line(a, "wait")
    other = tools.Backend.__new__(FakeDaemon)  # a second MCP session: its own memory
    other.__dict__.update(b.__dict__)
    text, _ = await line(other, "wait")
    assert "then STOP" in text


async def test_a_request_shown_in_the_advance_reply_is_a_pointer_in_the_next_wait() -> None:
    """The timing the Windows runner hit: the station finishes before ``advance`` reads the
    summary, so ``advance`` is the first reply to show the instructions in full. The AI has
    them; the following ``wait`` is the pointer; ``detail=full`` gives the text again."""
    state = s.waiting_agent()
    state["revision"] = 3
    d = FakeDaemon(state)
    text = state["blocking"]["work"][0]["instructions"]
    first, _ = await line(d, "advance")
    assert text in first
    again, data = await line(d, "wait")
    assert text not in again and "same request as before" in again
    assert data["blocking"]["work"][0]["instructions"].startswith("(same request")
    full, data = await line(d, "wait", detail="full")
    assert text in full and data["blocking"]["work"][0]["instructions"] == text

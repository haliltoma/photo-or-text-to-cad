"""Decision questions are the user's: with ``human_decisions=app_only`` (the default) the MCP client
cannot answer them, only the app can; information questions stay open to both."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from cadai_core.contracts import (
    Check,
    CheckStatus,
    GateResult,
    Question,
    StationId,
    StationOutcome,
)
from cadai_core.daemon import decisions
from cadai_core.line.api import Station, StationContext
from cadai_core.stations import _text_y as ty
from cadai_core.stations import analysis, feedback

from .conftest import Rig

MCP = {"X-Cadai-Client": "mcp"}


class Ask(Station):
    """Asks one question; passes once it is answered."""

    def __init__(self, station_id: StationId, *question_ids: str) -> None:
        self.id = station_id
        self.ids = question_ids

    def run(self, ctx: StationContext) -> StationOutcome:
        open_ = [q for q in self.ids if not ctx.answers.get(q)]
        if open_:
            return StationOutcome(
                questions=tuple(
                    Question(id=q, text=f"question {q}", options=("Onayla",)) for q in open_
                )
            )
        ok = Check(id="ok", label="ok", status=CheckStatus.PASSED)
        return StationOutcome(gate=GateResult(checks=(ok,), summary="ok"))


def ask_rig(make_rig: Callable[..., Rig], *ids: str, **kw) -> tuple[Rig, str]:
    rig = make_rig(extra={StationId.ANALYSIS: Ask(StationId.ANALYSIS, *ids)}, **kw)
    rid = rig.new_run()
    rig.client.post(f"/v1/runs/{rid}/advance")
    rig.wait(rid, lambda s: s == "waiting_user")
    return rig, rid


def test_the_rule_is_pinned_to_the_ids_the_stations_really_use() -> None:
    assert analysis.APPROVE_PREFIX == "brief.approve."
    assert ty.VISUAL_QUESTION_ID == "visual_review"
    assert feedback.QUESTION_PREFIX == "feedback.r"
    for qid in (
        analysis.APPROVE_PREFIX + "abc123",
        "print_setup_0a1b2c3d",
        "print_bed_0a1b2c3d",
        "feedback.r1.abcdef",
        ty.VISUAL_QUESTION_ID,
    ):
        assert decisions.is_decision(qid), qid
    for qid in (analysis.CONFIRM_PREFIX + "size.x", "printability.orientation", "q1", "wall"):
        assert not decisions.is_decision(qid), qid


def test_the_default_is_app_only(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig()
    got = rig.client.get("/v1/settings").json()
    assert got["human_decisions"] == "app_only" and got["decision_key"] == "optional"
    assert got["sandbox_policy"] in ("strong_only", "allow_limited")


def test_mcp_cannot_answer_a_decision_but_the_app_can(make_rig: Callable[..., Rig]) -> None:
    rig, rid = ask_rig(make_rig, "print_setup_abc")
    refused = rig.client.post(
        f"/v1/runs/{rid}/answers", json={"answers": {"print_setup_abc": "Onayla"}}, headers=MCP
    )
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "forbidden"
    err = refused.json()["error"]
    assert "this decision is the user's" in err["message"] and "print_setup_abc" in err["message"]
    assert "then STOP" in err["hint"] and "--human-decisions relay" in err["hint"]
    assert rig.client.get(f"/v1/runs/{rid}").json()["status"] == "waiting_user"  # nothing moved
    ok = rig.client.post(f"/v1/runs/{rid}/answers", json={"answers": {"print_setup_abc": "Onayla"}})
    assert ok.status_code == 202  # the app: no client header


def test_information_questions_stay_open_to_the_ai(make_rig: Callable[..., Rig]) -> None:
    rig, rid = ask_rig(make_rig, "wall_thickness")
    resp = rig.client.post(
        f"/v1/runs/{rid}/answers", json={"answers": {"wall_thickness": "2.4"}}, headers=MCP
    )
    assert resp.status_code == 202


def test_a_mixed_answer_is_refused_whole(make_rig: Callable[..., Rig]) -> None:
    rig, rid = ask_rig(make_rig, "wall_thickness", "feedback.r1.abc")
    resp = rig.client.post(
        f"/v1/runs/{rid}/answers",
        json={"answers": {"wall_thickness": "2.4", "feedback.r1.abc": "Böyle bas"}},
        headers=MCP,
    )
    assert resp.status_code == 403
    only_info = rig.client.post(
        f"/v1/runs/{rid}/answers", json={"answers": {"wall_thickness": "2.4"}}, headers=MCP
    )
    assert only_info.status_code == 202


def test_the_summary_marks_decisions_and_the_mode(make_rig: Callable[..., Rig]) -> None:
    rig, rid = ask_rig(make_rig, "wall_thickness", "brief.approve.xyz")
    s = rig.client.get(f"/v1/runs/{rid}/summary").json()
    assert s["human_decisions"] == "app_only"
    marks = {q["id"]: q["decision"] for q in s["blocking"]["questions"]}
    assert marks == {"wall_thickness": False, "brief.approve.xyz": True}


def test_relay_mode_lets_the_ai_pass_the_answer_on(make_rig: Callable[..., Rig]) -> None:
    rig, rid = ask_rig(make_rig, "print_setup_abc", human_decisions="relay")
    got = rig.client.get("/v1/settings").json()
    assert got["human_decisions"] == "relay" and got["decision_key"] == "optional"
    resp = rig.client.post(
        f"/v1/runs/{rid}/answers", json={"answers": {"print_setup_abc": "Onayla"}}, headers=MCP
    )
    assert resp.status_code == 202


def test_the_setting_changes_through_the_app_only(make_rig: Callable[..., Rig]) -> None:
    rig, rid = ask_rig(make_rig, "print_setup_abc")
    by_ai = rig.client.put("/v1/settings", json={"human_decisions": "relay"}, headers=MCP)
    assert by_ai.status_code == 403
    assert rig.client.get("/v1/settings").json()["human_decisions"] == "app_only"
    assert rig.client.put("/v1/settings", json={"human_decisions": "relay"}).status_code == 200
    assert (
        rig.client.post(
            f"/v1/runs/{rid}/answers", json={"answers": {"print_setup_abc": "Onayla"}}, headers=MCP
        ).status_code
        == 202
    )
    assert rig.client.put("/v1/settings", json={"human_decisions": "sometimes"}).status_code == 400
    assert rig.client.put("/v1/settings", json={"x": 1}).status_code == 400


def test_the_settings_endpoint_keeps_the_security_checks(rig: Rig) -> None:
    for method in ("GET", "PUT"):
        assert rig.anon().request(method, "/v1/settings").status_code == 401
        assert (
            rig.client.request(method, "/v1/settings", headers={"Host": "evil"}).status_code == 403
        )
        assert (
            rig.client.request(
                method, "/v1/settings", headers={"Origin": "https://evil.example"}
            ).status_code
            == 403
        )


def test_a_bad_mode_is_refused_at_start(make_rig: Callable[..., Rig]) -> None:
    with pytest.raises(ValueError):
        make_rig(human_decisions="whenever")

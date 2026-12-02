"""R12 over HTTP: ``blocking.work``, ``POST /submissions``, the advance/rerun flows, SSE."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from cadai_core.contracts import StationId
from cadai_core.line.fakes import need, work
from cadai_core.store import SUBMISSION_MAX_BYTES

from .conftest import Rig
from .test_sse import (
    Live,
    collect,
    new_run,
    open_sse,
)

S = StationId
NEEDS_BRIEF = {S.ANALYSIS: [need("brief")]}


def submit(rig: Rig, rid: str, content: str = "good", station: str = "analysis",
           work_id: str = "brief"):
    return rig.client.post(f"/v1/runs/{rid}/submissions",
                           json={"station": station, "work_id": work_id, "content": content})


def err(resp: httpx.Response, status: int, code: str) -> dict:
    assert resp.status_code == status, resp.text
    body = resp.json()["error"]
    assert body["code"] == code
    return body


def waiting_run(rig: Rig) -> str:
    rid = rig.new_run()
    rig.client.post(f"/v1/runs/{rid}/advance")
    assert rig.wait(rid)["status"] == "waiting_agent"
    rig.wait_idle_worker(rid)
    return rid


def test_the_summary_lists_the_work_the_ai_must_hand_in(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig(NEEDS_BRIEF)
    rid = waiting_run(rig)
    summary = rig.client.get(f"/v1/runs/{rid}/summary").json()
    assert summary["status"] == "waiting_agent" and summary["halted_at"] == "analysis"
    blocking = summary["blocking"]
    assert blocking["station"] == "analysis" and blocking["checks"] == []
    assert blocking["work"] == [{"id": "brief", "kind": "other", "instructions": "submit brief"}]
    assert "work item" in blocking["summary"]
    assert {s["id"]: s["status"] for s in summary["stations"]}["analysis"] == "waiting_agent"


def test_blocking_work_is_empty_when_nothing_is_requested(make_rig: Callable[..., Rig]) -> None:
    from cadai_core.line.fakes import fail

    rig = make_rig({S.BUILD: [fail()]})
    rid = rig.new_run()
    rig.client.post(f"/v1/runs/{rid}/advance")
    rig.wait(rid)
    assert rig.client.get(f"/v1/runs/{rid}/summary").json()["blocking"]["work"] == []


def test_submit_then_advance_passes(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig(NEEDS_BRIEF)
    rid = waiting_run(rig)
    before = rig.client.get(f"/v1/runs/{rid}").json()
    resp = submit(rig, rid)
    assert resp.status_code == 201
    body = resp.json()
    assert body["revision"] == before["revision"] + 1 and body["submission_id"].startswith("a_")
    assert rig.client.get(f"/v1/runs/{rid}").json()["status"] == "waiting_agent"  # not advanced
    assert rig.client.post(f"/v1/runs/{rid}/advance").status_code == 202
    assert rig.wait(rid)["status"] == "completed"


def test_a_bad_submission_keeps_the_gate_shut_until_a_corrected_one_and_a_rerun(
    make_rig: Callable[..., Rig],
) -> None:
    rig = make_rig(NEEDS_BRIEF)
    rid = waiting_run(rig)
    submit(rig, rid, "bad")
    rig.client.post(f"/v1/runs/{rid}/advance")
    assert rig.wait(rid)["status"] == "halted"
    blocking = rig.client.get(f"/v1/runs/{rid}/summary").json()["blocking"]
    assert blocking["station"] == "analysis" and blocking["checks"][0]["fix_station"] == "analysis"
    rig.wait_idle_worker(rid)
    assert submit(rig, rid, "better").status_code == 201  # allowed while halted
    assert rig.client.post(f"/v1/runs/{rid}/rerun", json={"station": "analysis"}).status_code == 202
    assert rig.wait(rid)["status"] == "completed"


def test_submit_before_the_station_asks_is_used_without_any_request(
    make_rig: Callable[..., Rig],
) -> None:
    rig = make_rig(NEEDS_BRIEF)
    rid = rig.new_run()
    assert submit(rig, rid).status_code == 201  # idle run: allowed
    rig.client.post(f"/v1/runs/{rid}/advance")
    assert rig.wait(rid)["status"] == "completed"


def test_advance_on_waiting_agent_is_accepted_and_retry_says_what_is_valid(
    make_rig: Callable[..., Rig],
) -> None:
    rig = make_rig({S.ANALYSIS: [work("brief")]})
    rid = waiting_run(rig)
    e = err(rig.client.post(f"/v1/runs/{rid}/retry"), 409, "conflict")
    assert "submit" in e["hint"] and "advance" in e["hint"]
    assert rig.client.post(f"/v1/runs/{rid}/advance").status_code == 202
    assert rig.wait(rid)["status"] == "waiting_agent"
    err(rig.client.post(f"/v1/runs/{rid}/answers", json={"answers": {"q": "1"}}), 409, "conflict")


def test_inputs_are_still_accepted_while_intake_waits_for_the_ai(
    make_rig: Callable[..., Rig],
) -> None:
    rig = make_rig({S.INTAKE: [need("brief")]})
    rid = rig.new_run()
    rig.client.post(f"/v1/runs/{rid}/advance")
    assert rig.wait(rid)["status"] == "waiting_agent"
    rig.wait_idle_worker(rid)
    resp = rig.client.post(f"/v1/runs/{rid}/inputs", json={"kind": "text", "text": "a bracket"})
    assert resp.status_code == 201


def test_submit_straight_after_the_run_stops_is_not_refused_as_busy(
    make_rig: Callable[..., Rig],
) -> None:
    """The status flips before the worker releases its slot; a submit must not hit that gap."""
    rig = make_rig(NEEDS_BRIEF)
    for _ in range(15):
        rid = rig.new_run()
        rig.client.post(f"/v1/runs/{rid}/advance")
        rig.wait(rid)
        assert submit(rig, rid).status_code == 201


@pytest.mark.parametrize("state", ["running", "completed", "cancelled"])
def test_submit_is_409_when_the_run_is_running_completed_or_cancelled(
    make_rig: Callable[..., Rig], state: str
) -> None:
    rig = make_rig(delay=0.3 if state == "running" else 0.0)
    rid = rig.new_run()
    if state == "cancelled":
        rig.client.post(f"/v1/runs/{rid}/cancel")
    else:
        rig.client.post(f"/v1/runs/{rid}/advance")
    if state == "completed":
        rig.wait(rid)
    e = err(submit(rig, rid, station="build", work_id="source"), 409, "conflict")
    assert e["hint"]
    if state == "running":
        rig.wait(rid, timeout=20)


@pytest.mark.parametrize(("body", "needle"), [
    ({"station": "nowhere", "work_id": "brief", "content": "x"}, "station"),
    ({"station": "analysis", "work_id": "Brief", "content": "x"}, "work_id"),
    ({"station": "analysis", "work_id": "", "content": "x"}, "work_id"),
    ({"station": "analysis", "work_id": "brief", "content": ""}, "content"),
    ({"station": "analysis", "work_id": "brief", "content": "   "}, "content"),
    ({"station": "analysis", "work_id": "brief", "content": 5}, "content"),
    ({"station": "analysis", "work_id": "brief"}, "content"),
    ({"station": "analysis", "work_id": "brief", "content": "x", "extra": 1}, "extra"),
    ({"station": "analysis", "work_id": "brief", "content": "x" * (SUBMISSION_MAX_BYTES + 1)},
     "content"),
    ({"station": "analysis", "work_id": "brief", "content": "é" * (SUBMISSION_MAX_BYTES // 2 + 1)},
     "limit"),
])
def test_a_malformed_submission_is_400_with_a_hint(
    make_rig: Callable[..., Rig], body: dict, needle: str
) -> None:
    rig = make_rig(NEEDS_BRIEF)
    rid = rig.new_run()
    e = err(rig.client.post(f"/v1/runs/{rid}/submissions", json=body), 400, "invalid_request")
    assert needle in e["message"] + (e["hint"] or "") and e["hint"]
    assert rig.client.get(f"/v1/runs/{rid}/artifacts?kind=submission").json() == {"artifacts": []}


def test_bodies_that_are_not_json_or_not_objects_are_400(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig()
    rid = rig.new_run()
    for raw in (b"", b"nope", b"[]"):
        err(rig.client.post(f"/v1/runs/{rid}/submissions", content=raw), 400, "invalid_request")


def test_unknown_run_is_404(rig: Rig) -> None:
    err(submit(rig, "r_" + "0" * 24), 404, "not_found")


def test_a_full_size_submission_with_escapes_fits_the_body_limit(
    make_rig: Callable[..., Rig],
) -> None:
    rig = make_rig(NEEDS_BRIEF)
    rid = rig.new_run()
    content = '"\n' * (SUBMISSION_MAX_BYTES // 2)  # JSON-escapes to 2x the size
    assert len(json.dumps(content)) > 2 * SUBMISSION_MAX_BYTES - 10
    assert submit(rig, rid, content).status_code == 201
    art = rig.client.get(f"/v1/runs/{rid}/artifacts?kind=submission").json()["artifacts"][0]
    assert art["size_bytes"] == SUBMISSION_MAX_BYTES
    served = rig.client.get(f"/v1/runs/{rid}/artifacts/{art['id']}/content")
    assert served.status_code == 200 and served.text == content


def test_only_the_latest_version_is_current_but_all_are_listed(
    make_rig: Callable[..., Rig],
) -> None:
    rig = make_rig(NEEDS_BRIEF)
    rid = rig.new_run()
    first = submit(rig, rid, "one").json()["submission_id"]
    second = submit(rig, rid, "two").json()["submission_id"]
    other = submit(rig, rid, "x", work_id="other").json()["submission_id"]
    every = rig.client.get(f"/v1/runs/{rid}/artifacts?kind=submission").json()["artifacts"]
    assert {a["id"] for a in every} == {first, second, other}
    assert [a["meta"]["version"] for a in every if a["meta"]["work_id"] == "brief"] == [1, 2]
    current = rig.client.get(f"/v1/runs/{rid}/artifacts?kind=submission&current=true")
    assert {a["id"] for a in current.json()["artifacts"]} == {second, other}


def test_submission_added_reaches_sse_after_it_is_persisted(live: Callable[..., Live]) -> None:
    lv = live(NEEDS_BRIEF)
    rid = new_run(lv)
    with open_sse(lv, rid) as stream:
        resp = lv.client.post(f"/v1/runs/{rid}/submissions", json={
            "station": "analysis", "work_id": "brief", "content": "hello"})
        assert resp.status_code == 201
        msgs = collect(stream, lambda m: m.get("event") == "submission_added")
    event = json.loads(msgs[-1]["data"])
    assert event["type"] == "submission_added" and event["station"] == "analysis"
    assert event["payload"]["work_id"] == "brief" and event["payload"]["version"] == 1
    assert event["payload"]["artifact"]["id"] == resp.json()["submission_id"]
    assert event["seq"] == lv.rig.engine.events(rid)[-1].seq

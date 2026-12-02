"""End to end through HTTP with scripted stations: halt, retry, questions, summary."""

from __future__ import annotations

from collections.abc import Callable

from cadai_core.contracts import Route, StationId
from cadai_core.line.fakes import ask, fail, ok

from .conftest import MixedGateStation, Rig

S = StationId


def test_halt_at_station_5_retry_and_complete(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig(
        {S.ROUTE: [ok(route=Route.PARAMETRIC)]},
        extra={S.NUMERIC_VERIFY: MixedGateStation(S.NUMERIC_VERIFY)},
    )
    c = rig.client
    pid = c.post("/v1/projects", json={"name": "bracket"}).json()["id"]
    rid = c.post(f"/v1/projects/{pid}/runs").json()["id"]
    added = c.post(f"/v1/runs/{rid}/inputs", json={"kind": "text", "text": "40 mm bracket"})
    assert added.status_code == 201

    accepted = c.post(f"/v1/runs/{rid}/advance")
    assert accepted.status_code == 202
    assert rig.wait(rid)["status"] == "halted"

    summary = c.get(f"/v1/runs/{rid}/summary").json()
    assert summary["status"] == "halted" and summary["halted_at"] == "numeric_verify"
    assert summary["route"] == "parametric"
    assert [s["status"] for s in summary["stations"]] == (
        ["passed"] * 4 + ["failed"] + ["pending"] * 6
    )
    assert [s["id"] for s in summary["stations"]][4] == "numeric_verify"
    blocking = summary["blocking"]
    assert blocking["station"] == "numeric_verify" and blocking["attempt"] == 1
    assert blocking["summary"] == "2 checks block"
    # Only the required checks that did not pass: no passing, no optional ones.
    assert [(x["id"], x["status"]) for x in blocking["checks"]] == [
        ("hole.2.position", "failed"),
        ("vol", "not_checked"),
    ]
    first = blocking["checks"][0]
    assert first == {
        "id": "hole.2.position",
        "status": "failed",
        "expected": "x=10",
        "actual": "x=12",
        "message": "off by 2 mm",
        "fix_hint": "move left",
        "fix_station": "build",
        "waivable": False,
    }
    assert blocking["questions"] == [] and blocking["error"] is None
    assert summary["revision"] == c.get(f"/v1/runs/{rid}").json()["revision"]

    rig.wait_idle_worker(rid)
    retried = c.post(f"/v1/runs/{rid}/retry")
    assert retried.status_code == 202
    assert retried.json()["status"] == "halted"
    assert rig.wait(rid)["status"] == "completed"
    done = c.get(f"/v1/runs/{rid}/summary").json()
    assert done["blocking"] is None and done["halted_at"] is None
    assert done["stations"][4]["attempts"] == 2


def test_question_flow_waiting_user_answers_continue(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig({S.ANALYSIS: [ask("wall", "height"), ok()]})
    rid = rig.new_run()
    rig.client.post(f"/v1/runs/{rid}/advance")
    assert rig.wait(rid)["status"] == "waiting_user"
    summary = rig.client.get(f"/v1/runs/{rid}/summary").json()
    assert summary["halted_at"] == "analysis"
    blocking = summary["blocking"]
    assert blocking["checks"] == [] and blocking["error"] is None
    assert [q["id"] for q in blocking["questions"]] == ["wall", "height"]
    assert blocking["questions"][0] == {
        "id": "wall",
        "text": "wall?",
        "options": [],
        "unit": None,
        "decision": False,
    }

    rig.wait_idle_worker(rid)
    resp = rig.client.post(
        f"/v1/runs/{rid}/answers", json={"answers": {"wall": "2.4", "height": "30"}}
    )
    assert resp.status_code == 202 and resp.json()["status"] == "waiting_user"
    assert rig.wait(rid)["status"] == "completed"
    assert rig.store.load_answers(rid) == {"wall": "2.4", "height": "30"}


def test_accepted_reports_the_state_at_queue_time(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig({S.BUILD: [fail()]})
    rid = rig.new_run()
    first = rig.client.post(f"/v1/runs/{rid}/advance").json()
    assert first["status"] == "idle" and first["revision"] == 1
    rig.wait(rid)
    rig.wait_idle_worker(rid)
    rev = rig.client.get(f"/v1/runs/{rid}").json()["revision"]
    second = rig.client.post(f"/v1/runs/{rid}/retry").json()
    assert second == {"run_id": rid, "revision": rev, "status": "halted"}

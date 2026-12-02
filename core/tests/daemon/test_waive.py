"""POST /v1/runs/{rid}/waive (engine rule R11 over HTTP), summary fields and the SSE event."""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest

from cadai_core.contracts import StationId
from cadai_core.line.fakes import boom, fail

from .conftest import Live, Rig
from .test_http_api import err
from .test_sse import collect, new_run, open_sse

S = StationId
BODY = {"station": "build", "check_ids": ["dim"], "reason": "cosmetic only"}


def halted(make_rig: Callable[..., Rig], step) -> tuple[Rig, str]:
    rig = make_rig({S.BUILD: [step]})
    rid = rig.new_run()
    assert rig.client.post(f"/v1/runs/{rid}/advance").status_code == 202
    assert rig.wait(rid)["status"] == "halted"
    rig.wait_idle_worker(rid)
    return rig, rid


def test_waive_accepts_the_check_and_the_client_then_advances(
    make_rig: Callable[..., Rig],
) -> None:
    rig, rid = halted(make_rig, fail(waivable=True, fix_station=S.NUMERIC_VERIFY))
    c = rig.client
    before = c.get(f"/v1/runs/{rid}/summary").json()
    assert before["blocking"]["checks"] == [
        {
            "id": "dim",
            "status": "failed",
            "expected": None,
            "actual": None,
            "message": "scripted failure",
            "fix_hint": "adjust the dimension",
            "fix_station": "numeric_verify",
            "waivable": True,
        }
    ]

    resp = c.post(f"/v1/runs/{rid}/waive", json=BODY)

    assert resp.status_code == 200, resp.text
    run = resp.json()
    build = run["stations"][3]
    assert build["status"] == "passed_waived" and run["status"] == "halted"
    assert build["attempts"][0]["waivers"][0]["check_id"] == "dim"
    assert build["attempts"][0]["waivers"][0]["reason"] == "cosmetic only"
    assert run["revision"] == before["revision"] + 1
    summary = c.get(f"/v1/runs/{rid}/summary").json()
    assert summary["blocking"] is None and summary["halted_at"] is None
    assert summary["stations"][3] == {
        "id": "build",
        "status": "passed_waived",
        "attempts": 1,
        "gate_attempts": 1,
        "failed_gates": 1,
        "waived": 1,
    }
    assert "waived" not in summary["stations"][2]

    assert c.post(f"/v1/runs/{rid}/advance").status_code == 202
    assert rig.wait(rid)["status"] == "completed"
    assert c.get(f"/v1/runs/{rid}/summary").json()["stations"][3]["waived"] == 1


def test_partial_waive_keeps_the_run_halted_and_blocks_advance(
    make_rig: Callable[..., Rig],
) -> None:
    rig, rid = halted(make_rig, fail(checks=[("a", True), ("b", True), ("c", False)]))
    c = rig.client
    resp = c.post(f"/v1/runs/{rid}/waive", json={**BODY, "check_ids": ["a"]})
    assert resp.status_code == 200
    summary = c.get(f"/v1/runs/{rid}/summary").json()
    assert summary["halted_at"] == "build" and summary["stations"][3]["status"] == "failed"
    assert "waived" not in summary["stations"][3]
    assert [x["id"] for x in summary["blocking"]["checks"]] == ["a", "b", "c"]
    err(c.post(f"/v1/runs/{rid}/advance"), 409, "conflict")


def test_waive_of_a_check_that_cannot_be_waived_is_400_with_the_waivable_ids_as_hint(
    make_rig: Callable[..., Rig],
) -> None:
    rig, rid = halted(make_rig, fail(checks=[("a", True), ("b", False)]))
    before = rig.client.get(f"/v1/runs/{rid}").json()
    e = err(
        rig.client.post(f"/v1/runs/{rid}/waive", json={**BODY, "check_ids": ["b"]}),
        400,
        "invalid_request",
    )
    assert "cannot be waived" in e["message"] and "['a']" in e["hint"]
    assert rig.client.get(f"/v1/runs/{rid}").json() == before


@pytest.mark.parametrize(("ids", "text"), [(["zzz"], "unknown check"), (["dim", "dim"], None)])
def test_waive_with_unknown_check_is_400_and_duplicates_are_collapsed(
    make_rig: Callable[..., Rig], ids: list[str], text: str | None
) -> None:
    rig, rid = halted(make_rig, fail(waivable=True))
    resp = rig.client.post(f"/v1/runs/{rid}/waive", json={**BODY, "check_ids": ids})
    if text is None:
        assert resp.status_code == 200
    else:
        assert text in err(resp, 400, "invalid_request")["message"]


def test_waive_is_409_when_the_run_is_halted_by_an_error(make_rig: Callable[..., Rig]) -> None:
    rig, rid = halted(make_rig, boom())
    e = err(rig.client.post(f"/v1/runs/{rid}/waive", json=BODY), 409, "conflict")
    assert "error" in e["message"] and e["hint"]


def test_waive_is_409_in_the_wrong_state_or_station(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig({S.BUILD: [fail(waivable=True)]})
    rid = rig.new_run()
    err(rig.client.post(f"/v1/runs/{rid}/waive", json=BODY), 409, "conflict")  # idle
    rig.client.post(f"/v1/runs/{rid}/advance")
    rig.wait(rid)
    rig.wait_idle_worker(rid)
    e = err(
        rig.client.post(f"/v1/runs/{rid}/waive", json={**BODY, "station": "slice"}), 409, "conflict"
    )
    assert "not at slice" in e["message"] and "retry" in e["hint"]
    rig.client.post(f"/v1/runs/{rid}/cancel")
    err(rig.client.post(f"/v1/runs/{rid}/waive", json=BODY), 409, "conflict")


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"station": "build"},
        {**BODY, "check_ids": []},
        {**BODY, "reason": "no"},
        {**BODY, "reason": "   "},
        {**BODY, "station": "nope"},
        {**BODY, "extra": 1},
        {**BODY, "check_ids": "dim"},
    ],
)
def test_waive_validates_its_body(make_rig: Callable[..., Rig], body: dict) -> None:
    rig, rid = halted(make_rig, fail(waivable=True))
    before = rig.client.get(f"/v1/runs/{rid}").json()
    e = err(rig.client.post(f"/v1/runs/{rid}/waive", json=body), 400, "invalid_request")
    assert e["hint"]
    assert rig.client.get(f"/v1/runs/{rid}").json() == before


def test_waive_event_streams_over_sse(live: Callable[..., Live]) -> None:
    lv = live({S.BUILD: [fail(waivable=True)]})
    rid = new_run(lv)
    lv.client.post(f"/v1/runs/{rid}/advance")
    with open_sse(lv, rid) as stream:
        next(stream)
        collect(
            stream,
            lambda m: (
                m.get("event") == "run_status"
                and json.loads(m["data"])["payload"]["status"] == "halted"
            ),
        )
        assert lv.client.post(f"/v1/runs/{rid}/waive", json=BODY).status_code == 200
        got = collect(stream, lambda m: m.get("event") == "station_waived")
    event = json.loads(got[-1]["data"])
    assert event["type"] == "station_waived" and event["station"] == "build"
    assert event["payload"]["check_ids"] == ["dim"] and event["payload"]["remaining"] == []
    assert event["seq"] == int(got[-1]["id"])
    assert [e.seq for e in lv.rig.engine.events(rid)][-1] == event["seq"]

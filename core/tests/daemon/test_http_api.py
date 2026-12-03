"""Endpoint behaviour: happy paths and error paths (API.md tables)."""

from __future__ import annotations

import hashlib
import os
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from cadai_core.contracts import StationId
from cadai_core.line.fakes import ask, boom, fail, ok

from .conftest import Rig

S = StationId


def err(resp, status: int, code: str) -> dict:
    assert resp.status_code == status, resp.text
    body = resp.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "hint"}
    assert body["error"]["code"] == code
    return body["error"]


# ----------------------------------------------------------------------- health, projects


def test_health_shape(rig: Rig) -> None:
    body = rig.client.get("/v1/health").json()
    assert body == {
        "status": "ok",
        "version": body["version"],
        "schema_version": 3,
        "ready": True,
    }


def test_project_lifecycle(rig: Rig) -> None:
    assert rig.client.get("/v1/projects").json() == {"projects": [], "corrupt": []}
    created = rig.client.post("/v1/projects", json={"name": "  Bracket  "})
    assert created.status_code == 201
    project = created.json()
    assert project["name"] == "Bracket" and project["run_ids"] == []
    assert rig.client.get(f"/v1/projects/{project['id']}").json() == project
    listed = rig.client.get("/v1/projects").json()["projects"]
    assert [p["id"] for p in listed] == [project["id"]]


@pytest.mark.parametrize("pid", ["p_" + "0" * 24, "not-an-id", "r_" + "0" * 24, "p_%2e%2e"])
def test_unknown_project_is_404(rig: Rig, pid: str) -> None:
    err(rig.client.get(f"/v1/projects/{pid}"), 404, "not_found")
    err(rig.client.post(f"/v1/projects/{pid}/runs"), 404, "not_found")


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({}, "name"),
        ({"name": ""}, "name"),
        ({"name": "x" * 201}, "name"),
        ({"name": 5}, "name"),
        ({"name": "ok", "extra": 1}, "extra"),
        ({"name": "   "}, "name"),
    ],
)
def test_create_project_validation_hints_the_field(rig: Rig, body: dict, field: str) -> None:
    e = err(rig.client.post("/v1/projects", json=body), 400, "invalid_request")
    assert field in e["message"] and field in e["hint"] and "Example" in e["hint"]


def test_create_project_rejects_bad_json_and_empty_and_huge_bodies(rig: Rig) -> None:
    err(rig.client.post("/v1/projects", content=b"{nope"), 400, "invalid_request")
    err(rig.client.post("/v1/projects"), 400, "invalid_request")
    huge = b'{"name": "' + b"a" * (2 << 20) + b'"}'
    err(rig.client.post("/v1/projects", content=huge), 400, "invalid_request")


def test_unknown_endpoint_and_wrong_method(rig: Rig) -> None:
    err(rig.client.get("/v1/nothing"), 404, "not_found")
    err(rig.client.delete("/v1/projects"), 405, "invalid_request")


# ----------------------------------------------------------------------- runs


def test_run_creation_and_reading(rig: Rig) -> None:
    pid = rig.client.post("/v1/projects", json={"name": "p"}).json()["id"]
    created = rig.client.post(f"/v1/projects/{pid}/runs")
    assert created.status_code == 201
    run = created.json()
    assert run["status"] == "idle" and len(run["stations"]) == 11
    assert rig.client.get(f"/v1/runs/{run['id']}").json() == run
    assert rig.client.get(f"/v1/projects/{pid}").json()["run_ids"] == [run["id"]]
    summary = rig.client.get(f"/v1/runs/{run['id']}/summary").json()
    assert summary["status"] == "idle" and summary["blocking"] is None
    assert summary["halted_at"] is None and summary["route"] is None
    assert summary["stations"][0] == {
        "id": "intake",
        "status": "pending",
        "attempts": 0,
        "gate_attempts": 0,
        "failed_gates": 0,
    }


@pytest.mark.parametrize("suffix", ["", "/summary", "/events", "/artifacts"])
def test_unknown_run_is_404(rig: Rig, suffix: str) -> None:
    err(rig.client.get(f"/v1/runs/r_{'0' * 24}{suffix}"), 404, "not_found")
    err(rig.client.get(f"/v1/runs/nope{suffix}"), 404, "not_found")


@pytest.mark.parametrize(
    "action", ["advance", "retry", "rerun", "answers", "cancel", "inputs", "waive"]
)
def test_actions_on_unknown_run_are_404(rig: Rig, action: str) -> None:
    body = {
        "rerun": {"station": "build"},
        "answers": {"answers": {"q": "1"}},
        "inputs": {"kind": "text", "text": "hi"},
        "waive": {"station": "build", "check_ids": ["dim"], "reason": "fine"},
    }.get(action)
    err(rig.client.post(f"/v1/runs/r_{'0' * 24}/{action}", json=body), 404, "not_found")


# ----------------------------------------------------------------------- line actions


def test_advance_returns_accepted_and_the_line_completes(rig: Rig) -> None:
    rid = rig.new_run()
    resp = rig.client.post(f"/v1/runs/{rid}/advance")
    assert resp.status_code == 202
    assert resp.json() == {"run_id": rid, "revision": 1, "status": "idle"}
    assert rig.wait(rid)["status"] == "completed"
    summary = rig.client.get(f"/v1/runs/{rid}/summary").json()
    assert summary["status"] == "completed" and summary["blocking"] is None
    assert {s["status"] for s in summary["stations"]} == {"passed"}


def test_second_mutating_call_while_running_is_409(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig(delay=0.15)
    rid = rig.new_run()
    assert rig.client.post(f"/v1/runs/{rid}/advance").status_code == 202
    for path, body in [
        ("advance", None),
        ("retry", {}),
        ("rerun", {"station": "intake"}),
        ("answers", {"answers": {"q": "1"}}),
        ("inputs", {"kind": "text", "text": "late"}),
        ("waive", {"station": "build", "check_ids": ["dim"], "reason": "fine"}),
    ]:
        e = err(rig.client.post(f"/v1/runs/{rid}/{path}", json=body), 409, "conflict")
        assert e["hint"], path
    assert rig.wait(rid, timeout=20)["status"] == "completed"


def test_racing_advances_start_exactly_one_job(make_rig: Callable[..., Rig]) -> None:
    from concurrent.futures import ThreadPoolExecutor

    rig = make_rig(delay=0.05)
    rid = rig.new_run()
    with ThreadPoolExecutor(8) as pool:
        codes = list(
            pool.map(lambda _: rig.client.post(f"/v1/runs/{rid}/advance").status_code, range(8))
        )
    assert codes.count(202) >= 1 and set(codes) <= {202, 409}
    rig.wait(rid, timeout=20)
    rig.wait_idle_worker(rid)
    # Every station ran exactly once: no double execution.
    assert all(s.call_count == 1 for s in rig.stations.values())  # type: ignore[attr-defined]


def test_cancel_returns_at_once_while_running_and_the_run_ends_cancelled(
    make_rig: Callable[..., Rig],
) -> None:
    rig = make_rig(delay=0.4)
    rid = rig.new_run()
    rig.client.post(f"/v1/runs/{rid}/advance")
    time.sleep(0.1)
    started = time.monotonic()
    resp = rig.client.post(f"/v1/runs/{rid}/cancel")
    assert time.monotonic() - started < 0.3  # the station in flight takes 0.4 s
    assert resp.status_code == 200 and resp.json()["status"] == "running"
    summary = rig.client.get(f"/v1/runs/{rid}/summary").json()
    assert summary["status"] == "running" and summary["cancelling"] is True
    final = rig.wait(rid)
    assert final["status"] == "cancelled"
    assert sum(s["status"] == "passed" for s in final["stations"]) < 11
    summary = rig.client.get(f"/v1/runs/{rid}/summary").json()
    assert summary["status"] == "cancelled" and "cancelling" not in summary


def test_cancel_idle_run_and_final_state_rejects_actions(rig: Rig) -> None:
    rid = rig.new_run()
    assert rig.client.post(f"/v1/runs/{rid}/cancel").json()["status"] == "cancelled"
    err(rig.client.post(f"/v1/runs/{rid}/advance"), 409, "conflict")
    err(rig.client.post(f"/v1/runs/{rid}/retry"), 409, "conflict")
    err(rig.client.post(f"/v1/runs/{rid}/rerun", json={"station": "build"}), 409, "conflict")


def test_conflicts_carry_a_hint_that_says_what_is_valid(
    make_rig: Callable[..., Rig],
) -> None:
    rig = make_rig({S.BUILD: [fail()]})
    rid = rig.new_run()
    e = err(rig.client.post(f"/v1/runs/{rid}/retry"), 409, "conflict")  # idle
    assert "advance" in e["hint"]
    rig.client.post(f"/v1/runs/{rid}/advance")
    rig.wait(rid)
    e = err(rig.client.post(f"/v1/runs/{rid}/advance"), 409, "conflict")  # halted at build
    assert "retry" in e["hint"] and "build" in e["hint"]
    e = err(
        rig.client.post(f"/v1/runs/{rid}/answers", json={"answers": {"q": "1"}}), 409, "conflict"
    )
    assert "retry" in e["hint"]


def test_retry_on_completed_run_is_409_and_rerun_works(rig: Rig) -> None:
    rid = rig.new_run()
    rig.client.post(f"/v1/runs/{rid}/advance")
    rig.wait(rid)
    e = err(rig.client.post(f"/v1/runs/{rid}/retry"), 409, "conflict")
    assert "rerun" in e["hint"]
    err(rig.client.post(f"/v1/runs/{rid}/advance"), 409, "conflict")
    resp = rig.client.post(f"/v1/runs/{rid}/rerun", json={"station": "build"})
    assert resp.status_code == 202 and resp.json()["status"] == "completed"
    deadline = time.monotonic() + 5
    while rig.client.get(f"/v1/runs/{rid}/summary").json()["stations"][3]["attempts"] < 2:
        assert time.monotonic() < deadline
        time.sleep(0.01)
    assert rig.wait(rid)["status"] == "completed"


def test_retry_validation_and_engine_conflicts(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig({S.BUILD: [fail(), ok()]})
    rid = rig.new_run()
    rig.client.post(f"/v1/runs/{rid}/advance")
    rig.wait(rid)
    e = err(
        rig.client.post(f"/v1/runs/{rid}/retry", json={"station": "warp"}), 400, "invalid_request"
    )
    assert "station" in e["message"]
    err(rig.client.post(f"/v1/runs/{rid}/retry", json={"station": "slice"}), 409, "conflict")
    err(rig.client.post(f"/v1/runs/{rid}/retry", json={"junk": 1}), 400, "invalid_request")
    assert rig.client.post(f"/v1/runs/{rid}/retry", json={"station": "analysis"}).status_code == 202
    assert rig.wait(rid)["status"] == "completed"


def test_rerun_requires_a_valid_station(rig: Rig) -> None:
    rid = rig.new_run()
    err(rig.client.post(f"/v1/runs/{rid}/rerun"), 400, "invalid_request")
    err(rig.client.post(f"/v1/runs/{rid}/rerun", json={"station": None}), 400, "invalid_request")
    e = err(
        rig.client.post(f"/v1/runs/{rid}/rerun", json={"station": "bogus"}), 400, "invalid_request"
    )
    assert "station" in e["hint"]


def test_attempt_limit_is_429(make_rig: Callable[..., Rig]) -> None:
    from cadai_core.contracts import LinePolicy

    rig = make_rig({S.BUILD: [fail()]}, policy=LinePolicy(max_attempts_per_station=2))
    rid = rig.new_run()
    rig.client.post(f"/v1/runs/{rid}/advance")
    rig.wait(rid)
    rig.wait_idle_worker(rid)
    assert rig.client.post(f"/v1/runs/{rid}/retry").status_code == 202
    rig.wait(rid)
    rig.wait_idle_worker(rid)
    e = err(rig.client.post(f"/v1/runs/{rid}/retry"), 429, "attempt_limit")
    assert "attempts" in e["message"]
    assert len(rig.engine.get(rid).station(S.BUILD).attempts) == 2


def test_missing_station_implementation_is_a_safe_500(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig()
    rig.engine._stations.pop(S.SLICE)
    rid = rig.new_run()
    e = err(rig.client.post(f"/v1/runs/{rid}/advance"), 500, "internal")
    assert "slice" in e["message"]
    rig.wait_idle_worker(rid)


def test_unexpected_exceptions_become_internal_errors(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig()

    def explode(*_a: object) -> None:
        raise RuntimeError("secret internals /etc/passwd")

    rig.store.list_projects = explode  # type: ignore[method-assign]
    e = err(rig.client.get("/v1/projects"), 500, "internal")
    assert "secret" not in e["message"] and e["hint"] is None


def test_station_crash_shows_up_in_summary_error(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig({S.ANALYSIS: [boom("kaboom")]})
    rid = rig.new_run()
    rig.client.post(f"/v1/runs/{rid}/advance")
    rig.wait(rid)
    blocking = rig.client.get(f"/v1/runs/{rid}/summary").json()["blocking"]
    assert blocking["station"] == "analysis" and "kaboom" in blocking["error"]
    assert blocking["checks"] == [] and "kaboom" in blocking["summary"]


def test_answers_validation(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig({S.ANALYSIS: [ask("wall")]})
    rid = rig.new_run()
    rig.client.post(f"/v1/runs/{rid}/advance")
    assert rig.wait(rid)["status"] == "waiting_user"
    err(rig.client.post(f"/v1/runs/{rid}/answers", json={"answers": {}}), 400, "invalid_request")
    err(
        rig.client.post(f"/v1/runs/{rid}/answers", json={"answers": {"wall": 2}}),
        400,
        "invalid_request",
    )
    e = err(
        rig.client.post(f"/v1/runs/{rid}/answers", json={"answers": {"nope": "1"}}),
        400,
        "invalid_request",
    )
    assert "wall" in e["hint"]
    err(rig.client.post(f"/v1/runs/{rid}/retry"), 409, "conflict")
    err(rig.client.post(f"/v1/runs/{rid}/advance"), 409, "conflict")


# ----------------------------------------------------------------------- artifacts


def _artifact_rig(make_rig: Callable[..., Rig]) -> tuple[Rig, str]:
    rig = make_rig(
        {
            S.BUILD: [ok(artifacts=["part.stl", "notes.txt"])],
            S.NUMERIC_VERIFY: [fail(artifacts=["v.json"]), ok(artifacts=["v.json"])],
        }
    )
    rid = rig.new_run()
    rig.client.post(f"/v1/runs/{rid}/advance")
    rig.wait(rid)
    rig.client.post(f"/v1/runs/{rid}/retry")
    assert rig.wait(rid)["status"] == "completed"
    return rig, rid


def test_artifact_listing_filters(make_rig: Callable[..., Rig]) -> None:
    rig, rid = _artifact_rig(make_rig)
    everything = rig.client.get(f"/v1/runs/{rid}/artifacts").json()["artifacts"]
    assert len(everything) == 4  # 2 build + v.json twice
    current = rig.client.get(f"/v1/runs/{rid}/artifacts", params={"current": "true"})
    assert len(current.json()["artifacts"]) == 3  # first v.json was superseded
    by_station = rig.client.get(f"/v1/runs/{rid}/artifacts", params={"station": "build"})
    assert {a["station"] for a in by_station.json()["artifacts"]} == {"build"}
    by_kind = rig.client.get(f"/v1/runs/{rid}/artifacts", params={"kind": "report"})
    assert len(by_kind.json()["artifacts"]) == 4
    assert rig.client.get(f"/v1/runs/{rid}/artifacts", params={"kind": "stl"}).json() == {
        "artifacts": []
    }
    for params in ({"kind": "bogus"}, {"station": "bogus"}, {"current": "maybe"}):
        err(rig.client.get(f"/v1/runs/{rid}/artifacts", params=params), 400, "invalid_request")


def test_artifact_content_bytes_type_and_etag(make_rig: Callable[..., Rig]) -> None:
    rig, rid = _artifact_rig(make_rig)
    arts = rig.client.get(f"/v1/runs/{rid}/artifacts", params={"station": "build"}).json()
    by_name = {a["path"].rsplit("/", 1)[-1]: a for a in arts["artifacts"]}
    stl = by_name["part.stl"]
    resp = rig.client.get(f"/v1/runs/{rid}/artifacts/{stl['id']}/content")
    assert resp.status_code == 200
    assert resp.content == b"build:1:part.stl"
    assert resp.headers["content-type"] == "model/stl"
    assert resp.headers["etag"] == f'"{stl["sha256"]}"'
    assert stl["sha256"] == hashlib.sha256(resp.content).hexdigest()
    assert resp.headers["x-content-type-options"] == "nosniff"
    again = rig.client.get(
        f"/v1/runs/{rid}/artifacts/{stl['id']}/content",
        headers={"If-None-Match": resp.headers["etag"]},
    )
    assert again.status_code == 304 and again.content == b""
    txt = rig.client.get(f"/v1/runs/{rid}/artifacts/{by_name['notes.txt']['id']}/content")
    assert txt.headers["content-type"].startswith("text/plain")


def test_artifact_content_only_by_known_id(make_rig: Callable[..., Rig]) -> None:
    rig, rid = _artifact_rig(make_rig)
    other = rig.new_run()
    aid = rig.client.get(f"/v1/runs/{rid}/artifacts").json()["artifacts"][0]["id"]
    err(rig.client.get(f"/v1/runs/{other}/artifacts/{aid}/content"), 404, "not_found")
    for bad in [
        "a_" + "0" * 24,
        "..",
        "%2e%2e%2f%2e%2e%2fdaemon.json",
        "run.json",
        "../../../../etc/passwd",
        "a_%00",
    ]:
        resp = rig.client.get(f"/v1/runs/{rid}/artifacts/{bad}/content")
        assert resp.status_code == 404, bad
        assert "root:" not in resp.text


def test_artifact_whose_manifest_path_escapes_via_symlink_is_not_served(
    make_rig: Callable[..., Rig],
) -> None:
    rig, rid = _artifact_rig(make_rig)
    secret = rig.data_dir.parent / "secret.txt"
    secret.write_text("TOP SECRET")
    run_dir = rig.store.run_dir(rid)
    os.symlink(secret, run_dir / "link.txt")
    import json

    manifest = json.loads((run_dir / "artifacts.json").read_text())
    victim_id, victim = next(iter(manifest.items()))
    victim["path"] = "link.txt"
    (run_dir / "artifacts.json").write_text(json.dumps(manifest))
    resp = rig.client.get(f"/v1/runs/{rid}/artifacts/{victim_id}/content")
    assert resp.status_code == 404 and "SECRET" not in resp.text


# ----------------------------------------------------------------------- inputs


def test_text_input_becomes_an_intake_artifact(rig: Rig) -> None:
    rid = rig.new_run()
    resp = rig.client.post(f"/v1/runs/{rid}/inputs", json={"kind": "text", "text": "a bracket"})
    assert resp.status_code == 201
    input_id = resp.json()["input_id"]
    arts = rig.client.get(f"/v1/runs/{rid}/artifacts", params={"station": "intake"}).json()
    assert [a["id"] for a in arts["artifacts"]] == [input_id]
    assert arts["artifacts"][0]["kind"] == "input_text"
    content = rig.client.get(f"/v1/runs/{rid}/artifacts/{input_id}/content")
    assert content.text == "a bracket"


def test_file_inputs_are_copied_into_the_run_directory(rig: Rig, tmp_path: Path) -> None:
    rid = rig.new_run()
    photo = tmp_path / "outside" / "photo one.PNG"
    photo.parent.mkdir()
    photo.write_bytes(b"\x89PNG\r\n\x1a\n-fake")
    doc = tmp_path / "outside" / "spec.pdf"
    doc.write_bytes(b"%PDF")
    img = rig.client.post(f"/v1/runs/{rid}/inputs", json={"kind": "image", "path": str(photo)})
    fil = rig.client.post(f"/v1/runs/{rid}/inputs", json={"kind": "file", "path": str(doc)})
    assert img.status_code == fil.status_code == 201
    photo.unlink()  # the copy must not depend on the original
    got = rig.client.get(f"/v1/runs/{rid}/artifacts/{img.json()['input_id']}/content")
    assert got.content == b"\x89PNG\r\n\x1a\n-fake" and got.headers["content-type"] == "image/png"
    arts = rig.client.get(f"/v1/runs/{rid}/artifacts", params={"current": "true"}).json()
    assert {a["kind"] for a in arts["artifacts"]} == {"input_image", "input_file"}
    for a in arts["artifacts"]:
        assert (rig.store.run_dir(rid) / a["path"]).is_file()
        assert a["path"].startswith("inputs/") and " " not in a["path"]


def test_input_path_rejections(rig: Rig, tmp_path: Path) -> None:
    rid = rig.new_run()
    outside = tmp_path / "ok.txt"
    outside.write_text("x")
    inside_run = rig.store.run_dir(rid) / "run.json"
    link = tmp_path / "link.txt"
    os.symlink(rig.data_dir / "projects", link)  # symlink into the data dir
    cases = {
        "relative": "photo.png",
        "dotdot": f"{tmp_path}/../{tmp_path.name}/ok.txt",
        "missing": str(tmp_path / "nope.txt"),
        "directory": str(tmp_path),
        "run json": str(inside_run),
        "data dir symlink": str(link),
        "nul": str(outside) + "\0",
    }
    for name, path in cases.items():
        resp = rig.client.post(f"/v1/runs/{rid}/inputs", json={"kind": "file", "path": path})
        e = err(resp, 400, "invalid_request")
        assert "path" in e["hint"], name
    e = err(
        rig.client.post(f"/v1/runs/{rid}/inputs", json={"kind": "image", "path": str(outside)}),
        400,
        "invalid_request",
    )
    assert "image" in e["message"]
    assert not (rig.store.run_dir(rid) / "inputs").exists()


def test_the_gate_file_cannot_be_read_back_as_an_input(rig: Rig) -> None:
    gate = rig.data_dir / "daemon.json"
    gate.write_text('{"token": "leak"}')
    rid = rig.new_run()
    resp = rig.client.post(f"/v1/runs/{rid}/inputs", json={"kind": "file", "path": str(gate)})
    err(resp, 400, "invalid_request")


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"kind": "text"},
        {"kind": "text", "text": ""},
        {"kind": "image"},
        {"kind": "video", "path": "/x"},
        {"kind": "text", "text": "x", "path": "/x"},
        {"kind": "file", "text": "x"},
    ],
)
def test_input_body_validation(rig: Rig, body: dict) -> None:
    rid = rig.new_run()
    e = err(rig.client.post(f"/v1/runs/{rid}/inputs", json=body), 400, "invalid_request")
    assert "Example" in e["hint"]


def test_inputs_are_closed_once_intake_has_passed(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig({S.BUILD: [fail()]})
    rid = rig.new_run()
    rig.client.post(f"/v1/runs/{rid}/advance")
    rig.wait(rid)
    rig.wait_idle_worker(rid)
    e = err(
        rig.client.post(f"/v1/runs/{rid}/inputs", json={"kind": "text", "text": "late"}),
        409,
        "conflict",
    )
    assert "intake" in e["message"]


def test_inputs_stay_open_while_intake_failed_and_survive_a_retry(
    make_rig: Callable[..., Rig],
) -> None:
    rig = make_rig({S.INTAKE: [fail(), ok()]})
    rid = rig.new_run()
    rig.client.post(f"/v1/runs/{rid}/advance")
    rig.wait(rid)
    rig.wait_idle_worker(rid)
    added = rig.client.post(f"/v1/runs/{rid}/inputs", json={"kind": "text", "text": "more"})
    assert added.status_code == 201
    rig.client.post(f"/v1/runs/{rid}/retry")
    assert rig.wait(rid)["status"] == "completed"
    current = rig.client.get(f"/v1/runs/{rid}/artifacts", params={"current": "true"}).json()
    assert added.json()["input_id"] in [a["id"] for a in current["artifacts"]]


def test_input_size_limit(make_rig: Callable[..., Rig], tmp_path: Path) -> None:
    rig = make_rig(input_max_bytes=10)
    rid = rig.new_run()
    big = tmp_path / "big.txt"
    big.write_bytes(b"x" * 11)
    err(
        rig.client.post(f"/v1/runs/{rid}/inputs", json={"kind": "file", "path": str(big)}),
        400,
        "invalid_request",
    )


def test_inputs_added_over_http_are_visible_to_stations_through_ctx_inputs(
    make_rig: Callable[..., Rig], tmp_path: Path
) -> None:
    from cadai_core.contracts import Check, CheckStatus, GateResult, StationOutcome
    from cadai_core.line.api import Station, StationContext

    class Reader(Station):
        id = S.ANALYSIS

        def __init__(self) -> None:
            self.seen: list[tuple[str, str]] = []

        def run(self, ctx: StationContext) -> StationOutcome:
            self.seen = [(a.kind.value, ctx.artifact_path(a).read_text()) for a in ctx.inputs()]
            gate = GateResult(
                checks=(Check(id="ok", label="ok", status=CheckStatus.PASSED),), summary="read"
            )
            return StationOutcome(gate=gate)

    reader = Reader()
    rig = make_rig(extra={S.ANALYSIS: reader})
    rid = rig.new_run()
    note = tmp_path / "note.txt"
    note.write_text("from a file")
    assert (
        rig.client.post(
            f"/v1/runs/{rid}/inputs", json={"kind": "text", "text": "a bracket"}
        ).status_code
        == 201
    )
    assert (
        rig.client.post(
            f"/v1/runs/{rid}/inputs", json={"kind": "file", "path": str(note)}
        ).status_code
        == 201
    )
    rig.client.post(f"/v1/runs/{rid}/advance")
    assert rig.wait(rid)["status"] == "completed"
    assert reader.seen == [("input_text", "a bracket"), ("input_file", "from a file")]


def test_cancel_is_not_queued_behind_busy_line_workers(make_rig: Callable[..., Rig]) -> None:
    """Cancel used to share the line workers' pool: with every worker busy it waited its turn."""
    rig = make_rig(delay=0.5, max_workers=1)
    busy, idle = rig.new_run(), rig.new_run()
    assert rig.client.post(f"/v1/runs/{busy}/advance").status_code == 202  # takes the only worker
    time.sleep(0.1)
    started = time.monotonic()
    resp = rig.client.post(f"/v1/runs/{idle}/cancel")
    assert resp.status_code == 200 and resp.json()["status"] == "cancelled"
    assert time.monotonic() - started < 0.4
    rig.client.post(f"/v1/runs/{busy}/cancel")
    assert rig.wait(busy)["status"] == "cancelled"

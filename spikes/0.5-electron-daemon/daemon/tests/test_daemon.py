import io
import json
import re
import socket
import subprocess
import sys

import httpx
import trimesh

from cadai_daemon.model import EXPECTED_VOLUME
from cadai_daemon.pipeline import STATION_NAMES

from conftest import ALLOWED_ORIGIN, read_sse


def station_updates(events):
    return [(e["station"]["index"], e["station"]["status"]) for e in events if e["type"] == "station"]


def test_handshake_line_and_health(daemon, client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert len(daemon.token) >= 32


def test_two_daemons_pick_different_ports_and_tokens(daemon):
    other = subprocess.Popen([sys.executable, "-m", "cadai_daemon"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        info = json.loads(other.stdout.readline())
        assert f"http://127.0.0.1:{info['port']}" != daemon.base
        assert info["token"] != daemon.token
    finally:
        other.kill()
        other.wait()


def test_listens_on_loopback_only(daemon):
    port = int(daemon.base.rsplit(":", 1)[1])
    assert socket.getaddrinfo("127.0.0.1", port)
    # The listening socket is bound to 127.0.0.1; a non-loopback address must not accept.
    for addr in {a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)} - {"127.0.0.1"}:
        try:
            with socket.create_connection((addr, port), timeout=1):
                raise AssertionError(f"daemon reachable on {addr}")
        except OSError:
            pass


def test_rejects_missing_or_wrong_token(daemon):
    for headers in ({}, {"Authorization": "Bearer nope"}, {"Authorization": f"Basic {daemon.token}"}):
        for method, path in (("GET", "/health"), ("POST", "/runs"), ("GET", "/runs/x/events")):
            r = httpx.request(method, daemon.base + path, headers=headers, timeout=30)
            assert r.status_code == 401, (method, path, headers)


def test_rejects_wrong_origin_even_with_valid_token(daemon):
    r = httpx.get(daemon.base + "/health", headers={**daemon.auth, "Origin": "https://evil.example"}, timeout=30)
    assert r.status_code == 403
    r = httpx.get(daemon.base + "/health", headers={**daemon.auth, "Origin": "null"}, timeout=30)
    assert r.status_code == 403


def test_accepts_allowed_origin_with_cors_headers(daemon):
    r = httpx.get(daemon.base + "/health", headers={**daemon.auth, "Origin": ALLOWED_ORIGIN}, timeout=30)
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == ALLOWED_ORIGIN
    pre = httpx.options(
        daemon.base + "/runs",
        headers={"Origin": ALLOWED_ORIGIN, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"},
        timeout=30,
    )
    assert pre.status_code == 200
    assert pre.headers["access-control-allow-origin"] == ALLOWED_ORIGIN


def test_rejects_foreign_host_header(daemon):
    r = httpx.get(daemon.base + "/health", headers={**daemon.auth, "Host": "attacker.example"}, timeout=30)
    assert r.status_code == 403


def test_sse_events_are_ordered_for_a_clean_run(client):
    run_id = client.post("/runs", json={"delay": 0.01}).json()["id"]
    events = read_sse(client, run_id, until=lambda ev: ev[-1]["type"] == "run" and ev[-1]["run_status"] == "completed")
    assert [e["seq"] for e in events] == list(range(len(events)))
    expected = []
    for i in range(1, len(STATION_NAMES) + 1):
        expected += [(i, "running"), (i, "passed")]
    assert station_updates(events) == expected
    assert client.get(f"/runs/{run_id}").json()["status"] == "completed"


def test_sse_replays_with_last_event_id(client):
    run_id = client.post("/runs", json={"delay": 0.0}).json()["id"]
    all_events = read_sse(client, run_id, until=lambda ev: ev[-1]["run_status"] == "completed")
    with client.stream("GET", f"/runs/{run_id}/events", headers={"Last-Event-ID": "5"}) as resp:
        first = next(l for l in resp.iter_lines() if l.startswith("id: "))
    assert first == f"id: {all_events[6]['seq']}"


def test_failed_station_stops_line_then_retry_completes(client):
    run_id = client.post("/runs", json={"fail_at": 5, "delay": 0.01}).json()["id"]
    events = read_sse(client, run_id, until=lambda ev: ev[-1]["type"] == "run" and ev[-1]["run_status"] == "failed")
    updates = station_updates(events)
    assert updates[-1] == (5, "failed")
    assert all(i <= 5 for i, _ in updates), "no station after the failed one may run"

    snap = client.get(f"/runs/{run_id}").json()
    statuses = [s["status"] for s in snap["stations"]]
    assert statuses == ["passed"] * 4 + ["failed"] + ["pending"] * 6
    assert snap["stations"][4]["reason"]
    assert snap["status"] == "failed"

    r = client.post(f"/runs/{run_id}/retry")
    assert r.status_code == 200
    resumed = read_sse(client, run_id, until=lambda ev: ev[-1]["type"] == "run" and ev[-1]["run_status"] == "completed")
    after_retry = station_updates(resumed[len(events):])
    assert after_retry[0] == (5, "running"), "retry resumes at the failed station, earlier evidence is kept"
    assert {i for i, _ in after_retry} == set(range(5, 12))
    final = client.get(f"/runs/{run_id}").json()
    assert final["status"] == "completed"
    assert [s["status"] for s in final["stations"]] == ["passed"] * 11
    assert final["attempt"] == 2


def test_retry_only_allowed_when_failed(client):
    run_id = client.post("/runs", json={"delay": 0.0}).json()["id"]
    read_sse(client, run_id, until=lambda ev: ev[-1]["run_status"] == "completed")
    assert client.post(f"/runs/{run_id}/retry").status_code == 409
    assert client.post("/runs/unknown/retry").status_code == 404


def test_invalid_fail_at_is_rejected(client):
    assert client.post("/runs", json={"fail_at": 12}).status_code == 422
    assert client.post("/runs", json={"fail_at": 0}).status_code == 422


def test_model_glb_is_valid_and_matches_analytic_volume(client):
    run_id = client.post("/runs", json={"fail_at": 5, "delay": 0.0}).json()["id"]
    read_sse(client, run_id, until=lambda ev: ev[-1]["run_status"] == "failed")
    r = client.get(f"/runs/{run_id}/model.glb")  # station 4 passed, so the model exists even though 5 failed
    assert r.status_code == 200
    assert r.headers["content-type"] == "model/gltf-binary"
    assert r.content[:4] == b"glTF"

    scene = trimesh.load(io.BytesIO(r.content), file_type="glb")
    mesh = scene.to_geometry()
    assert mesh.is_watertight
    assert abs(mesh.volume - EXPECTED_VOLUME) / EXPECTED_VOLUME < 0.005
    extents = sorted(mesh.extents)
    assert [round(x, 3) for x in extents] == [10.0, 30.0, 40.0]


def test_model_not_available_before_production_station(client):
    run_id = client.post("/runs", json={"fail_at": 2, "delay": 0.0}).json()["id"]
    read_sse(client, run_id, until=lambda ev: ev[-1]["run_status"] == "failed")
    assert client.get(f"/runs/{run_id}/model.glb").status_code == 409

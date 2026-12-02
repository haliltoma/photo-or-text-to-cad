"""Host, Origin, token, CORS and secrecy (API.md, "Security")."""

from __future__ import annotations

import logging
from collections.abc import Callable

import pytest

from cadai_core.daemon import security

from .conftest import PORT, TOKEN, Rig

ENDPOINTS = [
    ("GET", "/v1/projects"), ("POST", "/v1/projects"), ("GET", "/v1/projects/p_x"),
    ("POST", "/v1/projects/p_x/runs"), ("GET", "/v1/runs/r_x"), ("GET", "/v1/runs/r_x/summary"),
    ("POST", "/v1/runs/r_x/inputs"), ("POST", "/v1/runs/r_x/advance"),
    ("POST", "/v1/runs/r_x/retry"), ("POST", "/v1/runs/r_x/rerun"),
    ("POST", "/v1/runs/r_x/answers"), ("POST", "/v1/runs/r_x/cancel"),
    ("GET", "/v1/runs/r_x/events"), ("GET", "/v1/runs/r_x/artifacts"),
    ("GET", "/v1/runs/r_x/artifacts/a_x/content"), ("GET", "/v1/nonexistent"),
]


def code(resp) -> str:
    return resp.json()["error"]["code"]


@pytest.mark.parametrize(("method", "path"), ENDPOINTS)
def test_every_endpoint_needs_the_token(rig: Rig, method: str, path: str) -> None:
    resp = rig.anon().request(method, path)
    assert resp.status_code == 401 and code(resp) == "unauthorized"
    assert resp.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "header",
    ["Bearer wrong", "Bearer ", "Bearer", f"Basic {TOKEN}", TOKEN, f"Bearer {TOKEN}x",
     f"Bearer {TOKEN[:-1]}", f"Bearer  {TOKEN}", "Bearer é"],
)
def test_wrong_tokens_are_401(rig: Rig, header: str) -> None:
    resp = rig.anon().get("/v1/projects", headers={"Authorization": header.encode("latin-1")})
    assert resp.status_code == 401


def test_token_in_url_is_not_accepted(rig: Rig) -> None:
    assert rig.anon().get(f"/v1/projects?token={TOKEN}").status_code == 401


def test_correct_token_is_case_insensitive_on_scheme_only(rig: Rig) -> None:
    ok = rig.anon().get("/v1/projects", headers={"Authorization": f"bearer {TOKEN}"})
    assert ok.status_code == 200
    bad = rig.anon().get("/v1/projects", headers={"Authorization": f"Bearer {TOKEN.lower()}"})
    assert bad.status_code == 401


def test_token_is_compared_in_constant_time(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[bytes, bytes]] = []
    real = security.hmac.compare_digest

    def spy(a: bytes, b: bytes) -> bool:
        calls.append((a, b))
        return real(a, b)

    monkeypatch.setattr(security.hmac, "compare_digest", spy)
    rig.anon().get("/v1/projects", headers={"Authorization": "Bearer guess"})
    rig.anon().get("/v1/projects")  # missing header: still compared
    rig.client.get("/v1/projects")
    assert [a for a, _ in calls] == [b"guess", b"", TOKEN.encode()]
    assert all(b == TOKEN.encode() for _, b in calls)


def test_health_needs_no_token_but_does_not_leak(rig: Rig) -> None:
    resp = rig.anon().get("/v1/health")
    assert resp.status_code == 200 and TOKEN not in resp.text
    assert set(resp.json()) == {"status", "version", "schema_version", "ready"}


@pytest.mark.parametrize(
    "host",
    ["evil.example", f"evil.example:{PORT}", "127.0.0.1", "localhost", f"127.0.0.1:{PORT + 1}",
     f"127.0.0.1.evil.example:{PORT}", f"[::1]:{PORT}", ""],
)
def test_bad_host_is_403_even_with_the_token_and_on_health(rig: Rig, host: str) -> None:
    for path in ("/v1/health", "/v1/projects"):
        resp = rig.client.get(path, headers={"Host": host})
        assert resp.status_code == 403 and code(resp) == "forbidden", (path, host)


@pytest.mark.parametrize("host", [f"127.0.0.1:{PORT}", f"localhost:{PORT}"])
def test_both_loopback_names_are_accepted(rig: Rig, host: str) -> None:
    assert rig.client.get("/v1/projects", headers={"Host": host}).status_code == 200


def test_host_is_checked_before_the_token(rig: Rig) -> None:
    assert rig.anon().get("/v1/projects", headers={"Host": "evil"}).status_code == 403


@pytest.mark.parametrize("origin", ["null", "https://evil.example", "app://other",
                                    "http://localhost:5173", "app://cadai/", "APP://CADAI"])
def test_foreign_origin_is_403(rig: Rig, origin: str) -> None:
    for path in ("/v1/health", "/v1/projects"):
        resp = rig.client.get(path, headers={"Origin": origin})
        assert resp.status_code == 403 and code(resp) == "forbidden"
        assert "access-control-allow-origin" not in resp.headers


def test_origin_is_checked_before_the_token(rig: Rig) -> None:
    resp = rig.anon().get("/v1/projects", headers={"Origin": "https://evil.example"})
    assert resp.status_code == 403


def test_allowed_origin_passes_and_is_reflected(rig: Rig) -> None:
    resp = rig.client.get("/v1/projects", headers={"Origin": "app://cadai"})
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "app://cadai"
    assert "origin" in resp.headers["vary"].lower()
    assert rig.client.get("/v1/projects").headers.get("access-control-allow-origin") is None


def test_errors_carry_cors_headers_for_allowed_origins(rig: Rig) -> None:
    resp = rig.anon().get("/v1/projects", headers={"Origin": "app://cadai"})
    assert resp.status_code == 401
    assert resp.headers["access-control-allow-origin"] == "app://cadai"
    resp = rig.client.get("/v1/runs/r_" + "0" * 24, headers={"Origin": "app://cadai"})
    assert resp.status_code == 404
    assert resp.headers["access-control-allow-origin"] == "app://cadai"


def test_dev_origin_only_when_configured(make_rig: Callable[..., Rig]) -> None:
    dev = "http://localhost:5173"
    assert make_rig().client.get("/v1/projects", headers={"Origin": dev}).status_code == 403
    rig = make_rig(allowed_origins=("app://cadai", dev))
    resp = rig.client.get("/v1/projects", headers={"Origin": dev})
    assert resp.status_code == 200 and resp.headers["access-control-allow-origin"] == dev


def test_preflight(rig: Rig) -> None:
    ask = {"Origin": "app://cadai", "Access-Control-Request-Method": "POST",
           "Access-Control-Request-Headers": "authorization,content-type"}
    resp = rig.anon().options("/v1/projects", headers=ask)  # no token on preflights
    assert resp.status_code == 204
    assert resp.headers["access-control-allow-origin"] == "app://cadai"
    allowed = resp.headers["access-control-allow-headers"].lower()
    assert all(h in allowed for h in ("authorization", "content-type", "last-event-id"))
    bad = rig.anon().options("/v1/projects", headers={**ask, "Origin": "https://evil.example"})
    assert bad.status_code == 403 and "access-control-allow-origin" not in bad.headers
    wrong_host = rig.anon().options("/v1/projects", headers={**ask, "Host": "evil"})
    assert wrong_host.status_code == 403


def test_token_never_appears_in_bodies_or_logs(
    make_rig: Callable[..., Rig], caplog: pytest.LogCaptureFixture
) -> None:
    rig = make_rig()
    caplog.set_level(logging.DEBUG)
    attacker = "ATTACKER-GUESS-1234567890"

    def boom(*_a: object) -> None:
        raise RuntimeError("internal failure")

    bodies = []
    for path in ("/v1/projects", "/v1/health", "/v1/nonexistent"):
        bodies.append(rig.anon(Authorization=f"Bearer {attacker}").get(path).text)
        bodies.append(rig.client.get(path).text)
    bodies.append(rig.client.get("/v1/projects", headers={"Host": "evil"}).text)
    bodies.append(rig.client.get("/v1/projects", headers={"Origin": "null"}).text)
    bodies.append(rig.client.post("/v1/projects", content=b"{bad").text)
    rig.store.list_projects = boom  # type: ignore[method-assign]
    bodies.append(rig.client.get("/v1/projects").text)
    log_text = "\n".join(r.getMessage() + str(r.exc_text) for r in caplog.records)
    assert "internal failure" in log_text  # the 500 was logged...
    for secret in (TOKEN, attacker):
        assert all(secret not in b for b in bodies)
        assert secret not in log_text  # ...without any secret


def test_create_app_rejects_a_short_token(rig: Rig) -> None:
    from cadai_core.daemon import create_app

    with pytest.raises(ValueError, match="token"):
        create_app(rig.store, rig.engine, "short", PORT)

"""One rule for every endpoint that records the USER's decision (daemon/user_decisions.py).

The table is walked, not recalled: every endpoint in it refuses the MCP client with 403, every
mutating route of the app is either in it or explained in ``NOT_DECISIONS``, and the decision
key (``--decision-key required``) is demanded of each of them.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from cadai_core.daemon.user_decisions import (
    BY_KEY,
    DECISION_KEY_HEADER,
    NOT_DECISIONS,
    USER_ONLY,
    UserOnly,
)

from .conftest import Rig

MCP = {"X-Cadai-Client": "mcp"}
KEY = "K" * 43


def call(rig: Rig, ep: UserOnly, rid: str, headers: dict[str, str] | None = None):
    path = ep.route.replace("{rid}", rid)
    return rig.client.request(ep.method, path, json=ep.sample_body, headers=headers or {})


@pytest.fixture
def run(rig: Rig) -> str:
    return rig.new_run()


@pytest.mark.parametrize("ep", USER_ONLY, ids=[e.key for e in USER_ONLY])
def test_every_user_decision_endpoint_refuses_the_mcp_client(
    rig: Rig, run: str, ep: UserOnly
) -> None:
    resp = call(rig, ep, run, MCP)
    assert resp.status_code == 403, (ep.key, resp.text)
    err = resp.json()["error"]
    assert err["code"] == "forbidden" and "this decision is the user's" in err["message"]
    assert "then STOP" in err["hint"]


@pytest.mark.parametrize("ep", USER_ONLY, ids=[e.key for e in USER_ONLY])
def test_the_mcp_header_is_refused_whatever_its_case_or_spacing(
    rig: Rig, run: str, ep: UserOnly
) -> None:
    for value in ("MCP", " mcp ", "Mcp"):
        assert call(rig, ep, run, {"X-Cadai-Client": value}).status_code == 403


def mutating_routes(rig: Rig) -> set[tuple[str, str]]:
    out = set()
    for route in rig.app.routes:
        for method in getattr(route, "methods", None) or ():
            if method in ("POST", "PUT", "PATCH", "DELETE"):
                out.add((method, route.path))
    return out


def test_every_mutating_route_is_a_listed_user_decision_or_explained(rig: Rig) -> None:
    listed = {(e.method, e.route) for e in USER_ONLY}
    explained = set(NOT_DECISIONS)
    assert not listed & explained
    unknown = mutating_routes(rig) - listed - explained
    assert not unknown, f"classify these as a user decision or not: {sorted(unknown)}"
    assert listed <= mutating_routes(rig), "a listed endpoint no longer exists"


def test_the_table_has_the_decisions_the_review_named() -> None:
    assert {"answers", "waive", "settings", "allowed_folders", "print_setup", "calibration",
            "options"} <= set(BY_KEY)  # fmt: skip


def test_the_app_without_the_mcp_header_is_not_refused(rig: Rig, run: str) -> None:
    for key in ("settings", "allowed_folders", "options"):
        assert call(rig, BY_KEY[key], run).status_code == 200, key


def test_relay_mode_hands_answers_and_waivers_through_but_not_settings(
    make_rig: Callable[..., Rig],
) -> None:
    rig = make_rig(human_decisions="relay")
    rid = rig.new_run()
    for key in ("answers", "waive"):
        assert call(rig, BY_KEY[key], rid, MCP).status_code != 403, key  # the run says why not
    for key in ("settings", "allowed_folders", "options"):
        assert call(rig, BY_KEY[key], rid, MCP).status_code == 403, key


def test_a_print_setup_proposal_is_the_ais_to_make(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig()
    proposal = {**BY_KEY["print_setup"].sample_body, "confirmed": False}
    resp = rig.client.put("/v1/print/setup", json=proposal, headers=MCP)
    assert resp.status_code != 403  # 503 here: no print environment; the point is not 403


# =========================================================================== the decision key


@pytest.fixture
def keyed(make_rig: Callable[..., Rig]) -> Rig:
    return make_rig(decision_key_mode="required", decision_key=KEY)


@pytest.mark.parametrize("ep", USER_ONLY, ids=[e.key for e in USER_ONLY])
def test_with_the_key_required_no_key_means_no_decision(keyed: Rig, ep: UserOnly) -> None:
    rid = keyed.new_run()
    resp = call(keyed, ep, rid)
    assert resp.status_code == 403, (ep.key, resp.text)
    err = resp.json()["error"]
    assert err["code"] == "decision_key_required"
    assert "karar verilemez" in err["message"] and "restart the daemon" in err["hint"]


@pytest.mark.parametrize("ep", USER_ONLY, ids=[e.key for e in USER_ONLY])
def test_with_the_key_required_the_right_key_decides(keyed: Rig, ep: UserOnly) -> None:
    rid = keyed.new_run()
    resp = call(keyed, ep, rid, {DECISION_KEY_HEADER: KEY})
    assert resp.status_code != 403, (ep.key, resp.text)


@pytest.mark.parametrize("ep", USER_ONLY, ids=[e.key for e in USER_ONLY])
def test_the_mcp_header_wins_even_with_the_right_key(keyed: Rig, ep: UserOnly) -> None:
    rid = keyed.new_run()
    resp = call(keyed, ep, rid, {**MCP, DECISION_KEY_HEADER: KEY})
    assert resp.status_code == 403 and resp.json()["error"]["code"] == "forbidden"


def test_a_wrong_key_is_refused_in_both_modes(keyed: Rig, rig: Rig) -> None:
    for r in (keyed, rig):
        resp = r.client.put(
            "/v1/settings", json={"human_decisions": "relay"}, headers={DECISION_KEY_HEADER: "no"}
        )
        assert resp.status_code == 403 and resp.json()["error"]["code"] == "forbidden"


def test_the_optional_mode_asks_for_the_key_only_when_it_is_sent(rig: Rig) -> None:
    assert rig.client.get("/v1/settings").json()["decision_key"] == "optional"
    ok = rig.client.put("/v1/settings", json={"human_decisions": "app_only"})
    assert ok.status_code == 200


def test_the_key_is_never_in_a_response_or_a_listing(keyed: Rig) -> None:
    rid = keyed.new_run()
    for path in ("/v1/health", "/v1/settings", "/v1/clients", f"/v1/runs/{rid}/summary",
                 "/v1/settings/allowed-folders"):  # fmt: skip
        assert KEY not in keyed.client.get(path).text, path
    assert keyed.client.get("/v1/settings").json()["decision_key"] == "required"


def test_the_decision_key_is_distinct_from_the_token(rig: Rig) -> None:
    from tests.daemon.conftest import TOKEN

    assert rig.app.state.daemon.decision_key != TOKEN
    assert len(rig.app.state.daemon.decision_key) >= 32


# =========================================================================== allowed folders


def test_the_allowed_folders_are_a_user_setting_that_persists(
    make_rig: Callable[..., Rig], tmp_path: Path
) -> None:
    rig = make_rig()
    folder = tmp_path / "parts"
    folder.mkdir()
    body = rig.client.get("/v1/settings/allowed-folders").json()
    assert body["folders"] == [] and body["defaults"]
    put = rig.client.put("/v1/settings/allowed-folders", json={"folders": [str(folder)]})
    assert put.status_code == 200 and put.json()["folders"] == [str(folder.resolve())]
    assert (rig.data_dir / "allowed_folders.json").is_file()
    assert rig.client.get("/v1/settings/allowed-folders").json()["folders"] == [
        str(folder.resolve())
    ]
    # the AI cannot change it, and a bad folder changes nothing
    assert (
        rig.client.put(
            "/v1/settings/allowed-folders", json={"folders": []}, headers=MCP
        ).status_code
        == 403
    )
    bad = rig.client.put("/v1/settings/allowed-folders", json={"folders": [str(tmp_path / "no")]})
    assert bad.status_code == 400
    assert rig.client.get("/v1/settings/allowed-folders").json()["folders"] == [
        str(folder.resolve())
    ]


def test_a_folder_that_is_too_wide_or_hidden_cannot_be_allowed(
    make_rig: Callable[..., Rig], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    (home / ".ssh").mkdir(parents=True)
    (home / "Library" / "x").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    rig = make_rig()
    for bad in (str(home), "/", str(home / ".ssh"), str(home / "Library" / "x"), str(rig.data_dir)):
        resp = rig.client.put("/v1/settings/allowed-folders", json={"folders": [bad]})
        assert resp.status_code == 400, (bad, resp.text)

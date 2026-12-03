"""The sandbox policy is the user's: only the app can allow limited mode, never the MCP client."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator

import pytest

from cadai_core.backends import sandbox as sbmod
from cadai_core.daemon.settings_file import SETTINGS_NAME

from .conftest import Rig

MCP = {"X-Cadai-Client": "mcp"}


@pytest.fixture(autouse=True)
def _reset_policy() -> Iterator[None]:
    before = sbmod.get_sandbox_policy()
    sbmod.set_sandbox_policy("strong_only")
    yield
    sbmod.set_sandbox_policy(before)


def test_default_policy_and_platform_report(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig()
    got = rig.client.get("/v1/settings").json()
    assert got["sandbox_policy"] == "strong_only"
    box = got["sandbox"]
    assert box["platform"] and isinstance(box["strong"], bool)
    assert box["limited_warning"] == sbmod.LIMITED_WARNING_TR
    if not box["strong"]:  # the user must be told what to do
        assert box["reason"] and box["hint"]


def test_the_app_allows_limited_mode_and_it_survives_a_restart(make_rig, tmp_path) -> None:
    rig = make_rig()
    r = rig.client.put("/v1/settings", json={"sandbox_policy": "allow_limited"})
    assert r.status_code == 200 and r.json()["sandbox_policy"] == "allow_limited"
    assert sbmod.get_sandbox_policy() == "allow_limited"
    saved = json.loads((rig.data_dir / SETTINGS_NAME).read_text(encoding="utf-8"))
    assert saved == {"sandbox_policy": "allow_limited"}
    sbmod.set_sandbox_policy("strong_only")
    again = make_rig()  # a new daemon over a fresh data dir starts safe...
    assert again.client.get("/v1/settings").json()["sandbox_policy"] == "strong_only"
    from cadai_core.daemon.settings_file import load_settings

    assert load_settings(rig.data_dir) == {
        "sandbox_policy": "allow_limited"
    }  # ...this one remembers


def test_the_mcp_client_cannot_change_the_policy(make_rig: Callable[..., Rig]) -> None:
    rig = make_rig()
    r = rig.client.put("/v1/settings", json={"sandbox_policy": "allow_limited"}, headers=MCP)
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
    assert sbmod.get_sandbox_policy() == "strong_only"
    assert not (rig.data_dir / SETTINGS_NAME).exists()


@pytest.mark.parametrize(
    "body", [{"sandbox_policy": "yolo"}, {}, {"sandbox_policy": None}, {"other": 1}]
)
def test_invalid_settings_are_refused(make_rig: Callable[..., Rig], body) -> None:
    rig = make_rig()
    assert rig.client.put("/v1/settings", json=body).status_code in (400, 422)
    assert sbmod.get_sandbox_policy() == "strong_only"


def test_a_damaged_settings_file_means_the_safe_default(tmp_path) -> None:
    from cadai_core.daemon.settings_file import load_settings

    (tmp_path / SETTINGS_NAME).write_text('{"sandbox_policy": "bogus"}', encoding="utf-8")
    assert load_settings(tmp_path) == {}
    (tmp_path / SETTINGS_NAME).write_bytes(b"\xff\xfe not json")
    assert load_settings(tmp_path) == {}

"""Handlers against a fake backend: which daemon calls each action makes, and the answers."""

from __future__ import annotations

from typing import Any

import pytest

from cadai_core.mcp import tools
from cadai_core.mcp.daemon_link import DaemonLink
from cadai_core.mcp.errors import DaemonError, ToolError

from . import samples as s

pytestmark = pytest.mark.anyio
RID, PID = s.RID, s.PID


class FakeBackend(tools.Backend):
    def __init__(self, summary: dict[str, Any] | None = None) -> None:
        self.calls: list[tuple[str, str, Any]] = []
        self.summary = summary or s.running()
        self.fail: DaemonError | None = None

    async def request(self, method: str, path: str, body: Any | None = None) -> Any:
        self.calls.append((method, path, body))
        if self.fail:
            raise self.fail
        if path == "/v1/projects" and method == "GET":
            return {
                "projects": [
                    {"id": f"p_{i}", "name": f"n{i}", "run_ids": ["r_a"] * i} for i in range(25)
                ]
            }
        if path == "/v1/projects":
            return {"id": PID, "name": body["name"], "run_ids": []}
        if path == f"/v1/projects/{PID}":
            return {"id": PID, "name": "Bracket", "run_ids": [f"r_{i}" for i in range(15)]}
        if path == f"/v1/projects/{PID}/runs":
            return {"id": RID, "project_id": PID, "status": "idle"}
        if path.endswith("/inputs"):
            return {"input_id": "i_1"}
        if path.endswith("/submissions"):
            return {"submission_id": "a_1", "revision": 4}
        if path.endswith("/summary"):
            return self.summary
        if path == f"/v1/runs/{RID}":
            return {"id": RID, "status": "running", "stations": []}
        return {"run_id": RID, "revision": 3, "status": "running"}

    async def wait_for_run(self, rid: str, timeout_s: float) -> tuple[dict[str, Any], bool, bool]:
        self.calls.append(("WAIT", rid, timeout_s))
        return self.summary, False, False


async def run(tool: str, **args: Any) -> tuple[str, Any, FakeBackend]:
    backend = FakeBackend()
    text, data = await tools.call(backend, tool, args)
    return text, data, backend


async def test_project_list_caps_the_listing() -> None:
    text, data, _ = await run("project", action="list")
    assert text.startswith("25 projects (last 20 shown):")
    assert data["total"] == 25 and len(data["projects"]) == 20
    assert "- p_24 'n24' (24 runs)" in text and "p_4 " not in text


async def test_project_create_get_and_new_run() -> None:
    text, data, b = await run("project", action="create", name="Bracket")
    assert b.calls == [("POST", "/v1/projects", {"name": "Bracket"})]
    assert data == {"id": PID, "name": "Bracket", "runs": 0} and "new_run" in text

    text, data, _ = await run("project", action="get", project_id=PID)
    assert data["runs"] == 15 and len(data["run_ids"]) == 10 and "r_14" in text

    text, data, _ = await run("project", action="new_run", project_id=PID)
    assert data == {"run_id": RID, "project_id": PID, "status": "idle"}
    assert RID in text and "line add_input" in text


@pytest.mark.parametrize(
    ("args", "method", "path", "body"),
    [
        ({"action": "advance"}, "POST", f"/v1/runs/{RID}/advance", None),
        ({"action": "retry"}, "POST", f"/v1/runs/{RID}/retry", {"station": None}),
        (
            {"action": "retry", "station": "build"},
            "POST",
            f"/v1/runs/{RID}/retry",
            {"station": "build"},
        ),
        (
            {"action": "rerun", "station": "build"},
            "POST",
            f"/v1/runs/{RID}/rerun",
            {"station": "build"},
        ),
        (
            {"action": "answer", "answers": {"q": 3}},
            "POST",
            f"/v1/runs/{RID}/answers",
            {"answers": {"q": "3"}},
        ),
        ({"action": "cancel"}, "POST", f"/v1/runs/{RID}/cancel", None),
    ],
)
async def test_line_actions_map_to_endpoints_then_show_the_summary(
    args: dict[str, Any], method: str, path: str, body: Any
) -> None:
    text, data, backend = await run("line", run_id=RID, **args)
    assert backend.calls[0] == (method, path, body)
    assert backend.calls[-1][1] == f"/v1/runs/{RID}/summary"
    assert data["run_id"] == RID and "Status: running" in text


async def test_add_input_reports_the_input_id() -> None:
    text, data, backend = await run(
        "line", action="add_input", run_id=RID, input={"kind": "text", "text": "hi"}
    )
    assert backend.calls[0] == ("POST", f"/v1/runs/{RID}/inputs", {"kind": "text", "text": "hi"})
    assert text.startswith("Input added (i_1).\n") and data["input_id"] == "i_1"


async def test_wait_uses_the_default_timeout_and_flags_a_timeout() -> None:
    class Slow(FakeBackend):
        async def wait_for_run(self, rid: str, timeout_s: float):  # type: ignore[override]
            self.calls.append(("WAIT", rid, timeout_s))
            return self.summary, True, True

    backend = Slow()
    text, data = await tools.call(backend, "line", {"action": "wait", "run_id": RID})
    assert backend.calls == [("WAIT", RID, 60.0)]
    assert data["timed_out"] is True and "Timed out" in text
    assert "daemon was restarted" in text


async def test_full_detail_shows_the_stopped_station_and_no_run_dump() -> None:
    text, data, _ = await run("line", action="status", run_id=RID, detail="full")
    assert data["status"] == "running" and data["passed_checks"] == []
    assert "Full run" not in text and "Status: running" in text


async def test_404_without_a_hint_gets_one() -> None:
    backend = FakeBackend()
    backend.fail = DaemonError(404, "not_found", "unknown project, run or artifact")
    with pytest.raises(ToolError) as info:
        await tools.call(backend, "line", {"action": "status", "run_id": RID})
    assert "project new_run" in str(info.value)


async def test_daemon_hint_is_passed_through() -> None:
    backend = FakeBackend()
    backend.fail = DaemonError(409, "conflict", "cannot retry", "rerun from a station")
    with pytest.raises(ToolError) as info:
        await tools.call(backend, "line", {"action": "retry", "run_id": RID})
    assert str(info.value) == "cannot retry (daemon: 409 conflict) Hint: rerun from a station"


async def test_unknown_tool() -> None:
    with pytest.raises(ToolError, match="Available tools: project, line"):
        await tools.call(FakeBackend(), "waive", {})


def test_redact_scrubs_the_token(tmp_path: Any) -> None:
    link = DaemonLink(tmp_path, spawn=False)
    assert link.redact("nothing") == "nothing"
    link._info = {"port": 1, "token": "SECRET-TOKEN-VALUE", "pid": 1, "version": "x"}
    assert link.redact("a SECRET-TOKEN-VALUE b") == "a [token] b"


def test_redact_still_scrubs_a_token_after_reset(tmp_path: Any) -> None:
    link = DaemonLink(tmp_path, spawn=False)
    link._info = {"port": 1, "token": "SECRET-TOKEN-VALUE", "pid": 1, "version": "x"}
    link._remember(link._info)
    link.reset()  # forgets the gate info, e.g. after a lost connection
    assert link._info is None
    assert link.redact("leaked SECRET-TOKEN-VALUE here") == "leaked [token] here"


def test_redact_scrubs_tokens_of_earlier_and_later_daemons(tmp_path: Any) -> None:
    link = DaemonLink(tmp_path, spawn=False)
    old = {"port": 1, "token": "OLD-TOKEN-0123456789", "pid": 1, "version": "x"}
    new = {"port": 2, "token": "NEW-TOKEN-9876543210", "pid": 2, "version": "x"}
    link._remember(old)
    link._info = new
    text = link.redact("a OLD-TOKEN-0123456789 b NEW-TOKEN-9876543210 c")
    assert text == "a [token] b [token] c"


def test_ensure_remembers_the_token_it_adopts(tmp_path: Any, monkeypatch: Any) -> None:
    from cadai_core.daemon import gate

    info = {"port": 1, "token": "ADOPTED-TOKEN-0123456789", "pid": 1, "version": "x"}
    monkeypatch.setattr(gate, "discover", lambda *a, **k: info)
    link = DaemonLink(tmp_path, spawn=False)
    assert link.ensure() == info
    link.reset()
    assert link.redact("x ADOPTED-TOKEN-0123456789 y") == "x [token] y"


def test_without_spawn_and_without_daemon_the_error_is_explicit(tmp_path: Any) -> None:
    link = DaemonLink(tmp_path, spawn=False)
    with pytest.raises(ToolError) as info:
        link.request("GET", "/v1/projects")
    assert "--no-spawn" in str(info.value) and str(tmp_path) in str(info.value)


async def test_submit_posts_the_work_and_says_what_comes_next() -> None:
    backend = FakeBackend(
        s.summary(
            "waiting_agent",
            s.stations(intake="passed:1", analysis="waiting_agent:1"),
            "analysis",
            s.blocking("analysis", []),
        )
    )
    text, data = await tools.call(
        backend,
        "line",
        {
            "action": "submit",
            "run_id": RID,
            "station": "analysis",
            "work_id": "brief",
            "content": '{"a": 1}',
        },
    )
    assert backend.calls[0] == (
        "POST",
        f"/v1/runs/{RID}/submissions",
        {"station": "analysis", "work_id": "brief", "content": '{"a": 1}'},
    )
    assert backend.calls[-1][1] == f"/v1/runs/{RID}/summary"
    assert text.startswith("Stored for analysis/brief; next:")
    assert text.rstrip().endswith("then line advance.") and "\n" not in text
    assert data["submission_id"] == "a_1" and data["status"] == "waiting_agent"


async def test_submit_to_a_halted_run_points_at_the_earlier_of_the_two_stations() -> None:
    backend = FakeBackend(s.halted())  # halted at numeric_verify
    text, _ = await tools.call(
        backend,
        "line",
        {
            "action": "submit",
            "run_id": RID,
            "station": "build",
            "work_id": "source",
            "content": "code",
        },
    )
    assert "line rerun station=build" in text
    text, _ = await tools.call(
        backend,
        "line",
        {"action": "submit", "run_id": RID, "station": "slice", "work_id": "x", "content": "c"},
    )
    assert "line rerun station=numeric_verify" in text


async def test_wait_returns_what_the_backend_gives_for_waiting_agent() -> None:
    backend = FakeBackend(
        s.summary(
            "waiting_agent",
            s.stations(analysis="waiting_agent:1"),
            "analysis",
            s.blocking("analysis", []),
        )
    )
    text, data = await tools.call(backend, "line", {"action": "wait", "run_id": RID})
    assert "Timed out" not in text and "timed_out" not in data


async def test_project_list_warns_about_damaged_items_that_were_skipped() -> None:
    class Damaged(FakeBackend):
        async def request(self, method: str, path: str, body: Any | None = None) -> Any:
            if (method, path) == ("GET", "/v1/projects"):
                return {
                    "projects": [{"id": "p_1", "name": "ok", "run_ids": []}],
                    "corrupt": [
                        {"kind": "run", "id": "r_bad", "project_id": "p_1", "message": "x"}
                    ],
                }
            return await super().request(method, path, body)

    text, data = await tools.call(Damaged(), "project", {"action": "list"})
    assert "Warning: 1 item on disk could not be read and is skipped: run r_bad" in text
    assert data["corrupt"][0]["id"] == "r_bad"

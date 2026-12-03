"""MCP server as a subprocess, official SDK stdio client, real daemon (--demo-stations)."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path

import psutil
import pytest

from .conftest import DEMO, Mcp, daemon_processes, wait_until

Connect = Callable[..., AbstractAsyncContextManager[Mcp]]
pytestmark = pytest.mark.anyio


async def new_run(mcp: Mcp) -> str:
    created = await mcp.call("project", action="create", name="Bracket")
    assert not created.is_error, created.text
    run = await mcp.call("project", action="new_run", project_id=created.data["id"])
    assert not run.is_error, run.text
    return run.data["run_id"]


async def start(mcp: Mcp, rid: str) -> None:
    added = await mcp.call(
        "line",
        action="add_input",
        run_id=rid,
        input={"kind": "text", "text": "A 40 mm wide bracket"},
    )
    assert not added.is_error, added.text
    adv = await mcp.call("line", action="advance", run_id=rid)
    assert not adv.is_error, adv.text


async def test_full_flow_with_a_stop_at_station_five_then_rerun(connect: Connect) -> None:
    async with connect(*DEMO, "--daemon-arg=--demo-fail-at=numeric_verify") as mcp:
        rid = await new_run(mcp)
        idle = await mcp.call("line", action="status", run_id=rid)
        assert "Status: idle" in idle.text and "add_input" in idle.text

        await start(mcp, rid)
        stopped = await mcp.call("line", action="wait", run_id=rid, timeout_s=30)
        assert not stopped.is_error, stopped.text
        assert stopped.data["status"] == "halted" and stopped.data["halted_at"] == "numeric_verify"
        assert "HALTED at numeric_verify" in stopped.text
        assert "demo.dimension [failed]: expected 40.0, measured 38.5" in stopped.text
        assert "fix: increase the width parameter by 1.5 (fix at station: build)" in stopped.text
        assert "line rerun station=build" in stopped.text
        check = stopped.data["blocking"]["checks"][0]
        assert check["fix_station"] == "build"

        rerun = await mcp.call("line", action="rerun", run_id=rid, station="build")
        assert not rerun.is_error, rerun.text
        done = await mcp.call("line", action="wait", run_id=rid, timeout_s=30)
        assert done.data["status"] == "completed", done.text
        assert "Status: completed" in done.text

        full = await mcp.call("line", action="status", run_id=rid, detail="full")
        assert full.data["run_id"] == rid and len(full.data["stations"]) == 11
        assert '"attempts"' not in full.text and "Full run" not in full.text  # no Run dump
        assert len(full.text) < 3000


async def test_question_flow(connect: Connect) -> None:
    async with connect(*DEMO, "--daemon-arg=--demo-ask-at=analysis") as mcp:
        rid = await new_run(mcp)
        await start(mcp, rid)
        asked = await mcp.call("line", action="wait", run_id=rid, timeout_s=30)
        assert asked.data["status"] == "waiting_user", asked.text
        assert "[demo_wall_mm]\n> What wall thickness do you want?\nunit: mm" in asked.text
        assert "ask the user" in asked.text and "line answer" in asked.text

        answered = await mcp.call(
            "line", action="answer", run_id=rid, answers={"demo_wall_mm": 2.4}
        )
        assert not answered.is_error, answered.text
        done = await mcp.call("line", action="wait", run_id=rid, timeout_s=30)
        assert done.data["status"] == "completed", done.text


async def test_waivable_check_says_only_the_user_can_accept(connect: Connect) -> None:
    async with connect(*DEMO, "--daemon-arg=--demo-waive-at=visual_verify") as mcp:
        rid = await new_run(mcp)
        await start(mcp, rid)
        stopped = await mcp.call("line", action="wait", run_id=rid, timeout_s=30)
        assert stopped.data["status"] == "halted", stopped.text
        assert "only the user can accept" in stopped.text
        assert "waive" not in stopped.text.replace("waivable", "")


async def test_wait_times_out_and_says_to_wait_again(connect: Connect) -> None:
    async with connect("--daemon-arg=--demo-stations", "--daemon-arg=--demo-delay=3") as mcp:
        rid = await new_run(mcp)
        await start(mcp, rid)
        waited = await mcp.call("line", action="wait", run_id=rid, timeout_s=0.5)
        assert not waited.is_error, waited.text
        assert waited.data["status"] == "running" and waited.data["timed_out"] is True
        assert "Timed out" in waited.text and "line wait again" in waited.text
        await mcp.call("line", action="cancel", run_id=rid)


async def test_unknown_run_id_is_a_corrective_error(connect: Connect) -> None:
    async with connect(*DEMO) as mcp:
        reply = await mcp.call("line", action="status", run_id="r_" + "0" * 24)
        assert reply.is_error
        assert "404 not_found" in reply.text and "project get" in reply.text
        bad = await mcp.call("line", action="status", run_id="../etc/passwd")
        assert bad.is_error and "Example:" in bad.text


async def test_conflict_error_carries_the_daemon_hint(connect: Connect) -> None:
    async with connect(*DEMO) as mcp:
        rid = await new_run(mcp)
        reply = await mcp.call("line", action="retry", run_id=rid)
        assert reply.is_error and "Hint:" in reply.text


async def test_recovers_when_the_daemon_dies_between_calls(connect: Connect) -> None:
    async with connect(*DEMO) as mcp:
        first = await mcp.call("project", action="create", name="Survivor")
        old_pid = mcp.gate["pid"]
        psutil.Process(old_pid).kill()
        wait_until(
            lambda: (
                not psutil.pid_exists(old_pid)
                or psutil.Process(old_pid).status() == psutil.STATUS_ZOMBIE
            )
        )
        listed = await mcp.call("project", action="list")
        assert not listed.is_error, listed.text
        assert first.data["id"] in listed.text  # the data directory survived
        assert mcp.gate["pid"] != old_pid


async def test_wait_survives_a_daemon_restart(connect: Connect) -> None:
    async with connect("--daemon-arg=--demo-stations", "--daemon-arg=--demo-delay=2") as mcp:
        rid = await new_run(mcp)
        await start(mcp, rid)
        old_pid = mcp.gate["pid"]

        import threading

        threading.Timer(0.7, psutil.Process(old_pid).kill).start()
        waited = await mcp.call("line", action="wait", run_id=rid, timeout_s=30)
        assert not waited.is_error, waited.text
        assert waited.data["status"] == "halted", waited.text  # interrupted by the crash
        assert "daemon was restarted" in waited.text
        assert mcp.gate["pid"] != old_pid


async def test_no_spawn_without_a_daemon_explains_itself(connect: Connect, data_dir: Path) -> None:
    async with connect("--no-spawn") as mcp:
        reply = await mcp.call("project", action="list")
        assert reply.is_error
        assert "--no-spawn" in reply.text and str(data_dir) in reply.text
        assert "python -m cadai_core.daemon" in reply.text
    assert not (data_dir / "daemon.json").exists()


async def test_no_spawn_uses_a_daemon_that_is_already_running(connect: Connect) -> None:
    async with connect(*DEMO) as first:  # this one starts the daemon
        await first.call("project", action="create", name="Shared")
        async with connect("--no-spawn") as second:
            listed = await second.call("project", action="list")
            assert not listed.is_error and "Shared" in listed.text


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="the MCP client library ends the server's whole process tree on Windows, daemon "
    "included; the next MCP call restarts it (test_recovers_when_the_daemon_dies_between_calls)",
)
async def test_the_daemon_outlives_the_mcp_server_and_serves_two_clients(
    connect: Connect, data_dir: Path
) -> None:
    async with connect(*DEMO) as first:
        await first.call("project", action="create", name="Kept")
        pid = first.gate["pid"]
        async with connect() as second:  # discovers the same daemon, spawns nothing
            listed = await second.call("project", action="list")
            assert "Kept" in listed.text and second.gate["pid"] == pid
    # both MCP servers are gone, the daemon is not
    wait_until(lambda: all("mcp" not in " ".join(p.cmdline()) for p in daemon_processes(data_dir)))
    assert psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    async with connect("--no-spawn") as third:
        assert "Kept" in (await third.call("project", action="list")).text


async def test_the_token_never_reaches_results(connect: Connect) -> None:
    async with connect(*DEMO, "--daemon-arg=--demo-fail-at=numeric_verify") as mcp:
        rid = await new_run(mcp)
        await start(mcp, rid)
        replies = [
            await mcp.call("line", action="wait", run_id=rid, timeout_s=30),
            await mcp.call("line", action="status", run_id=rid, detail="full"),
            await mcp.call("line", action="status", run_id="r_" + "1" * 24),
            await mcp.call("project", action="list"),
            await mcp.call("project", action="get", project_id="p_" + "2" * 24),
        ]
        token = mcp.gate["token"]
        for reply in replies:
            assert token not in reply.text
            assert token not in json.dumps(reply.data)
        assert token not in (await mcp.client.list_tools()).model_dump_json()
        assert token not in (mcp.data_dir / "mcp-daemon.log").read_text()


async def test_tools_list_is_stable_and_has_no_waive(connect: Connect) -> None:
    async with connect(*DEMO) as one:
        a = (await one.client.list_tools()).model_dump_json(by_alias=True)
        b = (await one.client.list_tools()).model_dump_json(by_alias=True)
        async with connect(*DEMO) as two:
            c = (await two.client.list_tools()).model_dump_json(by_alias=True)
        assert a == b == c
        listed = await one.client.list_tools()
        assert [t.name for t in listed.tools] == ["project", "line"]
        assert "waive" not in a.lower().replace("waivable", "")
        refused = await one.call("line", action="waive", run_id="r_" + "0" * 24)
        assert (
            refused.is_error and "must be one of" in refused.text and "waive," not in refused.text
        )
        assert one.client.instructions and "millimetres" in one.client.instructions


async def test_work_flow_ask_submit_advance_passes(connect: Connect) -> None:
    async with connect(*DEMO, "--daemon-arg=--demo-work-at=analysis") as mcp:
        rid = await new_run(mcp)
        await start(mcp, rid)
        waiting = await mcp.call("line", action="wait", run_id=rid, timeout_s=30)
        assert waiting.data["status"] == "waiting_agent", waiting.text
        work = waiting.data["blocking"]["work"]
        assert [w["id"] for w in work] == ["demo_work"]
        assert work[0]["instructions"] in waiting.text  # verbatim
        assert '"work_id":"demo_work"' in waiting.text and "line advance" in waiting.text
        again = await mcp.call("line", action="wait", run_id=rid, timeout_s=30)
        assert again.data["status"] == "waiting_agent" and "timed_out" not in again.data
        # the same request is not printed twice: its id stays, the text is a pointer
        assert "demo_work" in again.text and work[0]["instructions"] not in again.text
        assert "same request as before" in again.text and "detail=full" in again.text
        full = await mcp.call("line", action="status", run_id=rid, detail="full")
        assert work[0]["instructions"] in full.text

        sub = await mcp.call(
            "line",
            action="submit",
            run_id=rid,
            station="analysis",
            work_id="demo_work",
            content="a 40 mm bracket, 3 mm walls",
        )
        assert not sub.is_error, sub.text
        assert sub.text.startswith("Stored v1 for analysis/demo_work")
        assert len(sub.text) < 200 and work[0]["instructions"] not in sub.text
        assert sub.data["submission_id"].startswith("a_")
        assert sub.data["status"] == "waiting_agent" and "line advance" in sub.text
        adv = await mcp.call("line", action="advance", run_id=rid)
        assert not adv.is_error, adv.text
        done = await mcp.call("line", action="wait", run_id=rid, timeout_s=30)
        assert done.data["status"] == "completed", done.text


async def test_work_flow_bad_submission_keeps_the_gate_then_corrected_submit_and_rerun(
    connect: Connect,
) -> None:
    async with connect(*DEMO, "--daemon-arg=--demo-work-at=analysis") as mcp:
        rid = await new_run(mcp)
        await start(mcp, rid)
        await mcp.call("line", action="wait", run_id=rid, timeout_s=30)
        await mcp.call(
            "line",
            action="submit",
            run_id=rid,
            station="analysis",
            work_id="demo_work",
            content="bad",
        )
        await mcp.call("line", action="advance", run_id=rid)
        stopped = await mcp.call("line", action="wait", run_id=rid, timeout_s=30)
        assert stopped.data["status"] == "halted", stopped.text
        assert "demo.submission [failed]" in stopped.text
        assert "line rerun station=analysis" in stopped.text

        fixed = await mcp.call(
            "line",
            action="submit",
            run_id=rid,
            station="analysis",
            work_id="demo_work",
            content="a corrected brief",
        )
        assert not fixed.is_error, fixed.text
        assert "nothing was re-checked yet" in fixed.text
        assert "line rerun station=analysis" in fixed.text
        await mcp.call("line", action="rerun", run_id=rid, station="analysis")
        done = await mcp.call("line", action="wait", run_id=rid, timeout_s=30)
        assert done.data["status"] == "completed", done.text


async def test_submit_on_a_finished_run_is_a_corrective_error(connect: Connect) -> None:
    async with connect(*DEMO) as mcp:
        rid = await new_run(mcp)
        await start(mcp, rid)
        await mcp.call("line", action="wait", run_id=rid, timeout_s=30)
        reply = await mcp.call(
            "line", action="submit", run_id=rid, station="build", work_id="source", content="x"
        )
        assert reply.is_error and "409 conflict" in reply.text and "completed" in reply.text
        bad = await mcp.call(
            "line", action="submit", run_id=rid, station="build", work_id="Source", content="x"
        )
        assert bad.is_error and "Example:" in bad.text and "work_id" in bad.text


async def test_a_damaged_run_is_reported_and_the_rest_keeps_working(
    connect: Connect, data_dir: Path
) -> None:
    from cadai_core.line.engine import Engine
    from cadai_core.line.fakes import build_line
    from cadai_core.store import ProjectStore

    store = ProjectStore(data_dir)
    engine = Engine(store, build_line())
    pid = store.create_project("mixed").id
    good, bad = engine.create_run(pid).id, engine.create_run(pid).id
    engine.advance(bad)
    log = store.run_dir(bad) / "events.jsonl"
    lines = log.read_text().splitlines()
    lines[4] = "{ torn in the middle"
    log.write_text("\n".join(lines) + "\n")

    async with connect(*DEMO) as mcp:
        listing = await mcp.call("project", action="list")
        assert not listing.is_error, listing.text
        assert f"run {bad}" in listing.text and "could not be read" in listing.text
        assert listing.data["corrupt"][0]["id"] == bad
        broken = await mcp.call("line", action="status", run_id=bad)
        assert broken.is_error and "422 corrupt" in broken.text and "events.jsonl" in broken.text
        fine = await mcp.call("line", action="status", run_id=good)
        assert not fine.is_error and "Status: idle" in fine.text


async def test_cancel_returns_before_the_station_ends_and_wait_sees_it_cancelled(
    connect: Connect,
) -> None:
    import time

    async with connect("--daemon-arg=--demo-stations", "--daemon-arg=--demo-delay=3") as mcp:
        rid = await new_run(mcp)
        await start(mcp, rid)
        await mcp.call("line", action="wait", run_id=rid, timeout_s=0.3)
        started = time.monotonic()
        cancelled = await mcp.call("line", action="cancel", run_id=rid)
        assert time.monotonic() - started < 2.0  # the station in flight takes 3 s
        assert not cancelled.is_error, cancelled.text
        assert cancelled.data["status"] == "running" and cancelled.data["cancelling"] is True
        assert "CANCELLING" in cancelled.text and "line wait" in cancelled.text
        final = await mcp.call("line", action="wait", run_id=rid, timeout_s=30)
        assert final.data["status"] == "cancelled", final.text
        assert "cancelled (final)" in final.text and "cancelling" not in final.data

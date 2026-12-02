"""Finding A over HTTP: a damaged project or run is listed, explained on access, and isolated."""

from __future__ import annotations

from pathlib import Path

import pytest

from cadai_core.line.engine import Engine
from cadai_core.line.fakes import build_line
from cadai_core.store import ProjectStore

from .conftest import Rig, build_rig


@pytest.fixture
def damaged(tmp_path: Path):
    """A data dir with a healthy project (two runs), one damaged run and a damaged project."""
    data = tmp_path / "data"
    store = ProjectStore(data)
    engine = Engine(store, build_line())
    good_p, bad_p = store.create_project("good").id, store.create_project("bad").id
    good_run, bad_run = engine.create_run(good_p).id, engine.create_run(good_p).id
    orphan = engine.create_run(bad_p).id
    engine.advance(good_run)
    engine.advance(bad_run)
    log = store.run_dir(bad_run) / "events.jsonl"
    lines = log.read_text().splitlines()
    lines[5] = "{ not json"
    log.write_text("\n".join(lines) + "\n")
    (data / "projects" / bad_p / "project.json").write_text("garbage")
    rig = build_rig(tmp_path)
    yield rig, {"good_p": good_p, "bad_p": bad_p, "good_run": good_run, "bad_run": bad_run,
                "orphan": orphan}
    rig.client.__exit__(None, None, None)


def test_the_listing_names_what_was_set_aside_and_still_serves_the_rest(
    damaged: tuple[Rig, dict[str, str]],
) -> None:
    rig, ids = damaged
    body = rig.client.get("/v1/projects").json()
    assert [p["id"] for p in body["projects"]] == [ids["good_p"]]
    found = {(c["kind"], c["id"]): c for c in body["corrupt"]}
    assert set(found) == {("project", ids["bad_p"]), ("run", ids["bad_run"])}
    assert "project.json" in found[("project", ids["bad_p"])]["message"]
    assert found[("run", ids["bad_run"])]["project_id"] == ids["good_p"]
    assert "events.jsonl" in found[("run", ids["bad_run"])]["message"]


def test_touching_a_damaged_run_is_a_clear_422_not_a_500_or_409(
    damaged: tuple[Rig, dict[str, str]],
) -> None:
    rig, ids = damaged
    for method, path in [("get", f"/v1/runs/{ids['bad_run']}"),
                         ("get", f"/v1/runs/{ids['bad_run']}/summary"),
                         ("get", f"/v1/runs/{ids['bad_run']}/events"),
                         ("get", f"/v1/runs/{ids['bad_run']}/artifacts"),
                         ("post", f"/v1/runs/{ids['bad_run']}/advance"),
                         ("get", f"/v1/projects/{ids['bad_p']}"),
                         ("post", f"/v1/projects/{ids['bad_p']}/runs")]:
        resp = getattr(rig.client, method)(path)
        assert resp.status_code == 422, (path, resp.text)
        error = resp.json()["error"]
        assert error["code"] == "corrupt" and error["message"] and "backup" in error["hint"]
    assert "events.jsonl" in rig.client.get(f"/v1/runs/{ids['bad_run']}").json()["error"]["message"]


def test_the_orphaned_run_of_a_damaged_project_is_unknown_not_a_crash(
    damaged: tuple[Rig, dict[str, str]],
) -> None:
    rig, ids = damaged
    assert rig.client.get(f"/v1/runs/{ids['orphan']}").status_code == 404


def test_healthy_runs_and_new_work_are_unaffected(damaged: tuple[Rig, dict[str, str]]) -> None:
    rig, ids = damaged
    assert rig.client.get(f"/v1/runs/{ids['good_run']}").json()["status"] == "completed"
    new = rig.client.post(f"/v1/projects/{ids['good_p']}/runs")
    assert new.status_code == 201
    rig.client.post(f"/v1/runs/{new.json()['id']}/advance")
    assert rig.wait(new.json()["id"])["status"] == "completed"
    assert rig.client.get("/v1/health").json()["status"] == "ok"

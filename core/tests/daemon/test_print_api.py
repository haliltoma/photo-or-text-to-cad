"""``/v1/print/*`` and ``/v1/runs/{rid}/options``: slicer status and update, profiles, setup,
calibration, run options. The profile endpoints run over the REAL OrcaSlicer profile set of the
shared test home; the update flow runs over a scripted manager (nothing is downloaded)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from cadai_core.slicer.manager import (
    NoActiveSlicer,
    ReleaseInfo,
    SlicerStatus,
    UpdateCheck,
    UpdateResult,
)
from cadai_core.stations import PrintEnv
from cadai_core.stations.print_store import PrintStore
from tests.slicer.conftest import real_manager, test_home  # noqa: F401

from .conftest import PORT, Rig

PRUSA = "Prusa/Prusa MK4S 0.4 nozzle"
PLA = "Prusa/Generic PLA @Prusa MK4S"
PROCESS = "Prusa/0.20mm SPEED @MK4S 0.4"


def ref(text: str) -> dict[str, str]:
    vendor, _, name = text.partition("/")
    return {"vendor": vendor, "name": name}


SETUP = {
    "machine": ref(PRUSA),
    "filament": ref(PLA),
    "process": ref(PROCESS),
    "bed_type": "Textured PEI Plate",
}


class FakeManager:
    """Scripted update flow: ``latest`` is offered; ``update()`` switches or fails; a gate lets a
    test hold the update while it looks at the running state."""

    def __init__(self, tmp: Path, *, active: str | None = "2.5.3", fail: bool = False) -> None:
        self.active = active
        self.latest = "2.6.0"
        self.fail = fail
        self.checked = 0
        self.release = threading.Event()
        self.hold = False
        self.layout = SimpleNamespace(downloads=tmp / "downloads")
        self.layout.downloads.mkdir(parents=True, exist_ok=True)

    def check_latest(self) -> UpdateCheck:
        self.checked += 1
        info = ReleaseInfo(
            version=self.latest,
            tag="v" + self.latest,
            published_at="",
            asset="x",
            size=1000,
            digest="none",
        )
        return UpdateCheck(
            platform="test",
            platform_tested=True,
            active=self.active,
            latest=info,
            update_available=self.latest != self.active,
            candidates=[info],
        )

    def update(self) -> UpdateResult:
        if self.hold:
            (self.layout.downloads / "x.part").write_bytes(b"0" * 250)
            self.release.wait(10)
        if self.fail:
            return UpdateResult(ok=False, active=self.active, error="duman testinde kaldı")
        self.active = self.latest
        return UpdateResult(ok=True, active=self.active)

    def status(self) -> SlicerStatus:
        return SlicerStatus(
            platform="test",
            platform_tested=True,
            active=self.active,
            previous=None,
            installed=[],
            known_bad={},
        )

    def backend(self):
        raise NoActiveSlicer("etkin slicer yok: önce install + activate")


def wait_job(rig: Rig, state: str, timeout: float = 10.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while True:
        body = rig.client.get("/v1/print/status").json()
        if body["update_job"]["state"] == state:
            return body
        assert time.monotonic() < deadline, body["update_job"]
        time.sleep(0.02)


@pytest.fixture
def real(make_rig: Callable[..., Rig], real_manager, tmp_path: Path) -> Rig:  # noqa: F811
    env = PrintEnv(tmp_path / "printdata", manager=real_manager)
    rig = make_rig(print_env=env)
    rig.env = env  # type: ignore[attr-defined]
    return rig


@pytest.fixture
def scripted(make_rig: Callable[..., Rig], tmp_path: Path):
    def make(**kw: Any):
        manager = FakeManager(tmp_path, **kw)
        env = PrintEnv(tmp_path / "printdata2", manager=manager)
        return make_rig(print_env=env), manager

    return make


# --------------------------------------------------------------------------- not configured


def test_every_print_endpoint_answers_503_without_a_print_environment(rig: Rig) -> None:
    for method, path in (
        ("GET", "/v1/print/status"),
        ("POST", "/v1/print/slicer/update"),
        ("GET", "/v1/print/profiles?kind=machine"),
        ("GET", "/v1/print/setup"),
        ("GET", "/v1/print/calibration?machine=a/b&filament=c/d"),
    ):
        resp = rig.client.request(method, path)
        assert resp.status_code == 503 and resp.json()["error"]["code"] == "unavailable", path


# --------------------------------------------------------------------------- status and update


def test_status_reports_the_active_slicer_and_the_update_check(scripted) -> None:
    rig, manager = scripted()
    body = rig.client.get("/v1/print/status").json()
    assert body["ready"] is True and body["slicer"]["active"] == "2.5.3"
    assert body["update"]["checked"] is False and body["update_job"]["state"] == "idle"
    assert manager.checked == 0  # a plain status never touches the network
    body = rig.client.get("/v1/print/status?check=true").json()
    assert body["update"] == {
        **body["update"],
        "checked": True,
        "update_available": True,
        "latest": "2.6.0",
        "error": None,
    }
    assert manager.checked == 1


def test_a_slicer_that_is_not_installed_is_not_ready(scripted) -> None:
    rig, _ = scripted(active=None)
    body = rig.client.get("/v1/print/status").json()
    assert body["ready"] is False and body["slicer"]["active"] is None


def test_update_runs_in_the_background_with_progress_and_switches_the_version(scripted) -> None:
    rig, manager = scripted()
    manager.hold = True
    resp = rig.client.post("/v1/print/slicer/update")
    assert resp.status_code == 202 and resp.json() == {"state": "running"}
    running = wait_job(rig, "running")
    assert running["update_job"]["message"]
    deadline = time.monotonic() + 5
    while running["update_job"]["progress"] is None and time.monotonic() < deadline:
        running = rig.client.get("/v1/print/status").json()
        time.sleep(0.02)
    assert running["update_job"]["progress"] == pytest.approx(0.25)  # 250 of 1000 bytes
    # a second start is refused while one runs
    again = rig.client.post("/v1/print/slicer/update")
    assert again.status_code == 409 and again.json()["error"]["code"] == "conflict"
    manager.release.set()
    done = wait_job(rig, "done")
    assert done["update_job"]["result"]["ok"] is True and done["update_job"]["result"]["changed"]
    assert done["slicer"]["active"] == "2.6.0" and "2.6.0" in done["update_job"]["message"]


def test_a_failed_update_keeps_the_previous_version_and_says_so(scripted) -> None:
    rig, manager = scripted(fail=True)
    assert rig.client.post("/v1/print/slicer/update").status_code == 202
    done = wait_job(rig, "failed")
    job = done["update_job"]
    assert job["result"]["ok"] is False and job["result"]["changed"] is False
    assert (
        "Önceki sürüm kalıyor (2.5.3)" in job["message"]
        and "duman testinde kaldı" in job["message"]
    )
    assert done["slicer"]["active"] == "2.5.3" == manager.active
    # the job is not stuck: another update may start
    manager.fail = False
    assert rig.client.post("/v1/print/slicer/update").status_code == 202
    wait_job(rig, "done")


def test_an_update_that_raises_is_a_failed_job_not_a_stuck_one(scripted) -> None:
    rig, manager = scripted()

    def boom() -> Any:
        raise OSError("ağ yok")

    manager.check_latest = boom  # type: ignore[method-assign]
    rig.client.post("/v1/print/slicer/update")
    job = wait_job(rig, "failed")["update_job"]
    assert "ağ yok" in job["message"] and job["result"]["active"] == "2.5.3"


def test_an_up_to_date_slicer_is_left_alone(scripted) -> None:
    rig, manager = scripted()
    manager.latest = "2.5.3"
    rig.client.post("/v1/print/slicer/update")
    job = wait_job(rig, "done")["update_job"]
    assert job["result"]["changed"] is False and "güncel" in job["message"]


# --------------------------------------------------------------------------- profiles


def test_profiles_search_and_the_machine_filter(real: Rig) -> None:
    got = real.client.get("/v1/print/profiles", params={"kind": "machine", "q": "MK4S"}).json()
    assert got["kind"] == "machine" and got["count"] >= 1
    assert all(i["compat"] is None for i in got["items"])
    fil = real.client.get(
        "/v1/print/profiles", params={"kind": "filament", "q": "PLA", "machine": PRUSA}
    ).json()
    assert fil["count"] > 0 and {i["compat"] for i in fil["items"]} <= {"yes", "unknown"}
    assert {i["vendor"] for i in fil["items"]} <= {"Prusa", "OrcaFilamentLibrary"}
    proc = real.client.get(
        "/v1/print/profiles", params={"kind": "process", "q": "0.20", "machine": PRUSA, "limit": 2}
    ).json()
    assert proc["count"] == 2 and all("MK4S" in i["name"] for i in proc["items"])


def test_profile_errors_say_what_to_fix(real: Rig) -> None:
    def get(**params: str):
        return real.client.get("/v1/print/profiles", params=params)

    assert get().status_code == 400 and "kind" in get().json()["error"]["message"]
    assert get(kind="widget").status_code == 400
    assert get(kind="machine", limit="0").status_code == 400
    assert get(kind="machine", limit="101").status_code == 400
    assert get(kind="machine", machine=PRUSA).status_code == 400  # a machine has no machine filter
    bad = get(kind="filament", machine="Prusa")  # not vendor/name
    assert bad.status_code == 400 and "vendor/name" in bad.json()["error"]["message"]
    unknown = get(kind="filament", machine="Prusa/No Such Printer")
    assert unknown.status_code == 400 and "unknown machine" in unknown.json()["error"]["message"]


def test_profiles_say_409_when_no_slicer_is_ready(scripted) -> None:
    rig, _ = scripted()  # the scripted manager has no backend
    resp = rig.client.get("/v1/print/profiles", params={"kind": "machine"})
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "slicer_not_ready"
    assert "POST /v1/print/slicer/update" in resp.json()["error"]["hint"]


def test_resolve_gives_limits_summary_values_and_compatibility(real: Rig) -> None:
    body = real.client.get(
        "/v1/print/profiles/resolve",
        params={"machine": PRUSA, "filament": PLA, "process": PROCESS},
    ).json()
    assert body["limits"]["build_volume_mm"] == [250.0, 210.0, 220.0]
    assert body["limits"]["nozzle_diameter_mm"] == 0.4 and body["compat"] in ("yes", "unknown")
    assert body["machine"]["values"]["bed_size_mm"] == [250.0, 210.0]
    assert body["process"]["values"]["layer_height"] == 0.2
    assert "nozzle_temperature" in body["filament"]["values"]
    assert real.client.get("/v1/print/profiles/resolve").status_code == 400
    one = real.client.get("/v1/print/profiles/resolve", params={"machine": PRUSA}).json()
    assert "limits" not in one and "compat" not in one


# --------------------------------------------------------------------------- setup


def test_setup_can_be_proposed_read_and_is_stored_unconfirmed(real: Rig) -> None:
    assert real.client.get("/v1/print/setup").json() == {"setup": None}
    put = real.client.put("/v1/print/setup", json=SETUP)
    assert put.status_code == 200 and put.json()["setup"]["confirmed"] is False
    got = real.client.get("/v1/print/setup").json()["setup"]
    assert got["machine"]["name"] == "Prusa MK4S 0.4 nozzle" and got["confirmed"] is False
    assert real.env.store.setup_path.is_file()  # type: ignore[attr-defined]


def test_the_app_may_confirm_but_the_mcp_client_may_not(real: Rig) -> None:
    mcp = {"X-Cadai-Client": "mcp"}
    resp = real.client.put("/v1/print/setup", json={**SETUP, "confirmed": True}, headers=mcp)
    assert resp.status_code == 403 and resp.json()["error"]["code"] == "forbidden"
    assert "confirming a print setup" in resp.json()["error"]["message"]
    assert real.client.get("/v1/print/setup").json() == {"setup": None}  # nothing was written
    ok = real.client.put("/v1/print/setup", json={**SETUP, "confirmed": True})
    assert ok.status_code == 200 and ok.json()["setup"]["confirmed"] is True
    # the MCP client's own proposal (confirmed absent) is fine, and it resets the flag
    prop = real.client.put("/v1/print/setup", json=SETUP, headers=mcp)
    assert prop.status_code == 200 and prop.json()["setup"]["confirmed"] is False


@pytest.mark.parametrize(
    ("patch", "needle"),
    [
        ({"bed_type": "Mystery Plate"}, "bed_type"),
        ({"process": ref("Bambu/0.20mm Standard @BBL A1")}, "process profile"),
        ({"process": ref("BBL/0.20mm Standard @BBL A1")}, "not compatible"),
        ({"filament": ref("Prusa/Yok Böyle Filament")}, "filament profile"),
        ({"surprise": 1}, "surprise"),
        ({"machine": {"vendor": "Prusa"}}, "name"),
    ],
)
def test_a_bad_setup_is_refused_with_the_reason(real: Rig, patch: dict, needle: str) -> None:
    resp = real.client.put("/v1/print/setup", json={**SETUP, **patch})
    assert resp.status_code == 400, resp.text
    assert needle in resp.json()["error"]["message"]
    assert real.client.get("/v1/print/setup").json() == {"setup": None}


def test_a_damaged_setup_file_is_422_not_a_crash(real: Rig) -> None:
    store: PrintStore = real.env.store  # type: ignore[attr-defined]
    store.setup_path.parent.mkdir(parents=True)
    store.setup_path.write_text("{oops")
    resp = real.client.get("/v1/print/setup")
    assert resp.status_code == 422 and resp.json()["error"]["code"] == "corrupt"
    assert real.client.put("/v1/print/setup", json=SETUP).status_code == 200  # the way out


def test_setup_body_must_be_json(real: Rig) -> None:
    assert real.client.put("/v1/print/setup", content=b"{bad").status_code == 400
    assert real.client.put("/v1/print/setup", content=b"").status_code == 400


# --------------------------------------------------------------------------- calibration

CAL = {"machine": ref(PRUSA), "filament": ref(PLA)}


def test_calibration_defaults_to_unmeasured_and_stores_what_the_user_measured(real: Rig) -> None:
    q = {"machine": PRUSA, "filament": PLA}
    got = real.client.get("/v1/print/calibration", params=q).json()
    assert got["stored"] is False and got["calibration"]["measured"] is False
    assert got["calibration"]["max_bridge_mm"] == 10.0
    put = real.client.put(
        "/v1/print/calibration", json={**CAL, "max_bridge_mm": 25, "measured": True}
    )
    assert put.status_code == 200
    got = real.client.get("/v1/print/calibration", params=q).json()
    assert got["stored"] is True and got["calibration"]["max_bridge_mm"] == 25.0
    other = real.client.get(
        "/v1/print/calibration",
        params={"machine": PRUSA, "filament": "Prusa/Generic ABS @Prusa MK4S"},
    ).json()
    assert other["stored"] is False  # calibration belongs to one machine + filament pair


def test_unmeasured_values_are_ignored_and_the_ranges_are_tight(real: Rig) -> None:
    q = {"machine": PRUSA, "filament": PLA}
    put = real.client.put(
        "/v1/print/calibration",
        json={**CAL, "max_overhang_deg": 60, "max_bridge_mm": 50, "min_clearance_mm": 0.1},
    )
    assert put.status_code == 200
    got = real.client.get("/v1/print/calibration", params=q).json()["calibration"]
    assert got["measured"] is False
    assert (got["max_overhang_deg"], got["max_bridge_mm"], got["min_clearance_mm"]) == (
        45.0, 10.0, 0.3,
    )  # fmt: skip
    for bad in ({"max_overhang_deg": 85}, {"max_bridge_mm": 200}, {"min_clearance_mm": 2.0}):
        resp = real.client.put("/v1/print/calibration", json={**CAL, **bad, "measured": True})
        assert resp.status_code == 400, bad


def test_the_mcp_client_cannot_record_measured_values(real: Rig) -> None:
    resp = real.client.put(
        "/v1/print/calibration",
        json={**CAL, "measured": True},
        headers={"X-Cadai-Client": "mcp"},
    )
    assert resp.status_code == 403
    q = {"machine": PRUSA, "filament": PLA}
    assert real.client.get("/v1/print/calibration", params=q).json()["stored"] is False


def test_calibration_errors(real: Rig) -> None:
    assert real.client.get("/v1/print/calibration").status_code == 400
    assert (
        real.client.put("/v1/print/calibration", json={**CAL, "max_overhang_deg": 5}).status_code
        == 400
    )


# --------------------------------------------------------------------------- run options


def test_the_print_option_defaults_on_and_can_be_switched_off_before_the_run(rig: Rig) -> None:
    rid = rig.new_run()
    assert rig.client.get(f"/v1/runs/{rid}/options").json() == {"print": True}
    assert rig.client.put(f"/v1/runs/{rid}/options", json={"print": False}).json() == {
        "print": False
    }
    assert rig.client.get(f"/v1/runs/{rid}/options").json() == {"print": False}
    rig.client.put(f"/v1/runs/{rid}/options", json={"print": True})
    assert rig.client.get(f"/v1/runs/{rid}/options").json() == {"print": True}


def test_option_errors(rig: Rig) -> None:
    rid = rig.new_run()
    assert rig.client.put(f"/v1/runs/{rid}/options", json={"print": "no"}).status_code == 400
    assert rig.client.put(f"/v1/runs/{rid}/options", json={"foo": 1}).status_code == 400
    missing = rig.client.put("/v1/runs/r_" + "0" * 24 + "/options", json={"print": False})
    assert missing.status_code == 404
    rig.client.post(f"/v1/runs/{rid}/cancel")
    cancelled = rig.client.put(f"/v1/runs/{rid}/options", json={"print": False})
    assert cancelled.status_code == 409  # a cancelled run takes no more input


# --------------------------------------------------------------------------- security

PRINT_ENDPOINTS = [
    ("GET", "/v1/print/status"),
    ("POST", "/v1/print/slicer/update"),
    ("GET", "/v1/print/profiles?kind=machine"),
    ("GET", "/v1/print/profiles/resolve?machine=Prusa/x"),
    ("GET", "/v1/print/setup"),
    ("PUT", "/v1/print/setup"),
    ("GET", "/v1/print/calibration?machine=a/b&filament=c/d"),
    ("PUT", "/v1/print/calibration"),
    ("GET", "/v1/runs/r_x/options"),
    ("PUT", "/v1/runs/r_x/options"),
]


@pytest.mark.parametrize(("method", "path"), PRINT_ENDPOINTS)
def test_the_new_endpoints_keep_every_security_check(rig: Rig, method: str, path: str) -> None:
    assert rig.anon().request(method, path).status_code == 401
    assert rig.client.request(method, path, headers={"Host": "evil.example"}).status_code == 403
    assert (
        rig.client.request(method, path, headers={"Origin": "https://evil.example"}).status_code
        == 403
    )
    assert rig.anon().request(method, path, headers={"Host": f"evil:{PORT}"}).status_code == 403


def test_put_is_allowed_by_the_preflight_of_the_app(rig: Rig) -> None:
    ask = {
        "Origin": "app://cadai",
        "Access-Control-Request-Method": "PUT",
        "Access-Control-Request-Headers": "authorization,content-type",
    }
    resp = rig.anon().options("/v1/print/setup", headers=ask)
    assert resp.status_code == 204 and "PUT" in resp.headers["access-control-allow-methods"]
    bad = rig.anon().options("/v1/print/setup", headers={**ask, "Origin": "https://evil.example"})
    assert bad.status_code == 403


# --------------------------------------------------------------------------- the bed plate

PETG = "Prusa/Prusament PETG @MK4S"
PETG_PROCESS = "Prusa/0.20mm STRUCTURAL @MK4S 0.4"
PRUSAMENT_PLA = "Prusa/Prusament PLA @MK4S"


def proposal(filament: str, process: str, **extra: Any) -> dict[str, Any]:
    return {"machine": ref(PRUSA), "filament": ref(filament), "process": ref(process), **extra}


def test_a_proposal_without_a_plate_gets_the_one_the_profile_names(real: Rig) -> None:
    resp = real.client.put("/v1/print/setup", json=proposal(PETG, PETG_PROCESS))
    assert resp.status_code == 200
    body = resp.json()
    assert body["setup"]["bed_type"] == "High Temp Plate" and body["setup"]["confirmed"] is False
    assert body["bed"]["chosen"] is True and "yalnızca bu tip için" in body["bed"]["reason"]
    t = body["temperatures"]
    assert (t["nozzle_c"], t["bed_c"], t["bed_initial_c"], t["plate"]) == (
        240.0,
        90.0,
        85.0,
        "High Temp Plate",
    )
    assert t["warnings"] == []
    again = real.client.get("/v1/print/setup").json()  # the app reads the same facts
    assert again["temperatures"]["bed_c"] == 90.0


def test_an_unclear_plate_is_stored_as_not_chosen_with_its_options(real: Rig) -> None:
    body = real.client.put("/v1/print/setup", json=proposal(PRUSAMENT_PLA, PROCESS)).json()
    assert body["setup"]["bed_type"] == "" and body["bed"]["chosen"] is False
    shown = {o["plate"]: o["temp_c"] for o in body["bed"]["options"] if o["level"]}
    assert shown["Cool Plate"] == 35.0 and shown["High Temp Plate"] == 60.0
    assert body["temperatures"]["bed_c"] is None and body["temperatures"]["plate"] is None


def test_a_plate_named_by_the_caller_is_kept_and_a_bad_pick_is_warned(real: Rig) -> None:
    body = real.client.put(
        "/v1/print/setup", json=proposal(PETG, PETG_PROCESS, bed_type="Textured PEI Plate")
    ).json()
    assert body["setup"]["bed_type"] == "Textured PEI Plate"
    assert [w["id"] for w in body["temperatures"]["warnings"]] == ["bed_undefined"]
    assert body["temperatures"]["bed_c"] is None
    assert "kurulumda belirtilmiş" in body["bed"]["reason"]


def test_resolve_never_returns_a_silent_default_plate(real: Rig) -> None:
    def resolved(filament: str, process: str) -> dict[str, Any]:
        return real.client.get(
            "/v1/print/profiles/resolve",
            params={"machine": PRUSA, "filament": filament, "process": process},
        ).json()

    petg = resolved(PETG, PETG_PROCESS)
    assert petg["limits"]["bed_type"] == "High Temp Plate"
    assert petg["temperatures"]["bed_c"] == 90.0 and petg["bed"]["bed_type"] == "High Temp Plate"
    pla = resolved(PRUSAMENT_PLA, PROCESS)
    assert pla["limits"]["bed_type"] is None and pla["bed"]["bed_type"] is None
    assert pla["bed"]["options"]
    named = real.client.get(
        "/v1/print/profiles/resolve",
        params={"machine": PRUSA, "filament": PETG, "bed_type": "Cool Plate"},
    ).json()
    assert named["temperatures"]["bed_c"] == 60.0
    assert [w["id"] for w in named["temperatures"]["warnings"]] == ["bed_range"]
    assert (
        "Tabla 60 °C; PETG için alışılmış aralık 70–90 °C"
        in named["temperatures"]["warnings"][0]["message"]
    )

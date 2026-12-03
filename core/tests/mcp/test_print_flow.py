"""The print stations through the REAL line: MCP client -> MCP server -> daemon -> real build123d
-> real OrcaSlicer (shared test home), with the printability analysis of the real library and
(for the same scenarios) a mesh-based stand-in. Nothing in here is a printer-specific path:
two printers of two vendors run the same code.

Every scenario prints its numbers (``pytest -s``) and its 8-11 station time."""

from __future__ import annotations

import importlib.util
import json
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path

import pytest

from cadai_core.backends.api import (
    ProfileKind,
    SliceReport,
    SliceRequest,
    SliceResult,
)
from cadai_core.slicer.gcode import parse_gcode
from tests.stations._print_support import PRINTERS

from .conftest import Mcp
from .print_flow import (
    ANALYZER_FAKE,
    L_BRIEF,
    L_SOURCE,
    PLATE_BRIEF,
    PLATE_SOURCE,
    T_BRIEF,
    T_SOURCE,
    artifacts_of,
    daemon_get,
    daemon_put,
    drive_print,
    station_seconds,
    timing_line,
    worst_orientation,
)
from .real_parts import run_dir, say

Connect = Callable[..., AbstractAsyncContextManager[Mcp]]
pytestmark = pytest.mark.anyio

HAVE_REAL = importlib.util.find_spec("cadai_core.printability") is not None
ANALYZERS = [
    pytest.param("fake", id="mesh-analyzer"),
    pytest.param(
        "real",
        id="real-library",
        marks=pytest.mark.skipif(not HAVE_REAL, reason="printability library not present"),
    ),
]


@pytest.fixture
def slicer_flags(real_manager) -> tuple[str, ...]:
    return (
        f"--daemon-arg=--slicer-home={real_manager.layout.home}",
        "--daemon-arg=--no-update-check",
    )


def flags(slicer_flags: tuple[str, ...], analyzer: str) -> tuple[str, ...]:
    extra = (f"--daemon-arg=--printability-analyzer={ANALYZER_FAKE}",) if analyzer == "fake" else ()
    return (*slicer_flags, *extra)


def verify_delivered(real_manager, mcp: Mcp, rid: str, printer: str) -> dict:
    """Re-verify the G-code that was DELIVERED against the profiles of the setup, on its own."""
    backend = real_manager.backend()
    folder = run_dir(mcp, rid) / "deliverables"
    gcode = next(folder.glob("*.gcode"))
    doc = json.loads((artifacts_of(mcp, rid, "slice")["slice"]).read_text("utf-8"))
    want = PRINTERS[printer]
    machine = backend.search_profiles(ProfileKind.MACHINE, want["machine"], limit=1)[0]
    filament = next(
        r
        for r, _ in backend.compatible_profiles(machine, ProfileKind.FILAMENT, want["filament"], 5)
        if r.name == want["filament"]
    )
    process = next(
        r
        for r, _ in backend.compatible_profiles(machine, ProfileKind.PROCESS, want["process"], 5)
        if r.name == want["process"]
    )
    assert (doc["machine"], doc["filament"], doc["process"]) == (
        machine.name,
        filament.name,
        process.name,
    )
    request = SliceRequest(
        model="x.stl",
        machine=machine,
        filament=filament,
        process=process,
        bed_type=doc["bed_type"],
        overrides=doc["overrides"],
        orientation_rpy_deg=tuple(doc["orientation_rpy_deg"]),
    )
    result = SliceResult(
        ok=True,
        gcode=str(gcode),
        report=SliceReport(**doc["report"]),
        slicer_version=doc["slicer_version"],
    )
    assert backend.verify(request, result) == ()
    # the temperatures in the file are the profile's own
    temp = backend.resolve(filament).values["nozzle_temperature"]
    temp = int(float(temp[0] if isinstance(temp, list) else temp))
    assert temp in parse_gcode(gcode).nozzle_commanded
    return doc


@pytest.mark.parametrize("analyzer", ANALYZERS)
@pytest.mark.parametrize("printer", ["prusa", "creality"])
async def test_an_l_bracket_goes_from_request_to_verified_gcode_on_two_printers(
    connect: Connect, slicer_flags, real_manager, printer: str, analyzer: str
) -> None:
    async with connect(*flags(slicer_flags, analyzer)) as mcp:
        flow = await drive_print(mcp, L_BRIEF, L_SOURCE, printer=printer)
        assert flow.state.data["status"] == "completed", flow.state.text
        rid = flow.rid
        # the user was asked to confirm the setup the AI proposed, in this run
        assert [q[0] for q in flow.questions if q[0].startswith("print_setup_")]
        card = next(q[1] for q in flow.questions if q[0].startswith("print_setup_"))
        assert "Önerilen baskı kurulumu (henüz onaylanmadı)" in card
        assert PRINTERS[printer]["filament"] in card
        assert ("printability", "print_setup") in flow.work
        doc = verify_delivered(real_manager, mcp, rid, printer)
        rep = doc["report"]
        names = sorted(p.name for p in (run_dir(mcp, rid) / "deliverables").iterdir())
        assert any(n.endswith(".gcode") for n in names) and any(n.endswith(".stl") for n in names)
        assert rep["layers"] > 100 and rep["print_time_s"] > 0 and rep["filament_mm"] > 0
        secs = station_seconds(mcp, rid)
        print(
            f"\n[L braket / {printer} / {analyzer}] süre {rep['print_time_s']:.0f}s, filament "
            f"{rep['filament_mm'] / 1000:.2f} m ({rep['filament_g']} g), katman {rep['layers']}, "
            f"yön {doc['orientation_rpy_deg']}, destek {rep['support_used']}"
        )
        print(timing_line(f"L/{printer}/{analyzer}", secs))
        # the delivery says what was done, in Turkish
        delivery_md = next(
            p for k, p in artifacts_of(mcp, rid, "deliver").items() if k == "delivery_md"
        ).read_text("utf-8")
        assert "## Baskı" in delivery_md and "birebir uyumlu" in delivery_md


@pytest.mark.parametrize("analyzer", ANALYZERS)
async def test_a_t_part_needs_support_as_modelled_and_feedback_turns_it_upside_down(
    connect: Connect, slicer_flags, real_manager, analyzer: str
) -> None:
    async with connect(*flags(slicer_flags, analyzer)) as mcp:
        asked: list[str] = []

        def feedback(text: str, options: tuple[str, ...]) -> str:
            asked.append(text)
            apply_opt = next((o for o in options if o.startswith("Önerileri uygula")), options[0])
            return apply_opt if len(asked) == 1 else options[0]

        flow = await drive_print(
            mcp, T_BRIEF, T_SOURCE, orientation=worst_orientation, feedback=feedback
        )
        assert flow.state.data["status"] == "completed", flow.state.text
        rid = flow.rid
        assert flow.reruns == ["printability"]
        # the orientation note made the line ask once; the user kept the modelled way
        assert any(q[0] == "printability.orientation" for q in flow.questions)
        # first slice: support on, in the G-code
        first = next(q for q in flow.questions if q[0].startswith("feedback.r1"))
        assert "destek filamentin %" in first[1] and "desteksiz" in first[1]
        assert "yönünde basın" in first[1]
        # the app's own record of the first slice (a superseded attempt) is on disk
        slices = sorted((run_dir(mcp, rid) / "stations").glob("08-slice/attempt-*/slice.json"))
        assert len(slices) == 2
        before = json.loads(slices[0].read_text())
        after = json.loads(slices[1].read_text())
        assert before["overrides"].get("enable_support") is True
        assert before["report"]["support_used"] is True
        assert after["report"]["support_used"] is False
        assert (
            "enable_support" not in after["overrides"]
            or after["overrides"]["enable_support"] is False
        )
        doc = verify_delivered(real_manager, mcp, rid, "prusa")
        gcode = next((run_dir(mcp, rid) / "deliverables").glob("*.gcode"))
        assert parse_gcode(gcode).support_mm == 0
        old_gcode = next(slices[0].parent.glob("slice/*.gcode"))
        assert parse_gcode(old_gcode).support_mm > 0
        fraction = before["report"]["support_filament_mm"] / before["report"]["filament_mm"]
        print(
            f"\n[T parça / {analyzer}] destekli: süre {before['report']['print_time_s']:.0f}s, "
            f"filament {before['report']['filament_mm'] / 1000:.2f} m, destek %{fraction * 100:.0f}, "
            f"yön {before['orientation_rpy_deg']} -> desteksiz: süre "
            f"{after['report']['print_time_s']:.0f}s, filament {after['report']['filament_mm'] / 1000:.2f} m, "
            f"yön {doc['orientation_rpy_deg']}"
        )
        print(timing_line(f"T/{analyzer}", station_seconds(mcp, rid)))


@pytest.mark.parametrize("analyzer", ANALYZERS)
async def test_a_part_larger_than_the_bed_stops_at_printability_and_says_how_much(
    connect: Connect, slicer_flags, analyzer: str
) -> None:
    async with connect(*flags(slicer_flags, analyzer)) as mcp:
        flow = await drive_print(mcp, PLATE_BRIEF, PLATE_SOURCE, stop_at_halt=True)
        state = flow.state
        assert state.data["status"] == "halted" and state.data["halted_at"] == "printability"
        checks = state.data["blocking"]["checks"]
        volume = [c for c in checks if "build_volume" in c["id"]]
        assert volume, checks
        c = volume[0]
        assert c["waivable"] is False and c["fix_station"] == "analysis"
        assert "mm" in c["message"]
        if analyzer == "fake":
            assert "X ekseninde 150,0 mm" in c["message"]
        print(f"\n[plaka / {analyzer}] {c['message']}")
        assert not list((run_dir(mcp, flow.rid) / "stations").glob("08-slice/attempt-*/*.gcode"))
        slice_state = next(s for s in state.data["stations"] if s["id"] == "slice")
        assert slice_state["status"] == "pending"


async def test_model_only_mode_delivers_the_model_and_skips_the_print_stations(
    connect: Connect, slicer_flags
) -> None:
    async with connect(*flags(slicer_flags, "fake")) as mcp:

        def model_only(mcp: Mcp, rid: str) -> None:
            assert daemon_put(mcp, f"/v1/runs/{rid}/options", {"print": False}) == {"print": False}

        flow = await drive_print(mcp, L_BRIEF, L_SOURCE, before_advance=model_only)
        assert flow.state.data["status"] == "completed", flow.state.text
        status = {s["id"]: s["status"] for s in flow.state.data["stations"]}
        assert status["printability"] == status["slice"] == status["feedback"] == "skipped"
        assert flow.proposals == []
        assert not [
            q
            for q in flow.questions
            if q[0].startswith(("print_setup_", "feedback", "printability"))
        ]
        names = [p.name for p in (run_dir(mcp, flow.rid) / "deliverables").iterdir()]
        assert any(n.endswith(".stl") for n in names) and not any(
            n.endswith(".gcode") for n in names
        )
        assert daemon_get(mcp, f"/v1/runs/{flow.rid}/options") == {"print": False}
        delivery = json.loads(artifacts_of(mcp, flow.rid, "deliver")["delivery"].read_text("utf-8"))
        assert delivery["print"]["reason"] == "Kullanıcı yalnızca model istedi"


async def test_the_ai_cannot_confirm_a_setup_through_the_whole_stack(
    connect: Connect, slicer_flags
) -> None:
    async with connect(*flags(slicer_flags, "fake")) as mcp:
        await say(mcp, "project", action="list")  # starts the daemon
        want = PRINTERS["prusa"]
        m = await say(mcp, "project", action="printers", kind="machine", name=want["machine"])
        machine = m.data["items"][0]["id"]
        proposal = await say(
            mcp,
            "project",
            action="print_setup",
            machine=machine,
            filament="Prusa/" + want["filament"],
            process="Prusa/" + want["process"],
        )
        assert proposal.data["setup"]["confirmed"] is False
        extra = await mcp.call(
            "project",
            action="print_setup",
            machine=machine,
            filament="Prusa/" + want["filament"],
            process="Prusa/" + want["process"],
            confirmed=True,
        )
        assert extra.is_error and "does not take 'confirmed'" in extra.text
        stored = daemon_get(mcp, "/v1/print/setup")["setup"]
        assert stored["confirmed"] is False


def commanded_bed(gcode: Path) -> set[float]:
    import re

    return {float(x) for x in re.findall(r"^M1[49]0 S(\d+)", gcode.read_text(), re.MULTILINE)} - {
        0.0
    }


async def test_the_trial_that_printed_petg_on_a_45_degree_bed_now_gets_the_right_plate(
    connect: Connect, slicer_flags, real_manager
) -> None:
    """The exact trial: Prusa MK4S + Prusament PETG + 0.20mm STRUCTURAL, ``bed_type`` not given."""
    async with connect(*flags(slicer_flags, "fake")) as mcp:
        flow = await drive_print(mcp, L_BRIEF, L_SOURCE, printer="prusa_petg")
        assert flow.state.data["status"] == "completed", flow.state.text
        proposal = flow.proposals[0]
        assert "bed High Temp Plate" in proposal and "Bed 90/85 C on High Temp Plate" in proposal
        assert "yalnızca bu tip için" in proposal and "Nozzle 240/230 C" in proposal
        assert not [
            q for q in flow.questions if q[0].startswith("print_bed_")
        ]  # decided, not asked
        card = next(q[1] for q in flow.questions if q[0].startswith("print_setup_"))
        assert "Tabla sıcaklığı (High Temp Plate): 90 °C (ilk katman 85 °C)" in card
        assert "Nozül sıcaklığı: 240 °C (ilk katman 230 °C)" in card and "Uyarı" not in card
        gcode = next((run_dir(mcp, flow.rid) / "deliverables").glob("*.gcode"))
        assert commanded_bed(gcode) == {90.0, 85.0}
        verify_delivered(real_manager, mcp, flow.rid, "prusa_petg")
        md = next(
            p for k, p in artifacts_of(mcp, flow.rid, "deliver").items() if k == "delivery_md"
        )
        text = md.read_text("utf-8")
        # limited mode (Windows CI) legitimately adds its own warning lines to every report
        text = "\n".join(ln for ln in text.splitlines() if "ınırlı kip" not in ln)
        assert "Tabla sıcaklığı: 90 °C (ilk katman 85 °C)" in text and "Uyarı" not in text


async def test_a_second_vendor_with_petg_is_asked_not_guessed(
    connect: Connect, slicer_flags, real_manager
) -> None:
    """Creality names several plates for PETG: the line asks, each option with its temperature."""
    async with connect(*flags(slicer_flags, "fake")) as mcp:
        asked: list[tuple[str, ...]] = []

        def bed(text: str, options: tuple[str, ...]) -> str:
            asked.append(options)
            return next(o for o in options if o.startswith("Textured"))

        flow = await drive_print(mcp, L_BRIEF, L_SOURCE, printer="creality_petg", bed=bed)
        assert flow.state.data["status"] == "completed", flow.state.text
        assert "Bed plate NOT chosen" in flow.proposals[0]
        assert asked and all("°C" in o for o in asked[0])
        gcode = next((run_dir(mcp, flow.rid) / "deliverables").glob("*.gcode"))
        assert 70.0 in commanded_bed(gcode)


async def test_in_app_only_mode_the_ai_cannot_answer_the_users_decisions(
    connect: Connect, slicer_flags, real_manager
) -> None:
    async with connect(*flags(slicer_flags, "fake"), decisions="app_only") as mcp:
        flow = await drive_print(mcp, L_BRIEF, L_SOURCE, decide="app")
        assert flow.state.data["status"] == "completed", flow.state.text
        # the AI tried every decision and was refused, each time; the app's answer went through
        ids = {q for q, mark in flow.marks.items() if mark}
        assert any(q.startswith("brief.approve.") for q in ids)
        assert any(q.startswith("print_setup_") for q in ids)
        assert len(flow.refusals) >= 2
        assert all("then STOP" in r for r in flow.refusals)
        assert "DECISION for the user" in " ".join(flow.texts)
        assert "pending in the app, then STOP" in " ".join(flow.texts)
        # information questions would have been fine for the AI; settings are the app's too
        info = await mcp.call("project", action="list")
        assert not info.is_error
        got = daemon_get(mcp, "/v1/settings")
        assert got["human_decisions"] == "app_only" and got["decision_key"] == "optional"
        assert got["sandbox_policy"] in ("strong_only", "allow_limited")

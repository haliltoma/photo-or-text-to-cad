"""MCP: ``project printers`` and ``project print_setup`` against a fake daemon (handlers, validation,
budgets) and the rule that the AI can propose a print setup but never confirm one."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from cadai_core.mcp import tools
from cadai_core.mcp.errors import DaemonError, ToolError

pytestmark = pytest.mark.anyio

MACHINE = "Prusa/Prusa MK4S 0.4 nozzle"
FILAMENT = "Prusa/Generic PLA @Prusa MK4S"
PROCESS = "Prusa/0.20mm SPEED @MK4S 0.4"


class FakeDaemon(tools.Backend):
    def info(self, plate: str) -> dict[str, Any]:
        """What the real daemon adds: how the plate was decided and the temperatures."""
        options = [
            {
                "plate": "Cool Plate",
                "temp_c": 60.0,
                "initial_layer_c": 60.0,
                "source": "x",
                "level": "type",
            },
            {
                "plate": "High Temp Plate",
                "temp_c": 90.0,
                "initial_layer_c": 85.0,
                "source": "y",
                "level": "profile",
            },
        ]
        warn = (
            [
                {
                    "id": "bed_range",
                    "message": "Tabla 45 °C; PETG için alışılmış aralık 70–90 °C.",
                    "hint": "h",
                }
            ]
            if self.warn
            else []
        )
        return {
            "bed": {
                "chosen": bool(plate),
                "bed_type": plate or None,
                "reason": "tabla tipi: High Temp Plate — filament profili yalnızca bu tip için "
                "sıcaklık tanımlıyor",
                "options": options,
            },
            "temperatures": {
                "nozzle_c": 240.0,
                "nozzle_initial_c": 240.0,
                "plate": plate or None,
                "bed_c": 90.0 if plate else None,
                "bed_initial_c": 85.0,
                "warnings": warn,
            },
        }

    def __init__(self) -> None:
        self.bed = "High Temp Plate"
        self.warn = False
        self.requests: list[tuple[str, str, Any]] = []
        self.setup: dict[str, Any] | None = None
        self.profiles: list[dict[str, Any]] = [
            {"vendor": "Prusa", "name": "Generic PLA @Prusa MK4S", "compat": "yes"},
            {"vendor": "OrcaFilamentLibrary", "name": "Generic PLA @System", "compat": "unknown"},
        ]

    async def request(self, method: str, path: str, body: Any | None = None) -> Any:
        self.requests.append((method, path, body))
        url = urlsplit(path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/v1/print/profiles":
            return {"kind": q["kind"], "items": self.profiles[: int(q["limit"])], "count": 2}
        if url.path == "/v1/print/setup" and method == "GET":
            return {
                "setup": self.setup,
                **(self.info(self.setup["bed_type"]) if self.setup else {}),
            }
        if url.path == "/v1/print/setup" and method == "PUT":
            self.setup = {
                "machine": {"kind": "machine", **body["machine"]},
                "filament": {"kind": "filament", **body["filament"]},
                "process": {"kind": "process", **body["process"]},
                "bed_type": body.get("bed_type") or self.bed or "",
                "confirmed": body.get("confirmed", False),
            }
            return {"setup": self.setup, **self.info(self.setup["bed_type"])}
        raise AssertionError(path)


async def call(daemon: FakeDaemon, tool: str = "project", **args: Any):
    return await tools.call(daemon, tool, args)


# --------------------------------------------------------------------------- printers


async def test_printers_lists_short_lines_and_marks_unknown_compatibility() -> None:
    d = FakeDaemon()
    text, data = await call(d, action="printers", kind="filament", name="PLA", machine=MACHINE)
    assert text.splitlines()[0] == f"2 filament profile(s) that fit {MACHINE}, as vendor/name:"
    assert "- Prusa/Generic PLA @Prusa MK4S" in text
    assert (
        "- OrcaFilamentLibrary/Generic PLA @System [compatibility unknown: the slicer decides]"
        in text
    )
    assert "Next: pick with the user" in text
    assert data["items"][0] == {"id": FILAMENT, "compat": "yes"}
    method, path, _ = d.requests[0]
    q = parse_qs(urlsplit(path).query)
    assert method == "GET" and q["machine"] == [MACHINE] and q["q"] == ["PLA"]


async def test_printers_without_a_hit_says_how_to_search() -> None:
    d = FakeDaemon()
    d.profiles = []
    text, data = await call(d, action="printers", kind="machine", name="Nope")
    assert "No machine profiles" in text and "'MK4S'" in text and data["count"] == 0


async def test_a_machine_filter_on_machines_is_refused() -> None:
    with pytest.raises(ToolError, match="only filters filament and process"):
        await call(FakeDaemon(), action="printers", kind="machine", machine=MACHINE)


@pytest.mark.parametrize(
    ("args", "needle"),
    [
        ({"action": "printers"}, "needs 'kind'"),
        ({"action": "printers", "kind": "extruder"}, "'kind' must be one of: machine, filament"),
        ({"action": "printers", "kind": "filament", "machine": "Prusa"}, "vendor/name"),
        ({"action": "printers", "kind": "filament", "bed_type": "x"}, "does not take 'bed_type'"),
        ({"action": "print_setup", "machine": MACHINE}, "machine, filament and process together"),
        ({"action": "print_setup", "bed_type": "Cool Plate"}, "goes with machine"),
        ({"action": "print_setup", "confirmed": True}, "does not take 'confirmed'"),
        (
            {"action": "print_setup", "machine": MACHINE, "filament": FILAMENT, "process": "x"},
            "vendor/name",
        ),
    ],
)
async def test_bad_calls_are_corrected(args: dict[str, Any], needle: str) -> None:
    with pytest.raises(ToolError) as info:
        tools.validate("project", args)
    assert needle in str(info.value) and "Example:" in str(info.value)


async def test_the_guide_list_knows_printing() -> None:
    assert (
        tools.validate("project", {"action": "guide", "topic": "printing"})["topic"] == "printing"
    )
    text, data = await call(FakeDaemon(), action="guide", topic="printing")
    assert data["topic"] == "printing" and "Print setup" in text and len(text) <= 3000


# --------------------------------------------------------------------------- print_setup


async def test_print_setup_shows_an_empty_state_with_the_way_forward() -> None:
    text, data = await call(FakeDaemon(), action="print_setup")
    assert data == {"setup": None}
    assert "Ask the user which printer and material" in text and "project printers" in text


async def test_a_proposal_is_never_confirmed_and_leaves_the_plate_to_the_evidence() -> None:
    d = FakeDaemon()
    text, data = await call(
        d, action="print_setup", machine=MACHINE, filament=FILAMENT, process=PROCESS
    )
    put = next(r for r in d.requests if r[0] == "PUT")
    assert "confirmed" not in put[2]  # the AI side cannot even ask for it
    assert "bed_type" not in put[2]  # nobody names a plate: the daemon decides from the profile
    assert put[2]["machine"] == {"vendor": "Prusa", "name": "Prusa MK4S 0.4 nozzle"}
    assert data["setup"]["confirmed"] is False
    assert "NOT confirmed" in text and "line advance" in text and MACHINE in text
    assert "Nozzle 240 C." in text and "Bed 90/85 C on High Temp Plate." in text
    assert "yalnızca bu tip için" in text
    shown, _ = await call(d, action="print_setup")
    assert "NOT confirmed" in shown and "you cannot" in shown


async def test_the_ai_cannot_confirm_a_setup_by_any_argument() -> None:
    """There is no argument that reaches ``confirmed``: it is rejected by validation, and the
    body of the PUT is built without it, whatever the model passes."""
    for extra in ({"confirmed": True}, {"confirmed": "true"}, {"measured": True}):
        with pytest.raises(ToolError, match="does not take"):
            tools.validate(
                "project",
                {
                    "action": "print_setup",
                    "machine": MACHINE,
                    "filament": FILAMENT,
                    "process": PROCESS,
                    **extra,
                },
            )
    schema = tools.PROJECT_TOOL.input_schema["properties"]
    assert "confirmed" not in schema and "measured" not in schema
    d = FakeDaemon()
    d.setup = {
        "machine": {"vendor": "Prusa", "name": "M"},
        "filament": {"vendor": "Prusa", "name": "F"},
        "process": {"vendor": "Prusa", "name": "P"},
        "bed_type": "Cool Plate",
        "confirmed": True,
    }
    text, _ = await call(d, action="print_setup")
    assert "confirmed by the user before" in text and "you cannot" in text


async def test_a_daemon_refusal_reaches_the_model_with_its_hint() -> None:
    class Refusing(FakeDaemon):
        async def request(self, method: str, path: str, body: Any | None = None) -> Any:
            if method == "PUT":
                raise DaemonError(400, "invalid_request", "invalid setup: x", "Example: {...}")
            return await super().request(method, path, body)

    with pytest.raises(DaemonError, match="invalid setup"):
        await call(
            Refusing(), action="print_setup", machine=MACHINE, filament=FILAMENT, process=PROCESS
        )


# --------------------------------------------------------------------------- budgets


async def test_the_answers_are_short() -> None:
    d = FakeDaemon()
    d.profiles = [
        {"vendor": "Prusa", "name": f"Generic PLA variant number {i} @Prusa MK4S", "compat": "yes"}
        for i in range(15)
    ]
    listing, _ = await call(d, action="printers", kind="filament", name="PLA", machine=MACHINE)
    proposal, _ = await call(
        d, action="print_setup", machine=MACHINE, filament=FILAMENT, process=PROCESS
    )
    shown, _ = await call(d, action="print_setup")
    print(
        f"\nprinters (15 lines): {len(listing)} chars; propose: {len(proposal)}; show: {len(shown)}"
    )
    assert len(listing) <= 1000  # measured 935 (15 long names)
    assert len(proposal) <= 450 and len(shown) <= 440  # measured 396 and 381


def test_the_definitions_still_fit_with_the_two_new_actions() -> None:
    text = "".join(
        json.dumps(t.model_dump(by_alias=True, exclude_none=True), separators=(",", ":"))
        for t in tools.TOOLS
    )
    assert len(tools.TOOLS) == 2  # the number of tools does not grow
    assert len(text) + len(tools.SERVER_INSTRUCTIONS) <= 3000
    assert {"printers", "print_setup"} <= set(tools.PROJECT_ACTIONS)


async def test_an_undecided_plate_is_left_to_the_user_with_its_options_and_a_warning_is_shown() -> (
    None
):
    d = FakeDaemon()
    d.bed = ""
    d.warn = True
    text, data = await call(
        d, action="print_setup", machine=MACHINE, filament=FILAMENT, process=PROCESS
    )
    assert "bed (not chosen yet)" in text and "Bed plate NOT chosen" in text
    assert "the user picks it on the card from: Cool Plate 60 C, High Temp Plate 90 C." in text
    assert "Warning: Tabla 45 °C; PETG" in text
    assert data["setup"]["bed_type"] == ""
    with_bed, _ = await call(
        d,
        action="print_setup",
        machine=MACHINE,
        filament=FILAMENT,
        process=PROCESS,
        bed_type="High Temp Plate",
    )
    assert next(r for r in d.requests if r[0] == "PUT" and r[2].get("bed_type"))[2]["bed_type"] == (
        "High Temp Plate"
    )
    assert with_bed


def waiting(questions: list[dict[str, Any]], mode: str | None) -> dict[str, Any]:
    from . import samples as s

    base = s.waiting()
    base["blocking"]["questions"] = questions
    if mode:
        base["human_decisions"] = mode
    return base


def test_a_decision_is_shown_as_the_users_and_not_to_be_answered_by_the_ai() -> None:
    from cadai_core.mcp.render import render_summary

    qs = [
        {
            "id": "print_setup_ab12",
            "text": "Bu kurulumla devam edilsin mi?",
            "options": ["Onayla"],
            "decision": True,
        },
    ]
    text = render_summary(waiting(qs, "app_only"))
    assert "DECISION for the user (print_setup_ab12): the user decides in the app" in text
    assert "then STOP" in text and "line answer with" not in text
    assert "Do not call line wait or status in a loop" in text and "line wait (" not in text
    mixed = render_summary(
        waiting(
            qs + [{"id": "wall", "text": "Duvar kaç mm?", "options": [], "decision": False}],
            "app_only",
        )
    )
    assert 'answers={"wall":' in mixed and 'print_setup_ab12":' not in mixed.split("answers=")[1]
    relay = render_summary(waiting(qs, "relay"))
    assert "line answer with" in relay and "DECISION" not in relay
    old = render_summary(waiting([{k: v for k, v in qs[0].items() if k != "decision"}], None))
    assert "line answer with" in old  # an older daemon: the old behaviour

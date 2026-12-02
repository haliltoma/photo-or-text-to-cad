"""The two MCP tools: definitions (fixed, deterministic), argument validation, dispatch.

Design notes (docs/research/06): the tool list never changes; every error says what is wrong
and gives a working example call; default answers are short; state lives in ids.

Annotations: both tools are honest about their worst case. ``project`` and ``line`` each bundle
read-only and mutating actions in one tool, so neither can claim ``readOnlyHint``. Nothing is
destructive (``cancel`` ends a run but deletes no evidence; every attempt stays on disk), calling
them again is not idempotent (``new_run`` makes another run), and the world is closed (a local
daemon only).

``waive`` is deliberately absent: only a human accepts a failed check, through the UI.
"""

from __future__ import annotations

import base64
import json
import os
import re
from collections.abc import Awaitable, Callable
from typing import Any, NamedTuple, Self
from urllib.parse import urlencode

import mcp_types as types

from cadai_core.contracts import STATION_ORDER, ArtifactKind
from cadai_core.mcp.errors import DaemonError, ToolError
from cadai_core.mcp.guides import GUIDE_TOPICS, read_guide
from cadai_core.mcp.images import fit_png
from cadai_core.mcp.render import STILL_WAITING, WorkMemory, render_summary, waits_for_decision

STATIONS = [s.value for s in STATION_ORDER]
ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
_ID_RE = re.compile(ID_PATTERN)
WORK_ID_PATTERN = r"^[a-z][a-z0-9_]*$"
_WORK_ID_RE = re.compile(WORK_ID_PATTERN)
MAX_CONTENT_BYTES = 1 << 20
DEFAULT_TIMEOUT_S = 60.0
MAX_TIMEOUT_S = 300.0
MAX_LISTED = 20
MAX_ARTIFACT_LINES = 40
MAX_VIEW_TEXT_CHARS = 6000
#: Artifact kinds whose content `view` returns as text; images are shown; the rest is metadata.
TEXT_KINDS = ("report", "design_brief", "cad_source", "log")
ARTIFACT_KINDS = [k.value for k in ArtifactKind]
PROFILE_KINDS = ["machine", "filament", "process"]
RUN_ID_EXAMPLE = "r_0123456789abcdef01234567"
PROJECT_ID_EXAMPLE = "p_0123456789abcdef01234567"
ARTIFACT_ID_EXAMPLE = "a_0123456789abcdef01234567"

SERVER_INSTRUCTIONS = (
    "cadai runs a 3D-print factory line: a request becomes print-ready files through "
    "11 gated stations. Flow: project(create) > project(new_run) > line(add_input) > "
    "line(advance) > line(wait) > read the summary. On a stop, fix the cause and line(rerun); "
    "on questions, ask the user, then line(answer); on a request for your work, line(submit), "
    "then line(advance). Unit: millimetres. Only the user accepts a failed check or "
    "confirms a print setup."
)

PROJECT_ACTIONS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    # action: (required, optional)
    "list": ((), ()),
    "create": (("name",), ()),
    "get": (("project_id",), ()),
    "new_run": (("project_id",), ()),
    "guide": (("topic",), ()),
    "printers": (("kind",), ("name", "machine")),
    "print_setup": ((), ("machine", "filament", "process", "bed_type")),
}
LINE_ACTIONS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "status": ((), ("detail",)),
    "add_input": (("input",), ("detail",)),
    "advance": ((), ("detail",)),
    "retry": ((), ("station", "detail")),
    "rerun": (("station",), ("detail",)),
    "answer": (("answers",), ("detail",)),
    "submit": (("station", "work_id", "content"), ("detail",)),
    "cancel": ((), ("detail",)),
    "wait": ((), ("timeout_s", "detail")),
    "view": (("artifact_id",), ()),
    "artifacts": ((), ("station", "kind")),
}
EXAMPLES: dict[tuple[str, str], dict[str, Any]] = {
    ("project", "list"): {"action": "list"},
    ("project", "create"): {"action": "create", "name": "Bracket"},
    ("project", "get"): {"action": "get", "project_id": PROJECT_ID_EXAMPLE},
    ("project", "new_run"): {"action": "new_run", "project_id": PROJECT_ID_EXAMPLE},
    ("line", "status"): {"action": "status", "run_id": RUN_ID_EXAMPLE},
    ("line", "add_input"): {
        "action": "add_input",
        "run_id": RUN_ID_EXAMPLE,
        "input": {"kind": "text", "text": "A 40 mm wide L bracket"},
    },
    ("line", "advance"): {"action": "advance", "run_id": RUN_ID_EXAMPLE},
    ("line", "retry"): {"action": "retry", "run_id": RUN_ID_EXAMPLE},
    ("line", "rerun"): {"action": "rerun", "run_id": RUN_ID_EXAMPLE, "station": "build"},
    ("line", "answer"): {
        "action": "answer",
        "run_id": RUN_ID_EXAMPLE,
        "answers": {"question_id": "3"},
    },
    ("line", "submit"): {
        "action": "submit",
        "run_id": RUN_ID_EXAMPLE,
        "station": "analysis",
        "work_id": "brief",
        "content": "<the work, as the request asked>",
    },
    ("line", "cancel"): {"action": "cancel", "run_id": RUN_ID_EXAMPLE},
    ("project", "guide"): {"action": "guide", "topic": "model_source"},
    ("project", "printers"): {
        "action": "printers",
        "kind": "filament",
        "name": "PLA",
        "machine": "Prusa/Prusa MK4S 0.4 nozzle",
    },
    ("project", "print_setup"): {
        "action": "print_setup",
        "machine": "Prusa/Prusa MK4S 0.4 nozzle",
        "filament": "Prusa/Generic PLA @Prusa MK4S",
        "process": "Prusa/0.20mm SPEED @MK4S 0.4",
    },
    ("line", "view"): {
        "action": "view",
        "run_id": RUN_ID_EXAMPLE,
        "artifact_id": ARTIFACT_ID_EXAMPLE,
    },
    ("line", "artifacts"): {"action": "artifacts", "run_id": RUN_ID_EXAMPLE, "kind": "render"},
    ("line", "wait"): {"action": "wait", "run_id": RUN_ID_EXAMPLE, "timeout_s": 60},
}

_ANNOTATIONS = types.ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=False,
)

PROJECT_TOOL = types.Tool(
    name="project",
    description=(
        "Projects and runs of the cadai factory line (a project holds the runs of one design). "
        "Actions: list; create (name); get (project_id); new_run (project_id) -> run_id for "
        "`line`; guide (topic: read before that kind of work); printers (kind, name?, machine?: "
        "profiles as vendor/name; machine filters to the filament/process that fit it); "
        "print_setup (machine, filament, process, bed_type?: PROPOSE a setup, the user "
        "confirms it; no args: show it)."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "action": {"enum": list(PROJECT_ACTIONS)},
            "name": {"type": "string"},
            "project_id": {"type": "string"},
            "topic": {"enum": list(GUIDE_TOPICS)},
            "kind": {"enum": PROFILE_KINDS},
            "machine": {"type": "string"},
            "filament": {"type": "string"},
            "process": {"type": "string"},
            "bed_type": {"type": "string"},
        },
        "required": ["action"],
        "additionalProperties": False,
    },
    annotations=_ANNOTATIONS,
)

LINE_TOOL = types.Tool(
    name="line",
    description=(
        "Drive one run down the 11-station factory line. Actions: status; add_input (input, "
        "before intake passes); advance; wait (blocks until the run stops; timeout_s, max 300); "
        "retry (station?); rerun (station); answer (answers: {question_id: reply}); submit "
        "(station, work_id, content: work the line asked of you); cancel; view (artifact_id: inputs too); "
        "artifacts (station?, kind?). Returns a short summary and the next step; detail=full: "
        "everything at the stopped station."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "action": {"enum": list(LINE_ACTIONS)},
            "run_id": {"type": "string"},
            "station": {"enum": STATIONS},
            "input": {
                "type": "object",
                "properties": {
                    "kind": {"enum": ["text", "image", "file"]},
                    "text": {"type": "string"},
                    "path": {"type": "string"},
                },
                "required": ["kind"],
                "additionalProperties": False,
            },
            "answers": {"type": "object", "additionalProperties": {"type": "string"}},
            "work_id": {"type": "string"},
            "artifact_id": {"type": "string"},
            "kind": {"type": "string"},
            "content": {"type": "string"},
            "timeout_s": {"type": "number", "exclusiveMinimum": 0, "maximum": MAX_TIMEOUT_S},
            "detail": {"enum": ["summary", "full"]},
        },
        "required": ["action", "run_id"],
        "additionalProperties": False,
    },
    annotations=_ANNOTATIONS,
)

TOOLS = [PROJECT_TOOL, LINE_TOOL]  # fixed order: tools/list is deterministic


# --------------------------------------------------------------------------- validation


def _example(tool: str, action: str) -> str:
    return "Example: " + json.dumps(EXAMPLES[(tool, action)])


def _fail(tool: str, action: str, problem: str) -> ToolError:
    return ToolError(f"Invalid {tool} call: {problem} {_example(tool, action)}")


def _check_id(tool: str, action: str, key: str, value: Any, hint: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        raise _fail(tool, action, f"'{key}' must be an id like {hint} (letters, digits, _ -).")
    return value


def validate(tool: str, args: dict[str, Any]) -> dict[str, Any]:
    """Return the cleaned arguments of a call or raise a ToolError that tells how to fix it."""
    table = PROJECT_ACTIONS if tool == "project" else LINE_ACTIONS
    action = args.get("action")
    if action not in table:
        valid = ", ".join(table)
        sample = "list" if tool == "project" else "status"
        raise ToolError(
            f"Invalid {tool} call: 'action' must be one of: {valid} (got {action!r}). "
            f"{_example(tool, sample)}"
        )
    required, optional = table[action]
    base = ("run_id",) if tool == "line" else ()
    allowed = ("action", *base, *required, *optional)
    if tool == "line" and "run_id" not in args:
        raise _fail(tool, action, "'run_id' is required (from project new_run).")
    for key in required:
        if args.get(key) is None:
            raise _fail(tool, action, f"{tool}.{action} needs '{key}'.")
    extra = [k for k in args if k not in allowed]
    if extra:
        raise _fail(
            tool,
            action,
            f"{tool}.{action} does not take {', '.join(map(repr, extra))}; "
            f"it takes: {', '.join(allowed[1:]) or 'nothing else'}.",
        )

    out: dict[str, Any] = {"action": action}
    if "run_id" in args:
        out["run_id"] = _check_id(tool, action, "run_id", args["run_id"], "r_<24 hex>")
    if "project_id" in args:
        out["project_id"] = _check_id(tool, action, "project_id", args["project_id"], "p_<24 hex>")
    if "artifact_id" in args:
        out["artifact_id"] = _check_id(
            tool, action, "artifact_id", args["artifact_id"], "a_<24 hex> (see line artifacts)"
        )
    if "topic" in args:
        if args["topic"] not in GUIDE_TOPICS:
            raise _fail(tool, action, f"'topic' must be one of: {', '.join(GUIDE_TOPICS)}.")
        out["topic"] = args["topic"]
    if args.get("kind") is not None:
        kinds = PROFILE_KINDS if tool == "project" else ARTIFACT_KINDS
        if args["kind"] not in kinds:
            raise _fail(tool, action, f"'kind' must be one of: {', '.join(kinds)}.")
        out["kind"] = args["kind"]
    for key in ("machine", "filament", "process"):
        if key in args:
            ref = args[key]
            if not isinstance(ref, str) or "/" not in ref.strip("/") or len(ref) > 300:
                raise _fail(
                    tool,
                    action,
                    f"'{key}' must be a profile as vendor/name, exactly as `printers` lists it.",
                )
            out[key] = ref.strip()
    if "bed_type" in args:
        bed = args["bed_type"]
        if not isinstance(bed, str) or not bed.strip() or len(bed) > 80:
            raise _fail(
                tool, action, "'bed_type' must be a plate name such as 'Textured PEI Plate'."
            )
        out["bed_type"] = bed.strip()
    if action == "print_setup":
        given = [k for k in ("machine", "filament", "process") if k in out]
        if given and len(given) < 3:
            raise _fail(
                tool, action, "to propose a setup give machine, filament and process together."
            )
        if "bed_type" in out and not given:
            raise _fail(tool, action, "'bed_type' goes with machine, filament and process.")
    if "name" in args:
        name = args["name"]
        if not isinstance(name, str) or not name.strip() or len(name) > 200:
            raise _fail(
                tool, action, "'name' must be a non-empty string of at most 200 characters."
            )
        out["name"] = name.strip()
    if args.get("station") is not None:
        if args["station"] not in STATIONS:
            raise _fail(tool, action, f"'station' must be one of: {', '.join(STATIONS)}.")
        out["station"] = args["station"]
    if "detail" in args:
        if args["detail"] not in ("summary", "full"):
            raise _fail(tool, action, "'detail' must be 'summary' or 'full'.")
        out["detail"] = args["detail"]
    if "timeout_s" in args:
        t = args["timeout_s"]
        if isinstance(t, bool) or not isinstance(t, int | float) or not 0 < t <= MAX_TIMEOUT_S:
            raise _fail(
                tool,
                action,
                f"'timeout_s' must be a number above 0 and at most {MAX_TIMEOUT_S:.0f}.",
            )
        out["timeout_s"] = float(t)
    if "answers" in args:
        out["answers"] = _answers(tool, action, args["answers"])
    if "input" in args:
        out["input"] = _input(tool, action, args["input"])
    if "work_id" in args:
        work_id = args["work_id"]
        if not isinstance(work_id, str) or not _WORK_ID_RE.fullmatch(work_id):
            raise _fail(
                tool,
                action,
                "'work_id' must be the id of a requested work item "
                "(blocking.work in the summary): lowercase letters, "
                "digits and _, starting with a letter.",
            )
        out["work_id"] = work_id
    if "content" in args:
        out["content"] = _content(tool, action, args["content"])
    return out


def _content(tool: str, action: str, raw: Any) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise _fail(tool, action, "'content' must be the work itself as a non-empty string.")
    try:
        size = len(raw.encode("utf-8"))
    except UnicodeEncodeError:
        raise _fail(tool, action, "'content' must be valid UTF-8 text.") from None
    if size > MAX_CONTENT_BYTES:
        raise _fail(
            tool,
            action,
            f"'content' is {size} bytes; the limit is {MAX_CONTENT_BYTES} "
            "(1 MiB). Submit a shorter version.",
        )
    return raw


def _answers(tool: str, action: str, raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict) or not raw:
        raise _fail(
            tool,
            action,
            "'answers' must be an object {question_id: reply} with at "
            "least one entry; question ids are listed in the run summary.",
        )
    answers: dict[str, str] = {}
    for key, value in raw.items():
        if isinstance(value, bool) or not isinstance(value, str | int | float):
            raise _fail(tool, action, f"the reply to {key!r} must be a string (numbers are fine).")
        answers[str(key)] = str(value)
    return answers


def _input(tool: str, action: str, raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict) or raw.get("kind") not in ("text", "image", "file"):
        raise _fail(tool, action, "'input.kind' must be 'text', 'image' or 'file'.")
    kind = raw["kind"]
    extra = [k for k in raw if k not in ("kind", "text", "path")]
    if extra:
        raise _fail(tool, action, f"input does not take {', '.join(map(repr, extra))}.")
    if kind == "text":
        text = raw.get("text")
        if not isinstance(text, str) or not text.strip() or "path" in raw:
            raise _fail(tool, action, "input kind 'text' needs a non-empty 'text' and no 'path'.")
        return {"kind": "text", "text": text}
    path = raw.get("path")
    if not isinstance(path, str) or not os.path.isabs(path) or "text" in raw:
        raise _fail(
            tool,
            action,
            f"input kind '{kind}' needs an absolute 'path' (e.g. "
            f"/Users/me/part.{'png' if kind == 'image' else 'step'}) "
            "and no 'text'.",
        )
    return {"kind": kind, "path": path}


# --------------------------------------------------------------------------- handlers


class Image(NamedTuple):
    png: bytes  # the picture's bytes (PNG unless ``mime`` says JPEG; the name is historical)
    width: int
    height: int
    mime: str = "image/png"


class Result(tuple):
    """``(text, structured content)``, plus ``images`` shown to the model after the text."""

    images: tuple[Image, ...]

    def __new__(cls, text: str, structured: Any, images: tuple[Image, ...] = ()) -> Self:
        self = super().__new__(cls, (text, structured))
        self.images = tuple(images)
        return self


class Backend:
    """What the handlers need from the daemon link; async so the server never blocks."""

    async def request(self, method: str, path: str, body: Any | None = None) -> Any: ...

    async def wait_for_run(self, rid: str, timeout_s: float) -> tuple[dict[str, Any], bool, bool]:
        """``(summary, timed_out, daemon_restarted)``"""
        raise NotImplementedError

    async def request_bytes(self, path: str) -> bytes:
        """GET a file (artifact content) and return its bytes."""
        raise NotImplementedError


def _project_brief(p: dict[str, Any]) -> dict[str, Any]:
    return {"id": p["id"], "name": p["name"], "runs": len(p.get("run_ids", []))}


def _corrupt_note(corrupt: list[dict[str, Any]]) -> str:
    """Damaged projects/runs the daemon set aside: say so, they would otherwise just be missing."""
    if not corrupt:
        return ""
    shown = ", ".join(f"{c['kind']} {c['id']}" for c in corrupt[:5])
    more = f" (+{len(corrupt) - 5} more)" if len(corrupt) > 5 else ""
    return (
        f"\nWarning: {_plural(len(corrupt), 'item')} on disk could not be read and "
        f"{'is' if len(corrupt) == 1 else 'are'} skipped: {shown}{more}. Tell the user; "
        "everything else works."
    )


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


async def handle_project(backend: Backend, args: dict[str, Any]) -> Result:
    action = args["action"]
    if action == "list":
        data = await backend.request("GET", "/v1/projects")
        projects = [_project_brief(p) for p in data["projects"]]
        corrupt = data.get("corrupt") or []
        note = _corrupt_note(corrupt)
        if not projects:
            return (
                "No projects yet. Next: project create with a name." + note,
                {"projects": [], "total": 0, **({"corrupt": corrupt} if corrupt else {})},
            )
        shown = projects[-MAX_LISTED:]
        lines = [
            f"{_plural(len(projects), 'project')}"
            + (f" (last {len(shown)} shown)" if len(shown) < len(projects) else "")
            + ":"
        ]
        lines += [f"- {p['id']} '{p['name']}' ({_plural(p['runs'], 'run')})" for p in shown]
        lines.append("Next: project get, or project new_run to start a run." + note)
        return "\n".join(lines), {
            "projects": shown,
            "total": len(projects),
            **({"corrupt": corrupt} if corrupt else {}),
        }
    if action == "guide":
        topic = args["topic"]
        text = read_guide(topic)
        if text is None:
            have = ", ".join(t for t in GUIDE_TOPICS if read_guide(t) is not None)
            note = f"The '{topic}' guide is not available yet in this build. Available: {have}."
            return note, {"topic": topic, "available": False}
        return text, {"topic": topic, "chars": len(text)}
    if action == "printers":
        return await _printers(backend, args)
    if action == "print_setup":
        return await _print_setup(backend, args)
    if action == "create":
        p = await backend.request("POST", "/v1/projects", {"name": args["name"]})
        brief = _project_brief(p)
        text = (
            f"Created project {brief['id']} '{brief['name']}'. "
            "Next: project new_run with this project_id."
        )
        return text, brief
    if action == "get":
        p = await backend.request("GET", f"/v1/projects/{args['project_id']}")
        brief = {**_project_brief(p), "run_ids": p.get("run_ids", [])[-10:]}
        latest = ", ".join(brief["run_ids"]) or "none"
        text = (
            f"Project {brief['id']} '{brief['name']}': {_plural(brief['runs'], 'run')}. "
            f"Latest runs: {latest}. Next: project new_run, or line status with a run_id."
        )
        return text, brief
    run = await backend.request("POST", f"/v1/projects/{args['project_id']}/runs")
    out = {"run_id": run["id"], "project_id": run["project_id"], "status": run["status"]}
    text = (
        f"Created run {run['id']} in project {run['project_id']} (idle). "
        "Next: line add_input with the design request, then line advance."
    )
    return text, out


def _ref(text: str) -> dict[str, str]:
    vendor, _, name = text.partition("/")
    return {"vendor": vendor, "name": name}


def _ref_text(item: dict[str, Any]) -> str:
    return f"{item['vendor']}/{item['name']}"


MAX_PRINTERS_LISTED = 15


async def _printers(backend: Backend, args: dict[str, Any]) -> Result:
    kind = args["kind"]
    query = {"kind": kind, "q": args.get("name", ""), "limit": MAX_PRINTERS_LISTED}
    if "machine" in args:
        if kind == "machine":
            raise _fail("project", "printers", "'machine' only filters filament and process.")
        query["machine"] = args["machine"]
    data = await backend.request("GET", "/v1/print/profiles?" + urlencode(query))
    items = data["items"]
    scope = f" that fit {args['machine']}" if "machine" in args else ""
    if not items:
        return (
            (
                f"No {kind} profiles{scope} match {args.get('name', '')!r}. Try a shorter or "
                "different name (a model like 'MK4S', a material like 'PLA', a layer like '0.20')."
            ),
            {"kind": kind, "items": [], "count": 0},
        )
    lines = [f"{len(items)} {kind} profile(s){scope}, as vendor/name:"]
    for it in items:
        mark = " [compatibility unknown: the slicer decides]" if it["compat"] == "unknown" else ""
        lines.append(f"- {_ref_text(it)}{mark}")
    if len(items) >= MAX_PRINTERS_LISTED:
        lines.append("(more may exist: narrow with name)")
    lines.append(
        "Next: pick with the user, then project print_setup with machine, filament, process."
        if kind != "machine"
        else "Next: printers kind=filament and kind=process with machine=<this one>."
    )
    brief = [{"id": _ref_text(it), "compat": it["compat"]} for it in items]
    return "\n".join(lines), {"kind": kind, "items": brief, "count": len(items)}


def _setup_line(setup: dict[str, Any]) -> str:
    bed = setup["bed_type"] or "(not chosen yet)"
    return (
        f"machine {_ref_text(setup['machine'])}, filament {_ref_text(setup['filament'])}, "
        f"process {_ref_text(setup['process'])}, bed {bed}"
    )


def _temps_text(data: dict[str, Any]) -> str:
    """Temperatures, how the plate was decided and what looks odd, in a few short lines."""
    t, bed = data.get("temperatures"), data.get("bed")
    if not t or not bed:
        return ""

    def pair(a: Any, b: Any) -> str:
        return "?" if a is None else f"{a:g}" + (f"/{b:g}" if b is not None and b != a else "")

    lines = [f"Nozzle {pair(t['nozzle_c'], t['nozzle_initial_c'])} C."]
    if bed["chosen"] and t["bed_c"] is not None:
        lines.append(f"Bed {pair(t['bed_c'], t['bed_initial_c'])} C on {t['plate']}.")
    elif bed["chosen"]:
        lines.append(f"Bed on {t['plate']}: the filament profile defines no temperature for it.")
    if not bed["chosen"]:
        shown = [
            f"{o['plate']} {o['temp_c']:g} C"
            for o in bed["options"]
            if o["level"] and (o["temp_c"] or 0) > 0
        ]
        lines.append(
            "Bed plate NOT chosen ("
            + bed["reason"]
            + "): the user picks it on the card"
            + (f" from: {', '.join(shown)}." if shown else ".")
        )
    else:
        lines.append(bed["reason"] + ".")
    lines += ["Warning: " + w["message"] for w in t["warnings"]]
    return " ".join(lines)


async def _print_setup(backend: Backend, args: dict[str, Any]) -> Result:
    if "machine" not in args:
        data = await backend.request("GET", "/v1/print/setup")
        setup = data["setup"]
        if setup is None:
            return (
                (
                    "No print setup yet. Ask the user which printer and material they print "
                    "with, find profiles with project printers, then project print_setup with "
                    "machine, filament and process."
                ),
                {"setup": None},
            )
        state = "confirmed by the user before" if setup["confirmed"] else "NOT confirmed"
        return (
            (
                f"Print setup ({state}): {_setup_line(setup)}. {_temps_text(data)} The user "
                "confirms it for each run when the line asks (or in the app); you cannot."
            ),
            data,
        )
    body = {
        "machine": _ref(args["machine"]),
        "filament": _ref(args["filament"]),
        "process": _ref(args["process"]),
    }  # never "confirmed": the AI proposes, the user confirms
    if "bed_type" in args:
        body["bed_type"] = args["bed_type"]  # absent: the profile's evidence decides, or the user
    data = await backend.request("PUT", "/v1/print/setup", body)
    return (
        (
            f"Proposed print setup (NOT confirmed): {_setup_line(data['setup'])}. "
            f"{_temps_text(data)} The user is asked to confirm it when the line reaches "
            "printability. Next: line advance."
        ),
        data,
    )


def _memory(backend: Backend) -> WorkMemory:
    return backend.__dict__.setdefault("_work_memory", WorkMemory())


def _passed_checks(run: dict[str, Any], station: str | None) -> list[str]:
    """Ids of the checks that passed at the stopped station (its latest attempt)."""
    for st in run.get("stations", []):
        if st.get("id") == station and st.get("attempts"):
            gate = st["attempts"][-1].get("gate") or {}
            return [c["id"] for c in gate.get("checks", []) if c.get("status") == "passed"]
    return []


async def _view(backend: Backend, rid: str, detail: str) -> Result:
    summary = await backend.request("GET", f"/v1/runs/{rid}/summary")
    if detail == "full":
        # the stopped station in full (every check, question and request; passing checks on one
        # line), not the whole Run: that dump was 16 000 characters for a handful of facts
        run = await backend.request("GET", f"/v1/runs/{rid}")
        passed = _passed_checks(run, summary.get("halted_at"))
        text = render_summary(_memory(backend).dedupe_record(summary), full=True, passed=passed)
        return text, {**summary, "passed_checks": passed}
    summary = _memory(backend).dedupe(summary)
    return render_summary(summary), summary


async def _artifacts(backend: Backend, rid: str, args: dict[str, Any]) -> Result:
    query = "current=true"
    for key in ("station", "kind"):
        if key in args:
            query += f"&{key}={args[key]}"
    items = (await backend.request("GET", f"/v1/runs/{rid}/artifacts?{query}"))["artifacts"]
    if not items:
        return "No current artifacts match. Next: line status.", {"artifacts": [], "total": 0}
    shown = items[:MAX_ARTIFACT_LINES]
    lines = [f"{_plural(len(items), 'current artifact')}:"]
    lines += [f"{a['id']} {a['kind']} {a['station']} {a['size_bytes']} B" for a in shown]
    if len(items) > len(shown):
        lines.append(f"(+{len(items) - len(shown)} more: narrow with station or kind)")
    lines.append("Next: line view with an artifact_id.")
    brief = [
        {"id": a["id"], "kind": a["kind"], "station": a["station"], "size_bytes": a["size_bytes"]}
        for a in shown
    ]
    return "\n".join(lines), {"artifacts": brief, "total": len(items)}


INPUT_KINDS = ("input_text", "input_image", "input_file")


async def _view_input(backend: Backend, rid: str, art: dict[str, Any]) -> Result:
    """Something the USER supplied, as far as it can be shown safely (the daemon does the work in
    its sandbox: text, a small picture, the measurements and a contact sheet of a model)."""
    aid = art["id"]
    try:
        p = await backend.request("GET", f"/v1/runs/{rid}/artifacts/{aid}/preview")
    except DaemonError as exc:
        if exc.status == 422:  # an unreadable file: say so, with what to ask the user
            raise ToolError(
                f"{aid} ({art['kind']}) cannot be shown: {exc.message}. {exc.hint or ''}".strip()
            ) from None
        raise
    head = f"{aid}: {art['kind']} '{p['name']}' ({p['size_bytes']} bytes)"
    meta = {"id": aid, "kind": art["kind"], "name": p["name"], "view": p["kind"]}
    if p["kind"] == "text":
        note = ""
        if p["truncated"]:
            note = f"\n[truncated: first {MAX_VIEW_TEXT_CHARS} characters]"
        return f"{head}\n{p['text']}{note}", {
            **meta,
            "chars": len(p["text"]),
            "truncated": p["truncated"],
        }
    if p["kind"] == "unsupported":
        return f"{head}: {p['note']}", meta
    shown = Image(base64.b64decode(p["data"]), p["width"], p["height"], p["mime"])
    if p["kind"] == "image":
        extra = f" (first of {p['frames']} frames)" if p["frames"] > 1 else ""
        text = (
            f"{head}, {p['orig_width']}x{p['orig_height']} px {p['format']}{extra}, shown as "
            f"{p['width']}x{p['height']} px. A photo shows shape and proportions, never "
            "dimensions: every size you read off it is `inferred`."
        )
        return Result(text, {**meta, "width": p["width"], "height": p["height"]}, (shown,))
    m = p["measurements"]
    sx, sy, sz = (f"{v:g}" for v in m["size"])
    text = (
        f"{head}: bounding box {sx} x {sy} x {sz} mm, volume {m['volume_mm3']:.0f} mm3, "
        f"{'watertight' if m['watertight'] else 'NOT watertight'}, {m['solids']} solid(s); "
        f"contact sheet (iso, front, top, right) {p['width']}x{p['height']} px. The file has no "
        "unit: read as millimetres; confirm the scale with the user."
    )
    return Result(text, {**meta, "measurements": m}, (shown,))


async def _view_artifact(backend: Backend, rid: str, aid: str) -> Result:
    items = (await backend.request("GET", f"/v1/runs/{rid}/artifacts"))["artifacts"]
    art = next((a for a in items if a["id"] == aid), None)
    if art is None:
        raise ToolError(
            f"Run {rid} has no artifact {aid}. Hint: line artifacts lists the ids "
            f"(kind=render for pictures). {_example('line', 'artifacts')}"
        )
    kind = art["kind"]
    if kind in INPUT_KINDS:
        return await _view_input(backend, rid, art)
    head = f"{aid}: {kind} from {art['station']} attempt {art['attempt']}"
    meta = {k: art[k] for k in ("id", "kind", "station", "path", "size_bytes", "sha256")}
    if kind == "render":
        png, width, height = fit_png(
            await backend.request_bytes(f"/v1/runs/{rid}/artifacts/{aid}/content")
        )
        sheet = art.get("meta", {}).get("sheet")
        text = f"{head}, {sheet + ' sheet, ' if sheet else ''}{width}x{height} px PNG."
        return Result(
            text, {**meta, "width": width, "height": height}, (Image(png, width, height),)
        )
    if kind in TEXT_KINDS:
        raw = await backend.request_bytes(f"/v1/runs/{rid}/artifacts/{aid}/content")
        body = raw.decode("utf-8", errors="replace")
        note = ""
        if len(body) > MAX_VIEW_TEXT_CHARS:
            note = (
                f"\n[truncated: first {MAX_VIEW_TEXT_CHARS} of {len(body)} characters; "
                f"the file is at {art['path']} in the run directory]"
            )
            body = body[:MAX_VIEW_TEXT_CHARS]
        return f"{head}\n{body}{note}", {**meta, "chars": len(body), "truncated": bool(note)}
    text = (
        f"{head}: {art['size_bytes']} bytes, sha256 {art['sha256'][:16]}..., path "
        f"{art['path']}. Binary or user files are not sent; tell the user where it is."
    )
    return text, meta


async def handle_line(backend: Backend, args: dict[str, Any]) -> Result:
    action, rid = args["action"], args["run_id"]
    if action == "view":
        return await _view_artifact(backend, rid, args["artifact_id"])
    if action == "artifacts":
        return await _artifacts(backend, rid, args)
    detail = args.get("detail", "summary")
    base = f"/v1/runs/{rid}"
    prefix = ""
    extra: dict[str, Any] = {}
    if action == "wait":
        summary, timed_out, restarted = await backend.wait_for_run(
            rid, args.get("timeout_s", DEFAULT_TIMEOUT_S)
        )
        if restarted:
            prefix += (
                "Note: the daemon was restarted while waiting; any station in flight was "
                "interrupted and needs line retry.\n"
            )
        if timed_out:
            prefix += "Timed out: the run is still running. Call line wait again.\n"
            extra["timed_out"] = True
        if detail == "full":
            text, structured = await _view(backend, rid, "full")
        else:
            structured = _memory(backend).dedupe(summary)
            text = render_summary(structured)
        if (
            isinstance(structured, dict)
            and waits_for_decision(structured)
            and _memory(backend).seen_decision_wait(structured)
        ):
            text = f"Run {rid}: {STILL_WAITING}."
        return prefix + text, (
            {**structured, **extra} if isinstance(structured, dict) else structured
        )
    if action == "add_input":
        made = await backend.request("POST", f"{base}/inputs", args["input"])
        prefix = f"Input added ({made['input_id']}).\n"
        extra["input_id"] = made["input_id"]
    elif action == "advance":
        await backend.request("POST", f"{base}/advance")
    elif action == "retry":
        await backend.request("POST", f"{base}/retry", {"station": args.get("station")})
    elif action == "rerun":
        await backend.request("POST", f"{base}/rerun", {"station": args["station"]})
    elif action == "answer":
        await backend.request("POST", f"{base}/answers", {"answers": args["answers"]})
    elif action == "submit":
        made = await backend.request(
            "POST",
            f"{base}/submissions",
            {"station": args["station"], "work_id": args["work_id"], "content": args["content"]},
        )
        # a submission changes nothing a status would show: the answer is one short line
        state = await backend.request("GET", f"{base}/summary")
        version = made.get("version")
        text = (
            f"Stored{f' v{version}' if version else ''} for {args['station']}/{args['work_id']}; "
            + _after_submit(state, args["station"])
        )
        return text, {
            "submission_id": made["submission_id"],
            "version": version,
            "status": state["status"],
        }
    elif action == "cancel":
        await backend.request("POST", f"{base}/cancel")
    text, structured = await _view(backend, rid, detail)
    if (
        action == "status"
        and isinstance(structured, dict)
        and waits_for_decision(structured)
        and _memory(backend).seen_decision_wait(structured)
    ):
        text = f"Run {rid}: {STILL_WAITING}."
    if action == "submit" and isinstance(structured, dict):
        text += "\n" + _after_submit(structured, args["station"])
    if isinstance(structured, dict) and extra:
        structured = {**structured, **extra}
    return prefix + text, structured


def _after_submit(summary: dict[str, Any], station: str) -> str:
    """A submission never moves the line; say which call does."""
    status, halted_at = summary["status"], summary.get("halted_at")
    if status == "waiting_agent":
        return "next: submit any other requested work, then line advance."
    if status == "halted":
        rank = {s: i for i, s in enumerate(STATIONS)}
        target = min((station, halted_at or station), key=lambda s: rank[s])
        return f"next: line rerun station={target} (nothing was re-checked yet)."
    if status in ("completed", "cancelled"):
        return "the run is over; nothing will read it."
    return "the station reads your latest submission when it runs."


HANDLERS: dict[str, Callable[[Backend, dict[str, Any]], Awaitable[Result]]] = {
    "project": handle_project,
    "line": handle_line,
}


async def call(backend: Backend, name: str, arguments: dict[str, Any] | None) -> Result:
    if name not in HANDLERS:
        raise ToolError(f"Unknown tool {name!r}. Available tools: project, line.")
    args = validate(name, arguments or {})
    try:
        reply = await HANDLERS[name](backend, args)
        return reply if isinstance(reply, Result) else Result(*reply)
    except DaemonError as exc:
        if exc.status == 404 and not exc.hint:
            raise ToolError(
                f"{exc} Hint: run ids come from project new_run, project ids from "
                "project create or list; project get lists a project's runs."
            ) from None
        raise

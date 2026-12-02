"""The print endpoints (``/v1/print/*``, ``/v1/runs/{rid}/options``): API.md, "Print".

They answer three questions for the app and the MCP server: is the slicer ready and current,
which printer, material and process profiles exist (and fit together), and what is the print
setup / calibration. Nothing here prints or slices; the stations do.

Trust rule: the AI may PROPOSE a setup (``confirmed=false``). Only the app writes
``confirmed=true`` (and ``measured=true`` for a calibration): a request that identifies itself
as the MCP client (``X-Cadai-Client: mcp``) is refused when it asks for either.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from cadai_core.backends.api import ProfileKind, ProfileRef
from cadai_core.contracts import StationId
from cadai_core.daemon.activity import CLIENT_HEADER
from cadai_core.daemon.errors import ApiError, invalid_request
from cadai_core.printing import Calibration, PrintSetup

log = logging.getLogger("cadai_core.daemon")

MAX_PROFILES = 100
DEFAULT_PROFILES = 20
#: Keys shown by ``/profiles/resolve``: the facts a person weighs when picking (data).
SUMMARY_KEYS: dict[str, tuple[str, ...]] = {
    "machine": ("nozzle_diameter", "printable_area", "printable_height", "default_bed_type"),
    "filament": (
        "filament_type",
        "nozzle_temperature",
        "nozzle_temperature_initial_layer",
        "filament_max_volumetric_speed",
        "textured_plate_temp",
        "cool_plate_temp",
        "hot_plate_temp",
    ),
    "process": (
        "layer_height",
        "initial_layer_print_height",
        "wall_loops",
        "sparse_infill_density",
        "sparse_infill_pattern",
        "enable_support",
        "support_type",
        "brim_type",
    ),
}


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProfileIn(_Body):
    vendor: Annotated[str, Field(min_length=1, max_length=200)]
    name: Annotated[str, Field(min_length=1, max_length=300)]


class SetupBody(_Body):
    machine: ProfileIn
    filament: ProfileIn
    process: ProfileIn
    #: None: the daemon chooses from the filament's own temperatures, or leaves it for the user
    #: (stored as ""): see slicer/bedtype.py.
    bed_type: Annotated[str | None, Field(min_length=1, max_length=80)] = None
    confirmed: StrictBool = False
    note: Annotated[str | None, Field(max_length=500)] = None


class CalibrationBody(_Body):
    machine: ProfileIn
    filament: ProfileIn
    max_overhang_deg: Annotated[float, Field(ge=20, le=85)] = 45.0
    max_bridge_mm: Annotated[float, Field(ge=1, le=200)] = 10.0
    min_clearance_mm: Annotated[float, Field(ge=0.05, le=2.0)] = 0.3
    hole_shrink_mm: Annotated[float, Field(ge=-1.0, le=1.0)] = 0.0
    measured: StrictBool = False


class OptionsBody(_Body):
    print: StrictBool


_SETUP_EXAMPLE = (
    '{"machine": {"vendor": "Prusa", "name": "Prusa MK4S 0.4 nozzle"}, "filament": {...}, '
    '"process": {...}, "bed_type": "Textured PEI Plate"}'
)


def _ref(kind: ProfileKind, item: ProfileIn) -> ProfileRef:
    return ProfileRef(kind=kind, vendor=item.vendor, name=item.name)


def split_ref(kind: ProfileKind, text: str, field: str) -> tuple[str, str]:
    """``"vendor/name"`` -> ``(vendor, name)``. Vendors never contain a slash; names may."""
    vendor, sep, name = text.partition("/")
    if not sep or not vendor.strip() or not name.strip():
        raise invalid_request(
            f"invalid {field}: expected 'vendor/name' (as listed by /v1/print/profiles)",
            f"Example: {field}=Prusa/Prusa MK4S 0.4 nozzle",
        )
    return vendor.strip(), name.strip()


def _calls_as_mcp(request: Request) -> bool:
    return request.headers.get(CLIENT_HEADER, "").strip().lower() == "mcp"


def bed_info(backend: Any, setup: PrintSetup) -> dict[str, Any]:
    """How the plate was decided and what the G-code will command, for the app and the AI."""
    from dataclasses import asdict

    choice = backend.choose_bed_type(setup.machine, setup.filament)
    plate = setup.bed_type or choice.bed_type
    temps = backend.temperatures(setup.filament, plate)
    return {
        "bed": {
            "chosen": plate is not None,
            "bed_type": plate,
            "reason": (
                choice.reason
                if plate == choice.bed_type
                else f"tabla tipi: {plate} — kurulumda belirtilmiş"
                if plate
                else choice.reason
            ),
            "options": [asdict(o) for o in choice.options],
        },
        "temperatures": asdict(temps),
    }


def _first(v: Any) -> Any:
    return v[0] if isinstance(v, list) and len(v) == 1 else v


def _summary(values: dict[str, Any], kind: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in SUMMARY_KEYS[kind]:
        if key not in values:
            continue
        v = values[key]
        if key == "printable_area" and isinstance(v, list):
            try:
                pts = [tuple(float(c) for c in str(p).lower().split("x")) for p in v]
                out["bed_size_mm"] = [
                    max(p[0] for p in pts) - min(p[0] for p in pts),
                    max(p[1] for p in pts) - min(p[1] for p in pts),
                ]
                continue
            except ValueError:
                pass
        out[key] = _first(v)
    return out


class UpdateJob:
    """The one slicer update that may run at a time, and what it is doing."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.state = "idle"  # idle | running | done | failed
        self.message = ""
        self.started_at: float | None = None
        self.finished_at: float | None = None
        self.result: dict[str, Any] | None = None
        self.expect_bytes: int = 0

    def snapshot(self, downloads: Path | None) -> dict[str, Any]:
        with self._lock:
            out: dict[str, Any] = {
                "state": self.state,
                "message": self.message,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "result": self.result,
                "progress": None,
            }
            running, expect = self.state == "running", self.expect_bytes
        if running and expect and downloads is not None and downloads.is_dir():
            have = max((p.stat().st_size for p in downloads.glob("*.part")), default=0)
            out["progress"] = round(min(have / expect, 1.0), 3) if have else None
        return out

    def start(self) -> bool:
        with self._lock:
            if self.state == "running":
                return False
            self.state, self.message = "running", "Güncelleme denetleniyor"
            self.started_at, self.finished_at = time.time(), None
            self.result, self.expect_bytes = None, 0
            return True

    def update(self, *, message: str | None = None, expect_bytes: int | None = None) -> None:
        with self._lock:
            if message is not None:
                self.message = message
            if expect_bytes is not None:
                self.expect_bytes = expect_bytes

    def finish(self, ok: bool, message: str, result: dict[str, Any]) -> None:
        with self._lock:
            self.state = "done" if ok else "failed"
            self.message, self.result, self.finished_at = message, result, time.time()


def build_routes(
    d: Any, env: Any, *, check_updates: bool, parse: Callable[..., Any]
) -> list[Route]:
    """The print routes of a daemon. ``d``: the daemon context; ``env``: a ``PrintEnv``
    (None: every print route answers 503); ``parse``: the app's body parser."""
    job = UpdateJob()
    update_info: dict[str, Any] = {
        "checked": False,
        "update_available": None,
        "latest": None,
        "error": None,
        "at": None,
    }

    def need_env() -> Any:
        if env is None:
            raise ApiError(503, "unavailable", "printing is not configured in this daemon")
        return env

    def backend_or_409() -> Any:
        from cadai_core.stations._print_io import SlicerNotReady

        try:
            return need_env().slicer_provider()
        except SlicerNotReady as exc:
            raise ApiError(
                409,
                "slicer_not_ready",
                f"the slicer is not ready: {exc}",
                "install it: POST /v1/print/slicer/update (the app: Settings)",
            ) from None

    # ------------------------------------------------------------------ status / update

    def refresh_update_info() -> None:
        try:
            check = need_env().manager().check_latest()
            update_info.update(
                checked=True,
                update_available=check.update_available,
                latest=check.latest.version if check.latest else None,
                error=None,
                at=time.time(),
                size=check.latest.size if check.latest else 0,
            )
        except Exception as exc:  # noqa: BLE001 - no network is normal: stay silent, say why
            update_info.update(checked=True, error=f"{type(exc).__name__}: {exc}", at=time.time())

    def status_body() -> dict[str, Any]:
        manager = need_env().manager()
        st = manager.status()
        downloads = manager.layout.downloads
        return {
            "ready": st.active is not None,
            "slicer": st.model_dump(mode="json"),
            "update": dict(update_info),
            "update_job": job.snapshot(downloads),
        }

    async def status(request: Request) -> Response:
        need_env()
        if request.query_params.get("check", "").lower() in ("1", "true"):
            await d.io(refresh_update_info)
        return JSONResponse(await d.io(status_body))

    def run_update() -> None:
        manager = env.manager()
        try:
            check = manager.check_latest()
            if check.latest is not None:
                job.update(expect_bytes=check.latest.size)
            if not check.update_available and check.active is not None:
                job.finish(
                    True,
                    f"Dilimleyici güncel ({check.active}).",
                    {"ok": True, "active": check.active, "changed": False},
                )
                return
            job.update(
                message="Dilimleyici indiriliyor, doğrulanıyor ve duman testinden geçiriliyor"
            )
            res = manager.update()
            changed = res.ok and res.active != check.active
            message = (
                f"Dilimleyici {res.active} etkin."
                if res.ok
                else f"Güncelleme olmadı: {res.error}. Önceki sürüm kalıyor ({res.active})."
            )
            job.finish(res.ok, message, {**res.model_dump(mode="json"), "changed": changed})
        except Exception as exc:  # noqa: BLE001 - a failed update never leaves the job "running"
            log.warning("slicer update failed: %s", exc)
            active = manager.status().active
            job.finish(
                False,
                f"Güncelleme olmadı: {exc}. Önceki sürüm kalıyor ({active}).",
                {"ok": False, "active": active, "error": str(exc), "changed": False},
            )
        finally:
            refresh_update_info()

    async def slicer_update(request: Request) -> Response:
        need_env()
        if not job.start():
            raise ApiError(
                409, "conflict", "a slicer update is already running", "see GET /v1/print/status"
            )
        threading.Thread(target=run_update, name="slicer-update", daemon=True).start()
        return JSONResponse({"state": "running"}, status_code=202)

    # ------------------------------------------------------------------ profiles

    def kind_param(request: Request) -> ProfileKind:
        raw = request.query_params.get("kind", "")
        try:
            return ProfileKind(raw)
        except ValueError:
            raise invalid_request(
                f"invalid query parameter 'kind': {raw!r}", "one of: machine, filament, process"
            ) from None

    def int_param(request: Request, name: str, default: int, hi: int) -> int:
        raw = request.query_params.get(name)
        if raw is None:
            return default
        if not raw.isdigit() or not 1 <= int(raw) <= hi:
            raise invalid_request(f"invalid query parameter '{name}'", f"an integer from 1 to {hi}")
        return int(raw)

    def machine_ref(backend: Any, text: str) -> ProfileRef:
        vendor, name = split_ref(ProfileKind.MACHINE, text, "machine")
        ref = ProfileRef(kind=ProfileKind.MACHINE, vendor=vendor, name=name)
        try:
            backend.resolve(ref)
        except Exception as exc:  # noqa: BLE001
            raise invalid_request(
                f"unknown machine profile: {exc}", "list them: kind=machine"
            ) from None
        return ref

    def list_profiles(request: Request) -> dict[str, Any]:
        q = request.query_params
        kind = kind_param(request)
        limit = int_param(request, "limit", DEFAULT_PROFILES, MAX_PROFILES)
        backend = backend_or_409()
        query, vendor = q.get("q", ""), q.get("vendor") or None
        machine = q.get("machine")
        if machine and kind is ProfileKind.MACHINE:
            raise invalid_request("'machine' only filters filament and process profiles")
        if machine:
            m = machine_ref(backend, machine)
            process = None
            if q.get("process") and kind is ProfileKind.FILAMENT:
                pv, pn = split_ref(ProfileKind.PROCESS, q["process"], "process")
                process = ProfileRef(kind=ProfileKind.PROCESS, vendor=pv, name=pn)
            found = backend.compatible_profiles(
                m, kind, query, limit, vendor=vendor, process=process
            )
            items = [{"vendor": r.vendor, "name": r.name, "compat": c.value} for r, c in found]
        else:
            refs = backend.search_profiles(kind, query, vendor, limit)
            items = [{"vendor": r.vendor, "name": r.name, "compat": None} for r in refs]
        return {"kind": kind.value, "items": items, "count": len(items), "limit": limit}

    async def profiles(request: Request) -> Response:
        return JSONResponse(await d.io(list_profiles, request))

    def resolve_profiles(request: Request) -> dict[str, Any]:
        q = request.query_params
        backend = backend_or_409()
        refs: dict[str, ProfileRef] = {}
        for kind in ProfileKind:
            if q.get(kind.value):
                v, n = split_ref(kind, q[kind.value], kind.value)
                refs[kind.value] = ProfileRef(kind=kind, vendor=v, name=n)
        if not refs:
            raise invalid_request(
                "give at least one of machine, filament, process",
                "Example: ?machine=Prusa/Prusa MK4S 0.4 nozzle&process=Prusa/0.20mm SPEED @MK4S 0.4",
            )
        out: dict[str, Any] = {}
        for key, ref in refs.items():
            try:
                out[key] = {
                    "vendor": ref.vendor,
                    "name": ref.name,
                    "values": _summary(backend.resolve(ref).values, key),
                }
            except Exception as exc:  # noqa: BLE001
                raise invalid_request(f"cannot resolve {key} profile: {exc}") from None
        if "machine" in refs and "process" in refs:
            out["limits"] = backend.limits(refs["machine"], refs["process"]).model_dump(mode="json")
        if "filament" in refs:
            plate = q.get("bed_type") or None
            choice = (
                backend.choose_bed_type(refs["machine"], refs["filament"])
                if "machine" in refs
                else None
            )
            plate = plate or (choice.bed_type if choice else None)
            from dataclasses import asdict

            out["temperatures"] = asdict(backend.temperatures(refs["filament"], plate))
            if choice is not None:
                out["bed"] = {
                    "bed_type": choice.bed_type,
                    "reason": choice.reason,
                    "options": [asdict(o) for o in choice.options],
                }
                if "limits" in out:  # no silent default: None means the user has to pick
                    out["limits"]["bed_type"] = choice.bed_type
        if len(refs) == 3:
            three = getattr(backend, "compatibility", None)
            if three is not None:
                out["compat"] = three(refs["machine"], refs["filament"], refs["process"]).value
            else:
                ok = backend.compatible(refs["machine"], refs["filament"], refs["process"])
                out["compat"] = "yes" if ok else "no"
        return out

    async def resolve(request: Request) -> Response:
        return JSONResponse(await d.io(resolve_profiles, request))

    # ------------------------------------------------------------------ setup

    async def get_setup(request: Request) -> Response:
        from cadai_core.stations.print_store import PrintStoreError

        store = need_env().store
        try:
            setup = await d.io(store.load_setup)
        except PrintStoreError as exc:
            raise ApiError(422, "corrupt", str(exc), "send a new setup with PUT") from None
        if setup is None:
            return JSONResponse({"setup": None})
        return JSONResponse(await d.io(setup_body, setup))

    def validate_setup(setup: PrintSetup) -> list[str]:
        """Problems a ready slicer finds; an unready slicer finds none (the station asks later)."""
        from cadai_core.slicer.profiles import BED_TEMP_KEYS
        from cadai_core.stations._print_io import SlicerNotReady

        problems = []
        if setup.bed_type and setup.bed_type not in BED_TEMP_KEYS:
            problems.append(
                f"bed_type {setup.bed_type!r} is not a plate name; use one of: "
                + ", ".join(BED_TEMP_KEYS)
            )
        try:
            backend = need_env().slicer_provider()
        except SlicerNotReady:
            return problems
        for ref in (setup.machine, setup.filament, setup.process):
            try:
                backend.resolve(ref)
            except Exception as exc:  # noqa: BLE001
                problems.append(f"{ref.kind.value} profile {ref.name!r}: {exc}")
        if not problems and not backend.compatible(setup.machine, setup.filament, setup.process):
            problems.append("the machine, filament and process profiles are not compatible")
        return problems

    def choose_bed(machine: ProfileRef, filament: ProfileRef) -> str:

        try:
            backend = need_env().slicer_provider()
            return backend.choose_bed_type(machine, filament).bed_type or ""
        except Exception:  # noqa: BLE001 - unready slicer or unknown profile: validation says so
            return ""

    def setup_body(setup: PrintSetup) -> dict[str, Any]:

        out: dict[str, Any] = {"setup": setup.model_dump(mode="json")}
        try:
            out |= bed_info(need_env().slicer_provider(), setup)
        except Exception as exc:  # noqa: BLE001 - the card is built by the station anyway
            log.debug("no bed information for the setup response: %s", exc)
        return out

    async def put_setup(request: Request) -> Response:
        store = need_env().store
        body = await parse(request, SetupBody, _SETUP_EXAMPLE)
        if body.confirmed and _calls_as_mcp(request):
            raise ApiError(
                403,
                "forbidden",
                "only the user can confirm a print setup",
                "the MCP client may only propose one (confirmed=false); the user confirms it in "
                "the app or answers the confirmation card",
            )
        bed = body.bed_type
        if bed is None:  # nobody named a plate: the profile's own evidence decides, or the user
            bed = await d.io(
                choose_bed,
                _ref(ProfileKind.MACHINE, body.machine),
                _ref(ProfileKind.FILAMENT, body.filament),
            )
        try:
            setup = PrintSetup(
                machine=_ref(ProfileKind.MACHINE, body.machine),
                filament=_ref(ProfileKind.FILAMENT, body.filament),
                process=_ref(ProfileKind.PROCESS, body.process),
                bed_type=bed,
                confirmed=body.confirmed,
                note=body.note,
            )
        except ValidationError as exc:
            raise invalid_request(
                f"invalid setup: {exc.errors(include_url=False)[0]['msg']}"
            ) from None
        problems = await d.io(validate_setup, setup)
        if problems:
            raise invalid_request("invalid setup: " + "; ".join(problems), _SETUP_EXAMPLE)
        await d.io(store.save_setup, setup)
        return JSONResponse(await d.io(setup_body, setup))

    # ------------------------------------------------------------------ calibration

    def calibration_refs(request: Request) -> tuple[ProfileRef, ProfileRef]:
        q = request.query_params
        if not q.get("machine") or not q.get("filament"):
            raise invalid_request(
                "'machine' and 'filament' are required",
                "Example: ?machine=Prusa/Prusa MK4S 0.4 nozzle&filament=Prusa/Generic PLA @Prusa MK4S",
            )
        mv, mn = split_ref(ProfileKind.MACHINE, q["machine"], "machine")
        fv, fn = split_ref(ProfileKind.FILAMENT, q["filament"], "filament")
        return (
            ProfileRef(kind=ProfileKind.MACHINE, vendor=mv, name=mn),
            ProfileRef(kind=ProfileKind.FILAMENT, vendor=fv, name=fn),
        )

    async def get_calibration(request: Request) -> Response:
        from cadai_core.stations.print_store import PrintStoreError

        machine, filament = calibration_refs(request)
        try:
            found = await d.io(need_env().store.load_calibration, machine, filament)
        except PrintStoreError as exc:
            raise ApiError(422, "corrupt", str(exc), "send a new calibration with PUT") from None
        cal = found or Calibration(machine=machine, filament=filament)
        return JSONResponse(
            {"calibration": cal.model_dump(mode="json"), "stored": found is not None}
        )

    async def put_calibration(request: Request) -> Response:
        body = await parse(
            request, CalibrationBody, '{"machine": {...}, "filament": {...}, "measured": true}'
        )
        if body.measured and _calls_as_mcp(request):
            raise ApiError(
                403,
                "forbidden",
                "only the user can record measured calibration values",
                "calibration comes from the user's own calibration prints (the app)",
            )
        cal = Calibration(
            machine=_ref(ProfileKind.MACHINE, body.machine),
            filament=_ref(ProfileKind.FILAMENT, body.filament),
            max_overhang_deg=body.max_overhang_deg,
            max_bridge_mm=body.max_bridge_mm,
            min_clearance_mm=body.min_clearance_mm,
            hole_shrink_mm=body.hole_shrink_mm,
            measured=body.measured,
        )
        await d.io(need_env().store.save_calibration, cal)
        return JSONResponse({"calibration": cal.model_dump(mode="json"), "stored": True})

    # ------------------------------------------------------------------ run options

    async def put_options(request: Request) -> Response:
        rid = request.path_params["rid"]
        body = await parse(request, OptionsBody, '{"print": false}')
        run = await d.io(d.engine.get, rid)  # 404 first
        content = json.dumps({"print": body.print})
        await d.io(d.engine.submit_work, rid, StationId.PRINTABILITY, "options", content, run=run)
        return JSONResponse({"print": body.print})

    async def get_options(request: Request) -> Response:
        rid = request.path_params["rid"]
        await d.io(d.engine.get, rid)
        art = await d.io(d.store.latest_submission, rid, StationId.PRINTABILITY, "options")
        printing = True
        if art is not None:
            from cadai_core.stations._print_io import parse_options

            text = (d.store.artifact_path(rid, art)).read_text("utf-8")
            printing = parse_options(text).get("print", True) is not False
        return JSONResponse({"print": printing})

    if check_updates and env is not None:
        threading.Thread(
            target=refresh_update_info, name="slicer-update-check", daemon=True
        ).start()

    return [
        Route("/v1/print/status", status),
        Route("/v1/print/slicer/update", slicer_update, methods=["POST"]),
        Route("/v1/print/profiles", profiles),
        Route("/v1/print/profiles/resolve", resolve),
        Route("/v1/print/setup", get_setup),
        Route("/v1/print/setup", put_setup, methods=["PUT"]),
        Route("/v1/print/calibration", get_calibration),
        Route("/v1/print/calibration", put_calibration, methods=["PUT"]),
        Route("/v1/runs/{rid}/options", get_options),
        Route("/v1/runs/{rid}/options", put_options, methods=["PUT"]),
    ]

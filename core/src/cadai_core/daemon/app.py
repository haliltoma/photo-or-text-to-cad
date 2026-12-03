"""The ASGI application. Routes, validation and error mapping; no line logic lives here."""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import logging
import os
import re
import shutil
import sys
import uuid
from collections.abc import AsyncIterator, Callable, Collection, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Annotated, Any, Literal

from anyio import to_thread
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from cadai_core.backends.sandbox import (
    LIMITED_WARNING_TR,
    get_sandbox_policy,
    sandbox_status,
    set_sandbox_policy,
)
from cadai_core.contracts import (
    SCHEMA_VERSION,
    Artifact,
    ArtifactKind,
    Event,
    Run,
    StationId,
)
from cadai_core.daemon._perms import warnings as perms_warnings
from cadai_core.daemon._version import __version__
from cadai_core.daemon.activity import DEFAULT_CLIENT_TTL, Activity
from cadai_core.daemon.allowed_folders import AllowedFolders
from cadai_core.daemon.decisions import DEFAULT_MODE, MODES, decisions_in, is_decision
from cadai_core.daemon.errors import (
    ApiError,
    conflict,
    error_response,
    invalid_request,
    not_found,
)
from cadai_core.daemon.hub import EventHub, Subscription
from cadai_core.daemon.input_policy import (
    DEFAULT_INPUT_MAX_BYTES,
    TEXT_SUFFIXES,
    InputRejected,
    check_input_path,
    copy_input_file,
    default_input_roots,
    secret_in_text,
)
from cadai_core.daemon.preview import Previewer, PreviewError
from cadai_core.daemon.ready import Readiness
from cadai_core.daemon.security import SecurityMiddleware
from cadai_core.daemon.settings_file import load_settings, save_settings
from cadai_core.daemon.summary import build_summary, intake_open, valid_actions, waivable_hint
from cadai_core.daemon.user_decisions import (
    DEFAULT_KEY_MODE,
    KEY_MODES,
    is_user_session,
    new_decision_key,
    require_user,
)
from cadai_core.daemon.worker import LineWorker
from cadai_core.line.api import LineEngine
from cadai_core.line.engine import (
    AttemptLimitError,
    InvalidOperation,
    InvalidSubmission,
    InvalidWaiver,
    MissingStationError,
)
from cadai_core.store import (
    SUBMISSION_MAX_BYTES,
    CorruptDataError,
    NotFoundError,
    ProjectStore,
    StoreError,
    UnsafePathError,
)

log = logging.getLogger("cadai_core.daemon")

DEFAULT_ORIGINS: tuple[str, ...] = ("app://cadai",)
MAX_BODY_BYTES = 1 << 20
#: A submission body may hold 1 MiB of text; JSON escaping can inflate it up to six times.
MAX_SUBMISSION_BODY_BYTES = 6 * SUBMISSION_MAX_BYTES + 4096
MAX_TEXT_CHARS = 100_000
REPLAY_BATCH = 500
_CONTENT_TYPES: Mapping[str, str] = {
    ".step": "model/step",
    ".stp": "model/step",
    ".stl": "model/stl",
    ".3mf": "model/3mf",
    ".glb": "model/gltf-binary",
    ".gcode": "text/x.gcode",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".json": "application/json",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
    ".log": "text/plain; charset=utf-8",
}

# --------------------------------------------------------------------------- request bodies


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateProjectBody(_Body):
    name: Annotated[str, Field(min_length=1, max_length=200)]


class TextInput(_Body):
    kind: Literal["text"]
    text: Annotated[str, Field(min_length=1, max_length=MAX_TEXT_CHARS)]


class PathInput(_Body):
    kind: Literal["image", "file"]
    path: Annotated[str, Field(min_length=1, max_length=4096)]


InputBody = Annotated[TextInput | PathInput, Field(discriminator="kind")]
_INPUT_ADAPTER: TypeAdapter[TextInput | PathInput] = TypeAdapter(InputBody)


class RetryBody(_Body):
    station: StationId | None = None


class RerunBody(_Body):
    station: StationId


class WaiveBody(_Body):
    station: StationId
    check_ids: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=200)]],
        Field(min_length=1, max_length=100),
    ]
    reason: Annotated[str, Field(min_length=3, max_length=2000)]


_WAIVE_EXAMPLE = '{"station": "visual_verify", "check_ids": ["finish"], "reason": "cosmetic only"}'


class SettingsBody(_Body):
    human_decisions: Literal["app_only", "relay"] | None = None
    sandbox_policy: Literal["strong_only", "allow_limited"] | None = None


class FoldersBody(_Body):
    folders: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=4096)]], Field(max_length=100)
    ]


class AnswersBody(_Body):
    answers: Annotated[dict[str, str], Field(min_length=1)]


class SubmissionBody(_Body):
    station: StationId
    work_id: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=64)]
    #: Characters never exceed bytes, so this only short-circuits; the engine counts bytes.
    content: Annotated[str, Field(min_length=1, max_length=SUBMISSION_MAX_BYTES)]


_SUBMIT_EXAMPLE = '{"station": "analysis", "work_id": "brief", "content": "{...}"}'


def _format_validation(exc: ValidationError, example: str) -> ApiError:
    first = exc.errors(include_url=False, include_input=False)[0]
    loc = ".".join(str(p) for p in first["loc"] if p != "")
    field = loc or "body"
    return invalid_request(
        f"invalid {field}: {first['msg']}", hint=f"field '{field}'. Example: {example}"
    )


async def _read_body(request: Request, limit: int = MAX_BODY_BYTES) -> bytes:
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > limit:
        raise invalid_request("request body too large", f"limit is {limit} bytes")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise invalid_request("request body too large", f"limit is {limit} bytes")
        chunks.append(chunk)
    return b"".join(chunks)


async def _parse[M: BaseModel](
    request: Request,
    model: type[M] | TypeAdapter[Any],
    example: str,
    *,
    optional: bool = False,
    limit: int = MAX_BODY_BYTES,
) -> Any:
    raw = await _read_body(request, limit)
    if not raw.strip():
        if optional:
            raw = b"{}"
        else:
            raise invalid_request("a JSON body is required", f"Example: {example}")
    try:
        if isinstance(model, TypeAdapter):
            return model.validate_json(raw)
        return model.model_validate_json(raw)
    except ValidationError as exc:
        if any(e["type"] == "json_invalid" for e in exc.errors()):
            raise invalid_request("body is not valid JSON", f"Example: {example}") from None
        raise _format_validation(exc, example) from None


def _json(model: BaseModel | Mapping[str, Any], status: int = 200) -> JSONResponse:
    content = model.model_dump(mode="json") if isinstance(model, BaseModel) else dict(model)
    return JSONResponse(content, status_code=status)


# --------------------------------------------------------------------------- daemon context


class Daemon:
    """Everything the handlers share. Reachable as ``app.state.daemon`` (tests use it)."""

    def __init__(
        self,
        store: ProjectStore,
        engine: LineEngine,
        *,
        version: str,
        readiness: Readiness,
        ping_interval: float,
        max_workers: int,
        input_max_bytes: int,
        client_ttl: float,
        previewer: Previewer | None = None,
        allowed_folders: AllowedFolders | None = None,
    ) -> None:
        self.store, self.engine, self.version = store, engine, version
        self.activity = Activity(client_ttl)
        self.readiness = readiness
        self.ping_interval = ping_interval
        self.input_max_bytes = input_max_bytes
        self.hub = EventHub(engine.subscribe)
        self.worker = LineWorker(max_workers)
        self.human_decisions = DEFAULT_MODE
        self.previewer = previewer or Previewer()
        self.decision_key = new_decision_key()
        self.decision_key_mode = DEFAULT_KEY_MODE
        self.allowed_folders = allowed_folders or AllowedFolders(store.root)
        #: Set by the process that runs the server (``daemon/__main__``): ends it gracefully.
        self.on_shutdown: Callable[[], None] | None = None

    def require_user(
        self, request: Request, key: str, *, triggered: bool = True, detail: str = ""
    ) -> None:
        """The one rule for every user-decision endpoint (``daemon/user_decisions.py``)."""
        require_user(
            request,
            key,
            human_decisions=self.human_decisions,
            decision_key=self.decision_key,
            key_mode=self.decision_key_mode,
            triggered=triggered,
            detail=detail,
        )

    def close(self) -> None:
        self.hub.close()
        self.worker.shutdown()

    # ------------------------------------------------------------ plumbing

    def cancelling(self, run_id: str) -> bool:
        probe = getattr(self.engine, "cancelling", None)
        return bool(probe(run_id)) if probe is not None else False

    def event_stream(self, run_id: str, after: int) -> Iterator[Event]:
        """Persisted events after ``after``, streamed (never the whole log in memory)."""
        stream = getattr(self.engine, "iter_events", None)
        return (
            stream(run_id, after) if stream is not None else iter(self.engine.events(run_id, after))
        )

    @staticmethod
    def translate(exc: BaseException, run: Run | None = None) -> BaseException:
        """Map store/engine errors to API errors; anything unknown is returned unchanged."""
        if isinstance(exc, CorruptDataError):
            return ApiError(
                422,
                "corrupt",
                str(exc),
                "this project or run is set aside because its data on disk is damaged (or "
                "newer than this program); every other project and run still works. Restore "
                "the file from a backup or remove the directory named in the message",
            )
        if isinstance(exc, (NotFoundError, UnsafePathError)):
            return not_found("unknown project, run or artifact")
        if isinstance(exc, InvalidWaiver):
            return invalid_request(str(exc), waivable_hint(run) if run else None)
        if isinstance(exc, InvalidSubmission):
            return invalid_request(
                str(exc), f"fields 'work_id' and 'content'. Example: {_SUBMIT_EXAMPLE}"
            )
        if isinstance(exc, InvalidOperation):
            return conflict(str(exc), valid_actions(run) if run else None)
        if isinstance(exc, AttemptLimitError):
            return ApiError(
                429,
                "attempt_limit",
                str(exc),
                "start a new run; this station used all its attempts",
            )
        if isinstance(exc, MissingStationError):
            return ApiError(500, "internal", str(exc))
        return exc

    async def io(self, fn: Callable[..., Any], *args: Any, run: Run | None = None) -> Any:
        """Blocking store/engine call off the event loop, with errors translated."""
        try:
            return await to_thread.run_sync(lambda: fn(*args))
        except (StoreError, InvalidOperation, AttemptLimitError, MissingStationError) as exc:
            raise self.translate(exc, run) from None

    async def start_job(
        self,
        rid: str,
        fn: Callable[[], Run],
        precheck: Callable[[Run], None] | None = None,
    ) -> JSONResponse:
        """Queue line work for ``rid`` and answer 202 once the engine accepted it.

        The engine validates before it changes anything, then emits an event; so "first event
        arrives" means accepted, and an exception before that means a 4xx for the caller.
        """
        await self.io(self.engine.get, rid)  # 404 first
        if not self.worker.claim(rid):
            run = await self.io(self.engine.get, rid)
            raise conflict(
                "the run is busy: another action is still in progress", valid_actions(run)
            )
        try:
            snapshot: Run = await self.io(self.engine.get, rid)
            if precheck is not None:
                precheck(snapshot)
            sub = self.hub.subscribe(rid)
        except BaseException:
            self.worker.release(rid)
            raise
        try:
            future = self.worker.submit_claimed(rid, fn)
        except BaseException:
            sub.close()
            raise
        done = asyncio.wrap_future(future)
        done.add_done_callback(lambda f: f.cancelled() or f.exception())  # retrieved: no warning
        first = asyncio.ensure_future(sub.queue.get())
        try:
            await asyncio.wait({done, first}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            first.cancel()
            sub.close()
        if done.done() and not done.cancelled() and done.exception() is not None:
            exc = done.exception()
            assert exc is not None
            mapped = self.translate(exc, snapshot)
            raise mapped from None
        return _json(
            {"run_id": rid, "revision": snapshot.revision, "status": snapshot.status.value}, 202
        )


# --------------------------------------------------------------------------- app factory


def create_app(
    store: ProjectStore,
    engine: LineEngine,
    token: str,
    port: int,
    allowed_origins: Collection[str] = DEFAULT_ORIGINS,
    *,
    version: str = __version__,
    readiness: Readiness | None = None,
    ping_interval: float = 15.0,
    max_workers: int = 8,
    input_max_bytes: int = DEFAULT_INPUT_MAX_BYTES,
    client_ttl: float = DEFAULT_CLIENT_TTL,
    print_env: Any = None,
    check_updates: bool = False,
    human_decisions: str = DEFAULT_MODE,
    previewer: Previewer | None = None,
    decision_key_mode: str = DEFAULT_KEY_MODE,
    decision_key: str | None = None,
    allowed_input_dirs: Sequence[Path] = (),
    sandbox_policy: str | None = None,
) -> Starlette:
    """Build the daemon app. ``port`` is the port clients use; it fixes the Host allow-list.

    ``print_env``: a ``cadai_core.stations.PrintEnv`` for the ``/v1/print/*`` endpoints (None:
    they answer 503). ``check_updates``: look for a newer slicer once in the background at
    start (silent without a network)."""
    if len(token) < 32:
        raise ValueError("token must be at least 32 characters")
    d = Daemon(
        store,
        engine,
        version=version,
        readiness=readiness or Readiness(),
        ping_interval=ping_interval,
        max_workers=max_workers,
        input_max_bytes=input_max_bytes,
        client_ttl=client_ttl,
        previewer=previewer,
        allowed_folders=AllowedFolders(store.root, allowed_input_dirs),
    )
    data_dir = store.root
    if human_decisions not in MODES:
        raise ValueError(f"human_decisions must be one of {MODES}")
    d.human_decisions = human_decisions
    if decision_key_mode not in KEY_MODES:
        raise ValueError(f"decision_key_mode must be one of {KEY_MODES}")
    d.decision_key_mode = decision_key_mode
    if decision_key is not None:
        d.decision_key = decision_key
    # the user's sandbox choice: explicit argument, else what the app saved, else the safe default
    set_sandbox_policy(
        sandbox_policy or load_settings(data_dir).get("sandbox_policy") or get_sandbox_policy()
    )

    # ---- read endpoints

    async def health(request: Request) -> Response:
        return JSONResponse(
            {
                "status": "ok",
                "version": d.version,
                "schema_version": SCHEMA_VERSION,
                "ready": d.readiness.ready,
            }
        )

    async def list_clients(request: Request) -> Response:
        return JSONResponse({"clients": d.activity.clients()})

    async def list_projects(request: Request) -> Response:
        projects = await d.io(store.list_projects)
        corrupt = [
            {"kind": c.kind, "id": c.id, "project_id": c.project_id, "message": c.message}
            for c in store.corrupt_items()
        ]
        return JSONResponse(
            {"projects": [p.model_dump(mode="json") for p in projects], "corrupt": corrupt}
        )

    async def create_project(request: Request) -> Response:
        body = await _parse(request, CreateProjectBody, '{"name": "bracket"}')
        name = body.name.strip()
        if not name:
            raise invalid_request("invalid name: must not be blank", 'Example: {"name": "bracket"}')
        return _json(await d.io(store.create_project, name), 201)

    async def get_project(request: Request) -> Response:
        return _json(await d.io(store.get_project, request.path_params["pid"]))

    async def create_run(request: Request) -> Response:
        return _json(await d.io(engine.create_run, request.path_params["pid"]), 201)

    async def get_run(request: Request) -> Response:
        return _json(await d.io(engine.get, request.path_params["rid"]))

    async def run_summary(request: Request) -> Response:
        rid = request.path_params["rid"]
        run = await d.io(engine.get, rid)
        summary = build_summary(run, cancelling=d.cancelling(rid))
        summary["human_decisions"] = d.human_decisions
        for q in (summary.get("blocking") or {}).get("questions", []):
            q["decision"] = is_decision(q["id"])
        return JSONResponse(summary)

    # ---- line actions

    async def advance(request: Request) -> Response:
        rid = request.path_params["rid"]

        def check(run: Run) -> None:
            waiting_agent = run.status.value == "waiting_agent"  # R12: advance retries it
            if (run.halted_at is not None and not waiting_agent) or run.status.value in (
                "completed",
                "cancelled",
            ):
                raise conflict(
                    f"cannot advance a run that is {run.status.value}", valid_actions(run)
                )

        return await d.start_job(rid, lambda: engine.advance(rid), check)

    async def retry(request: Request) -> Response:
        rid = request.path_params["rid"]
        body = await _parse(request, RetryBody, '{"station": "build"}', optional=True)

        def check(run: Run) -> None:
            if run.status.value != "halted":
                raise conflict(f"cannot retry a run that is {run.status.value}", valid_actions(run))

        return await d.start_job(rid, lambda: engine.retry(rid, body.station), check)

    async def rerun(request: Request) -> Response:
        rid = request.path_params["rid"]
        body = await _parse(request, RerunBody, '{"station": "build"}')
        return await d.start_job(rid, lambda: engine.rerun_from(rid, body.station))

    async def answers(request: Request) -> Response:
        rid = request.path_params["rid"]
        body = await _parse(request, AnswersBody, '{"answers": {"wall_thickness": "2.4"}}')
        mine = decisions_in(body.answers)
        d.require_user(request, "answers", triggered=bool(mine), detail=f" ({', '.join(mine)})")

        def check(run: Run) -> None:
            if run.status.value != "waiting_user" or run.halted_at is None:
                raise conflict(
                    f"the run is {run.status.value}, not waiting for answers", valid_actions(run)
                )
            latest = run.station(run.halted_at).latest
            asked = sorted(q.id for q in (latest.questions if latest else ()))
            unknown = sorted(set(body.answers) - set(asked))
            if unknown:
                raise invalid_request(
                    f"invalid answers: unknown question ids {unknown}",
                    f"field 'answers'. Pending question ids: {asked}",
                )

        return await d.start_job(rid, lambda: engine.answer(rid, body.answers), check)

    async def submissions(request: Request) -> Response:
        """R12. Synchronous and quick; it never starts the line and takes no worker slot, so it
        is not refused as 'busy' in the moment between a run stopping and its worker ending."""
        rid = request.path_params["rid"]
        body = await _parse(
            request, SubmissionBody, _SUBMIT_EXAMPLE, limit=MAX_SUBMISSION_BODY_BYTES
        )
        run = await d.io(engine.get, rid)  # 404 first
        new, art = await d.io(
            engine.submit_work, rid, body.station, body.work_id, body.content, run=run
        )
        return JSONResponse(
            {
                "submission_id": art.id,
                "revision": new.revision,
                "version": art.meta.get("version"),
            },
            status_code=201,
        )

    async def waive(request: Request) -> Response:
        """R11. Synchronous and quick: it records a decision and does not run the line."""
        rid = request.path_params["rid"]
        d.require_user(request, "waive")
        body = await _parse(request, WaiveBody, _WAIVE_EXAMPLE)
        if len(body.reason.strip()) < 3:
            raise invalid_request(
                "invalid reason: needs at least 3 characters",
                f"field 'reason'. Example: {_WAIVE_EXAMPLE}",
            )
        await d.io(engine.get, rid)  # 404 first
        if not d.worker.claim(rid):
            run = await d.io(engine.get, rid)
            raise conflict(
                "the run is busy: another action is still in progress", valid_actions(run)
            )
        try:
            run = await d.io(engine.get, rid)
            result = await d.io(
                engine.waive, rid, body.station, body.check_ids, body.reason, run=run
            )
        finally:
            d.worker.release(rid)
        return _json(result)

    async def cancel(request: Request) -> Response:
        """Never waits for a running station: the engine records the request and returns the
        run as it is (still ``running`` with ``cancelling`` in the summary); the station in
        flight is told to stop and the run turns ``cancelled`` when it returns. Runs on the
        general thread pool, not the line workers, so busy line jobs cannot delay it."""
        rid = request.path_params["rid"]
        run = await d.io(engine.get, rid)
        return _json(await d.io(engine.cancel, rid, run=run))

    # ---- settings

    def _settings_doc() -> dict[str, Any]:
        st = sandbox_status()
        return {
            "human_decisions": d.human_decisions,
            "sandbox_policy": get_sandbox_policy(),
            "sandbox": {
                "platform": sys.platform,
                "strong": st.strong,
                "strong_mode": st.strong_mode,
                "reason": st.reason or None,
                "hint": st.hint_tr or None,
                "limited_warning": LIMITED_WARNING_TR,
            },
            "warnings": perms_warnings(),
        }

    async def get_settings(request: Request) -> Response:
        # decision_key: whether decisions need the key ("required") or only check it if sent
        doc = await d.io(_settings_doc)
        return JSONResponse({**doc, "decision_key": d.decision_key_mode})

    async def put_settings(request: Request) -> Response:
        d.require_user(request, "settings")
        body = await _parse(
            request,
            SettingsBody,
            '{"human_decisions": "app_only", "sandbox_policy": "strong_only"}',
        )
        if body.human_decisions is None and body.sandbox_policy is None:
            raise invalid_request(
                "invalid settings: give human_decisions and/or sandbox_policy",
                'Example: {"sandbox_policy": "allow_limited"}',
            )
        if body.human_decisions is not None:
            d.human_decisions = body.human_decisions
        if body.sandbox_policy is not None:
            set_sandbox_policy(body.sandbox_policy)
            await d.io(save_settings, data_dir, {"sandbox_policy": body.sandbox_policy})
        return JSONResponse(await d.io(_settings_doc))

    def _folders_body() -> dict[str, Any]:
        return {
            "folders": [str(p) for p in d.allowed_folders.user_folders()],
            "defaults": [str(p) for p in default_input_roots()],
        }

    async def get_allowed_folders(request: Request) -> Response:
        return JSONResponse(await d.io(_folders_body))

    async def put_allowed_folders(request: Request) -> Response:
        d.require_user(request, "allowed_folders")
        body = await _parse(request, FoldersBody, '{"folders": ["/Users/me/Projects/parts"]}')
        try:
            await d.io(d.allowed_folders.set, body.folders)
        except InputRejected as exc:
            raise invalid_request(exc.message, exc.hint) from None
        return JSONResponse(await d.io(_folders_body))

    async def shutdown(request: Request) -> Response:
        """The polite stop request for platforms without a usable SIGTERM (Windows: SIGTERM is
        TerminateProcess). Token, Host and Origin checks as everywhere; the user's decision
        (MCP: 403; with the decision key required, the key). Answers first, stops 0.3 s later."""
        d.require_user(request, "shutdown")
        stop = d.on_shutdown
        if stop is None:
            raise conflict("this daemon cannot stop itself through the API")
        asyncio.get_running_loop().call_later(0.3, stop)
        return JSONResponse({"stopping": True}, status_code=202)

    # ---- inputs

    def _copy_input(run_id: str, source: Path, kind: ArtifactKind, original_name: str) -> str:
        run_dir = store.run_dir(run_id)
        folder = run_dir / "inputs" / uuid.uuid4().hex[:12]
        folder.mkdir(parents=True)
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", original_name).lstrip(".")[:100] or "file"
        target = folder / safe
        tmp = folder / ".partial"
        try:
            copy_input_file(source, tmp, d.input_max_bytes)
            os.replace(tmp, target)
        except InputRejected as exc:
            shutil.rmtree(folder, ignore_errors=True)
            raise invalid_request(exc.message, exc.hint) from None
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        art = store.register_artifact(
            run_id,
            target,
            kind,
            StationId.INTAKE,
            1,
            {"input": True, "original_name": original_name},
        )
        return art.id

    def _store_text(run_id: str, text: str) -> str:
        run_dir = store.run_dir(run_id)
        folder = run_dir / "inputs" / uuid.uuid4().hex[:12]
        folder.mkdir(parents=True)
        target = folder / "input.txt"
        target.write_text(text, encoding="utf-8")
        art = store.register_artifact(
            run_id, target, ArtifactKind.INPUT_TEXT, StationId.INTAKE, 1, {"input": True}
        )
        return art.id

    def _validate_source(body: PathInput, from_ai: bool) -> Path:
        try:
            source = check_input_path(
                body.path,
                body.kind,
                data_dir=data_dir,
                max_bytes=d.input_max_bytes,
                from_ai=from_ai,
                extra_roots=d.allowed_folders.roots(),
            )
            if from_ai and source.suffix.lower() in TEXT_SUFFIXES:
                with source.open("rb") as fh:
                    found = secret_in_text(fh.read(65536))
                if found is not None:
                    raise InputRejected(
                        f"invalid path: the file looks like it holds a secret ({found})",
                        "field 'path'. Describe the part in words (kind 'text') instead.",
                    )
            return source
        except InputRejected as exc:
            raise invalid_request(exc.message, exc.hint) from None

    async def add_input(request: Request) -> Response:
        rid = request.path_params["rid"]
        body = await _parse(
            request,
            _INPUT_ADAPTER,
            '{"kind": "text", "text": "a 40 mm bracket"} or '
            '{"kind": "image", "path": "/abs/photo.png"}',
        )
        await d.io(engine.get, rid)
        if not d.worker.claim(rid):
            run = await d.io(engine.get, rid)
            raise conflict(
                "the run is busy: another action is still in progress", valid_actions(run)
            )
        try:
            run = await d.io(engine.get, rid)
            if not intake_open(run) or run.status.value == "cancelled":
                raise conflict(
                    "inputs are only accepted before station 'intake' has passed",
                    valid_actions(run),
                )
            if isinstance(body, TextInput):
                input_id = await d.io(_store_text, rid, body.text)
            else:
                # the user's own pick (the app) needs no folder; the AI (MCP) is held to them
                own = is_user_session(request, d.decision_key_mode, d.decision_key)
                source = await d.io(_validate_source, body, not own)
                kind = ArtifactKind.INPUT_IMAGE if body.kind == "image" else ArtifactKind.INPUT_FILE
                input_id = await d.io(_copy_input, rid, source, kind, source.name)
        finally:
            d.worker.release(rid)
        return JSONResponse({"input_id": input_id}, status_code=201)

    # ---- artifacts

    def _is_current(run: Run, art: Artifact, latest: Mapping[tuple[str, str], int]) -> bool:
        if art.meta.get("input"):
            return True
        if art.meta.get("submission"):  # the latest version of each (station, work_id)
            return latest.get((art.station.value, art.meta["work_id"])) == art.meta["version"]
        attempts = run.station(art.station).attempts
        return attempts[art.attempt - 1].current if art.attempt <= len(attempts) else True

    def _list_artifacts(
        rid: str, kind: ArtifactKind | None, station: StationId | None, current: bool
    ) -> list[dict[str, Any]]:
        run = engine.get(rid)
        manifest = store.get_artifacts(rid)
        latest: dict[tuple[str, str], int] = {}
        for art in manifest.values():
            if art.meta.get("submission"):
                key = (art.station.value, art.meta["work_id"])
                latest[key] = max(latest.get(key, 0), art.meta["version"])
        out = []
        for art in manifest.values():
            if kind is not None and art.kind is not kind:
                continue
            if station is not None and art.station is not station:
                continue
            if current and not _is_current(run, art, latest):
                continue
            out.append(art.model_dump(mode="json"))
        return out

    async def list_artifacts(request: Request) -> Response:
        rid = request.path_params["rid"]
        q = request.query_params
        kind = _enum_param(ArtifactKind, q.get("kind"), "kind")
        station = _enum_param(StationId, q.get("station"), "station")
        current = q.get("current", "false").lower()
        if current not in ("true", "false", "1", "0"):
            raise invalid_request("invalid query parameter 'current'", "use current=true")
        items = await d.io(_list_artifacts, rid, kind, station, current in ("true", "1"))
        return JSONResponse({"artifacts": items})

    def _locate_artifact(rid: str, aid: str) -> tuple[Artifact, Path]:
        engine.get(rid)
        art = store.get_artifacts(rid).get(aid)
        if art is None:
            raise NotFoundError(f"unknown artifact {aid}")
        path = store.artifact_path(rid, art)
        if not path.resolve().is_relative_to(data_dir):  # defence in depth
            log.error("artifact %s resolved outside the data directory", aid)
            raise NotFoundError(f"unknown artifact {aid}")
        return art, path

    async def artifact_preview(request: Request) -> Response:
        """What the AI may look at of a USER-supplied file (daemon/preview.py)."""
        art, path = await d.io(
            _locate_artifact, request.path_params["rid"], request.path_params["aid"]
        )
        if not art.meta.get("input"):
            raise invalid_request(
                "preview is only for files the user supplied",
                "other artifacts: GET .../content",
            )
        try:
            return JSONResponse(await d.io(d.previewer.preview, art, path))
        except PreviewError as exc:
            raise ApiError(exc.status, "unreadable", exc.message, exc.hint) from None

    async def artifact_content(request: Request) -> Response:
        art, path = await d.io(
            _locate_artifact, request.path_params["rid"], request.path_params["aid"]
        )
        etag = f'"{art.sha256}"'
        headers = {
            "ETag": etag,
            "Cache-Control": "no-cache",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        }
        candidates = [
            t.strip().removeprefix("W/")
            for t in request.headers.get("if-none-match", "").split(",")
        ]
        if etag in candidates or "*" in candidates:
            return Response(status_code=304, headers=headers)
        media = _CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
        try:
            return FileResponse(path, media_type=media, headers=headers)
        except OSError:
            raise not_found("artifact file is missing") from None

    # ---- SSE

    def _after(request: Request) -> int:
        raw = request.headers.get("last-event-id")
        source = "Last-Event-ID header"
        if raw is None:
            raw, source = request.query_params.get("after"), "query parameter 'after'"
        if raw is None:
            return 0
        if not raw.strip().isdigit():
            raise invalid_request(
                f"invalid {source}: not a non-negative integer",
                "send the seq of the last event you received, e.g. 12",
            )
        return int(raw)

    def _frame(event: Event) -> bytes:
        return (
            f"id: {event.seq}\nevent: {event.type.value}\ndata: {event.model_dump_json()}\n\n"
        ).encode()

    async def events(request: Request) -> Response:
        rid = request.path_params["rid"]
        after = _after(request)
        await d.io(engine.get, rid)  # 404 before any stream starts

        async def stream() -> AsyncIterator[bytes]:
            # Subscribe first, replay second: nothing falls between the two. ``last`` drops
            # the overlap, so the client sees each seq exactly once, in order.
            with d.hub.subscribe(rid) as sub:
                yield b": open\n\n"
                last = after
                replay = await d.io(d.event_stream, rid, after)
                try:
                    while True:
                        # A batch at a time: bounded memory, and the loop stays free.
                        batch = await to_thread.run_sync(
                            lambda: list(itertools.islice(replay, REPLAY_BATCH))
                        )
                        if not batch:
                            break
                        for event in batch:
                            if event.seq > last:
                                last = event.seq
                                yield _frame(event)
                                # Sending to a closed socket never suspends, so without this
                                # a long replay would not notice the disconnect.
                                await asyncio.sleep(0)
                except CorruptDataError as exc:
                    log.error("event replay of %s stopped: %s", rid, exc)
                    return
                finally:
                    close = getattr(replay, "close", None)
                    if close is not None:
                        close()
                while True:
                    try:
                        item = await asyncio.wait_for(sub.queue.get(), d.ping_interval)
                    except TimeoutError:
                        yield b": ping\n\n"
                        continue
                    if Subscription.is_closed(item):
                        return
                    if item.seq > last:
                        last = item.seq
                        yield _frame(item)
                        await asyncio.sleep(0)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # ---- wiring

    async def api_error(request: Request, exc: Exception) -> Response:
        assert isinstance(exc, ApiError)
        return error_response(exc.status, exc.code, exc.message, exc.hint)

    async def not_found_handler(request: Request, exc: Exception) -> Response:
        return error_response(404, "not_found", "no such endpoint")

    async def method_not_allowed(request: Request, exc: Exception) -> Response:
        return error_response(
            405,
            "invalid_request",
            "method not allowed for this endpoint",
            "see core/API.md for the endpoint table",
        )

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        d.readiness.start()
        try:
            yield
        finally:
            d.close()

    r = "/v1/runs/{rid}"
    routes = [
        Route("/v1/health", health),
        Route("/v1/clients", list_clients),
        Route("/v1/settings", get_settings),
        Route("/v1/settings", put_settings, methods=["PUT"]),
        Route("/v1/shutdown", shutdown, methods=["POST"]),
        Route("/v1/settings/allowed-folders", get_allowed_folders),
        Route("/v1/settings/allowed-folders", put_allowed_folders, methods=["PUT"]),
        Route("/v1/projects", list_projects),
        Route("/v1/projects", create_project, methods=["POST"]),
        Route("/v1/projects/{pid}", get_project),
        Route("/v1/projects/{pid}/runs", create_run, methods=["POST"]),
        Route(r, get_run),
        Route(f"{r}/summary", run_summary),
        Route(f"{r}/inputs", add_input, methods=["POST"]),
        Route(f"{r}/advance", advance, methods=["POST"]),
        Route(f"{r}/retry", retry, methods=["POST"]),
        Route(f"{r}/rerun", rerun, methods=["POST"]),
        Route(f"{r}/answers", answers, methods=["POST"]),
        Route(f"{r}/submissions", submissions, methods=["POST"]),
        Route(f"{r}/waive", waive, methods=["POST"]),
        Route(f"{r}/cancel", cancel, methods=["POST"]),
        Route(f"{r}/events", events),
        Route(f"{r}/artifacts", list_artifacts),
        Route(f"{r}/artifacts/{{aid}}/content", artifact_content),
        Route(f"{r}/artifacts/{{aid}}/preview", artifact_preview),
    ]
    from cadai_core.daemon.print_api import build_routes

    routes += build_routes(d, print_env, check_updates=check_updates, parse=_parse)
    app = Starlette(
        routes=routes,
        middleware=[
            Middleware(
                SecurityMiddleware,
                port=port,
                token=token,
                allowed_origins=tuple(allowed_origins),
                on_request=d.activity.record,
                on_client_info=d.activity.note_client,
            )
        ],
        exception_handlers={ApiError: api_error, 404: not_found_handler, 405: method_not_allowed},
        lifespan=lifespan,
    )
    app.state.daemon = d
    return app


def _enum_param[E: (ArtifactKind, StationId)](
    enum: type[E], raw: str | None, name: str
) -> E | None:
    if raw is None:
        return None
    try:
        return enum(raw)
    except ValueError:
        raise invalid_request(
            f"invalid query parameter '{name}'", f"one of: {', '.join(m.value for m in enum)}"
        ) from None

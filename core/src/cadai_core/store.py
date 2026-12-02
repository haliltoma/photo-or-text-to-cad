"""Filesystem project store.

Layout under ``root``::

    projects/<pid>/project.json
    projects/<pid>/runs/<rid>/run.json
    projects/<pid>/runs/<rid>/events.jsonl        append-only, one event per line, fsync'd
    projects/<pid>/runs/<rid>/answers.json
    projects/<pid>/runs/<rid>/artifacts.json      artifact manifest (id -> Artifact)
    projects/<pid>/runs/<rid>/stations/<NN>-<station>/attempt-<k>/

Whole-file writes are atomic (temp file in the same directory + ``os.replace``). A single
re-entrant lock serialises mutations; reads of immutable evidence need no coordination.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import tempfile
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from cadai_core.contracts import (
    SCHEMA_VERSION,
    STATION_ORDER,
    Artifact,
    ArtifactKind,
    Event,
    Project,
    Run,
    StationId,
    new_run_stations,
)

log = logging.getLogger(__name__)

_ID_RE = re.compile(r"^([a-z])_[0-9a-f]{24}$")
_HASH_CHUNK = 1 << 20
#: Largest AI submission, in UTF-8 bytes (R12).
SUBMISSION_MAX_BYTES = 1 << 20


class StoreError(Exception):
    """Base class for store failures."""


class NotFoundError(StoreError):
    """The project, run or file does not exist."""


class CorruptDataError(StoreError):
    """A project or run on disk is damaged and was set aside; the rest of the store is fine."""


class SchemaVersionError(CorruptDataError):
    """A file on disk was written by a newer version of the program."""


@dataclass(frozen=True)
class CorruptItem:
    """A project or run the store could not read, with the reason (shown by the API)."""

    kind: str  # "project" | "run"
    id: str
    project_id: str | None
    message: str


def _v1_to_v2(raw: dict[str, Any]) -> dict[str, Any]:
    """Version 2 only added optional fields with defaults: nothing to rewrite."""
    return raw


def _v2_to_v3(raw: dict[str, Any]) -> dict[str, Any]:
    """Version 3 added WAITING_AGENT, ``work`` and SUBMISSION artifacts, all additive."""
    return raw


#: ``_MIGRATIONS[n]`` turns a version-``n`` document into version ``n + 1``.
_MIGRATIONS: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {
    1: _v1_to_v2,
    2: _v2_to_v3,
}


def _migrate(raw: dict[str, Any], source: str) -> tuple[dict[str, Any], int]:
    """Bring a decoded ``project.json`` / ``run.json`` up to ``SCHEMA_VERSION``.

    Runs on the raw document, before validation, so that a file from a *newer* program is
    refused with a clear message instead of a confusing "extra field" error. Returns the
    migrated document and the version it was written with.
    """
    version = raw.get("schema_version", 1)
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise CorruptDataError(f"{source} has an invalid schema_version {version!r}")
    if version > SCHEMA_VERSION:
        raise SchemaVersionError(
            f"{source} has schema version {version}; "
            f"this program understands up to {SCHEMA_VERSION}. Update cadai-maker."
        )
    migrated = dict(raw)
    for step in range(version, SCHEMA_VERSION):
        migrated = _MIGRATIONS[step](migrated)
    migrated["schema_version"] = SCHEMA_VERSION
    return migrated, version


class UnsafePathError(StoreError, ValueError):
    """A path or id would leave the directory it must stay in."""


def new_id(prefix: str) -> str:
    """Unpredictable, filename-safe id such as ``r_3f9c...`` (96 random bits)."""
    return f"{prefix}_{secrets.token_hex(12)}"


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _fsync_dir(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _atomic_write(path: Path, data: bytes) -> None:
    """Write ``data`` so that ``path`` is always either the old or the new content."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    _fsync_dir(path.parent)


def _hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        while chunk := f.read(_HASH_CHUNK):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


_SEQ_PREFIX = b'{"seq":'


def _peek_seq(line: bytes) -> int | None:
    """The ``seq`` of a serialised event without parsing it (events start with it)."""
    if not line.startswith(_SEQ_PREFIX):
        return None
    end = line.find(b",", len(_SEQ_PREFIX))
    try:
        return int(line[len(_SEQ_PREFIX) : end]) if end > 0 else None
    except ValueError:
        return None


@dataclass
class _LogScan:
    last_seq: int = 0
    #: Length of the valid prefix (a torn, unparseable tail is not part of it).
    good_len: int = 0
    #: The last line is a complete event that lacks its newline.
    needs_newline: bool = False
    #: Byte offset of the first event of an uncommitted commit (see ``recover_log``).
    cut: int | None = None
    cut_last_seq: int = 0


def _scan_log(path: Path, committed: Run | None = None) -> _LogScan:
    """Stream-validate an event log (constant memory).

    A last line without newline that does not parse is a write torn by a crash: it is left
    out of the valid prefix. Any other bad line, and any break in the ``seq`` run 1, 2, 3...,
    is corruption and raises. With ``committed`` (the run as saved), the first event whose
    payload revision is newer than the run's, and that is past its ``last_event_seq``, marks
    where an interrupted commit began (``cut``).
    """
    scan = _LogScan()
    try:
        f = path.open("rb")
    except FileNotFoundError:
        return scan
    with f:
        for lineno, raw in enumerate(f, 1):
            terminated = raw.endswith(b"\n")
            try:
                event = Event.model_validate_json(raw[:-1] if terminated else raw)
            except ValidationError as exc:
                if terminated:
                    raise CorruptDataError(
                        f"event log {path} is corrupt at line {lineno} (byte {scan.good_len}); "
                        "events.jsonl cannot be trusted"
                    ) from exc
                return scan  # a write torn by a crash
            if event.seq != scan.last_seq + 1:
                raise CorruptDataError(
                    f"event log {path} breaks the sequence at line {lineno}: "
                    f"seq {event.seq} follows {scan.last_seq}"
                )
            if committed is not None and scan.cut is None:
                revision = event.payload.get("revision")
                if (
                    event.seq > committed.last_event_seq
                    and isinstance(revision, int)
                    and revision > committed.revision
                ):
                    scan.cut, scan.cut_last_seq = scan.good_len, scan.last_seq
            scan.last_seq = event.seq
            scan.good_len += len(raw)
            scan.needs_newline = not terminated
    return scan


class ProjectStore:
    def __init__(self, root: Path, clock: Callable[[], datetime] | None = None) -> None:
        self.root = Path(root).resolve()
        self._clock = clock or _utcnow
        self._lock = threading.RLock()
        self._run_project: dict[str, str] = {}
        self._last_seq: dict[str, int] = {}
        self._corrupt: dict[tuple[str, str], tuple[CorruptItem, type[CorruptDataError]]] = {}
        (self.root / "projects").mkdir(parents=True, exist_ok=True)
        self._load_index()

    # ------------------------------------------------------------------ ids and paths

    @staticmethod
    def _check_id(value: str, prefix: str) -> str:
        m = _ID_RE.match(value) if isinstance(value, str) else None
        if m is None or m.group(1) != prefix:
            raise UnsafePathError(f"invalid {prefix!r} id: {value!r}")
        return value

    def _project_dir(self, project_id: str) -> Path:
        return self.root / "projects" / self._check_id(project_id, "p")

    def run_dir(self, run_id: str) -> Path:
        self._check_id(run_id, "r")
        try:
            project_id = self._run_project[run_id]
        except KeyError:
            raise NotFoundError(f"unknown run {run_id}") from None
        return self._project_dir(project_id) / "runs" / run_id

    def attempt_dir(self, run_id: str, station: StationId, attempt: int) -> Path:
        """Create (if needed) and return ``stations/<NN>-<station>/attempt-<k>``."""
        if attempt < 1:
            raise ValueError("attempt must be >= 1")
        nn = STATION_ORDER.index(station)
        d = self.run_dir(run_id) / "stations" / f"{nn:02d}-{station.value}" / f"attempt-{attempt}"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @staticmethod
    def _load_model[M: (Project, Run)](model: type[M], data: bytes, source: str) -> tuple[M, int]:
        """Decode, migrate and validate one document: ``(model, version it was written with)``."""
        try:
            raw = json.loads(data)
            if not isinstance(raw, dict):
                raise TypeError("not a JSON object")
            migrated, version = _migrate(raw, source)
            return model.model_validate(migrated), version
        except (ValueError, TypeError, ValidationError) as exc:
            file = "project.json" if model is Project else "run.json"
            raise CorruptDataError(
                f"{file} of {source} is unreadable ({type(exc).__name__}): "
                f"{' '.join(str(exc).split())[:300]}"
            ) from exc

    # ------------------------------------------------------------------ damaged items

    def mark_corrupt(
        self, kind: str, item_id: str, error: BaseException, project_id: str | None = None
    ) -> None:
        """Set a project or run aside. Reading it raises ``error``'s message again; it is listed
        by ``corrupt_items`` and skipped by ``list_projects``; everything else keeps working."""
        if project_id is None and kind == "run":
            project_id = self._run_project.get(item_id)
        cls = type(error) if isinstance(error, CorruptDataError) else CorruptDataError
        item = CorruptItem(kind, item_id, project_id, str(error))
        with self._lock:
            self._corrupt[(kind, item_id)] = (item, cls)
        log.error("%s %s is set aside: %s", kind, item_id, error)

    def corrupt_items(self) -> tuple[CorruptItem, ...]:
        with self._lock:
            return tuple(item for item, _ in self._corrupt.values())

    def _raise_if_corrupt(self, kind: str, item_id: str) -> None:
        entry = self._corrupt.get((kind, item_id))
        if entry is not None:
            item, cls = entry
            raise cls(item.message)

    # ------------------------------------------------------------------ index

    def _load_index(self) -> None:
        """Rebuild the run -> project index from disk and repair project.json run lists.

        A damaged project.json or run.json does not stop the store: that item is marked
        corrupt and skipped; every other project and run loads normally.
        """
        for pdir in sorted((self.root / "projects").iterdir()):
            if not pdir.is_dir() or not _ID_RE.match(pdir.name):
                continue
            if not (pdir / "project.json").exists():
                continue  # a directory without its project file: never completed, ignore it
            try:
                project = self._upgrade_on_disk(
                    pdir / "project.json", Project, f"project {pdir.name}"
                )
            except CorruptDataError as exc:
                self.mark_corrupt("project", pdir.name, exc)
                continue
            on_disk = sorted(
                d.name
                for d in (pdir / "runs").glob("r_*")
                if d.is_dir() and _ID_RE.match(d.name) and (d / "run.json").is_file()
            )
            for rid in on_disk:
                self._run_project[rid] = project.id
                try:
                    self._upgrade_on_disk(pdir / "runs" / rid / "run.json", Run, f"run {rid}")
                except CorruptDataError as exc:
                    self.mark_corrupt("run", rid, exc, project.id)
            missing = [r for r in on_disk if r not in project.run_ids]
            if missing:
                self._write_project(
                    project.model_copy(update={"run_ids": (*project.run_ids, *missing)})
                )

    def _upgrade_on_disk[M: (Project, Run)](self, path: Path, model: type[M], source: str) -> M:
        """Load ``path``; a file of an older schema is first backed up as ``<name>.v<N>.bak``
        (never overwritten), then rewritten at the current version."""
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise CorruptDataError(f"{path.name} of {source} cannot be read: {exc}") from exc
        loaded, version = self._load_model(model, data, source)
        if version < SCHEMA_VERSION:
            backup = path.with_name(f"{path.name}.v{version}.bak")
            if not backup.exists():
                _atomic_write(backup, data)
            _atomic_write(path, loaded.model_dump_json(indent=2).encode())
        return loaded

    # ------------------------------------------------------------------ projects

    def _write_project(self, project: Project) -> None:
        d = self._project_dir(project.id)
        d.mkdir(parents=True, exist_ok=True)
        _atomic_write(d / "project.json", project.model_dump_json(indent=2).encode())

    def create_project(self, name: str) -> Project:
        name = name.strip()
        if not name or len(name) > 200:
            raise ValueError("project name must be 1..200 characters")
        with self._lock:
            project = Project(id=new_id("p"), name=name, created_at=self._clock())
            self._write_project(project)
            return project

    def get_project(self, project_id: str) -> Project:
        path = self._project_dir(project_id) / "project.json"
        self._raise_if_corrupt("project", project_id)
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            raise NotFoundError(f"unknown project {project_id}") from None
        except OSError as exc:
            raise CorruptDataError(
                f"project.json of project {project_id} cannot be read: {exc}"
            ) from exc
        try:
            return self._load_model(Project, data, f"project {project_id}")[0]
        except CorruptDataError as exc:
            self.mark_corrupt("project", project_id, exc)
            raise

    def list_projects(self) -> tuple[Project, ...]:
        """Every readable project; damaged ones are skipped (see ``corrupt_items``)."""
        projects: list[Project] = []
        for d in (self.root / "projects").iterdir():
            if not d.is_dir() or not _ID_RE.match(d.name) or not (d / "project.json").exists():
                continue
            try:
                projects.append(self.get_project(d.name))
            except CorruptDataError:
                continue
        return tuple(sorted(projects, key=lambda p: (p.created_at, p.id)))

    # ------------------------------------------------------------------ runs

    def create_run(self, project_id: str, created_at: datetime | None = None) -> Run:
        with self._lock:
            project = self.get_project(project_id)
            run = Run(
                id=new_id("r"),
                project_id=project_id,
                created_at=created_at or self._clock(),
                stations=new_run_stations(),
            )
            rdir = self._project_dir(project_id) / "runs" / run.id
            rdir.mkdir(parents=True)
            self._run_project[run.id] = project_id
            try:
                self.save_run(run)
            except BaseException:
                # no run.json: the run does not exist; leave no half-made run behind
                self._run_project.pop(run.id, None)
                shutil.rmtree(rdir, ignore_errors=True)
                raise
            self._write_project(project.model_copy(update={"run_ids": (*project.run_ids, run.id)}))
            return run

    def get_run(self, run_id: str) -> Run:
        path = self.run_dir(run_id) / "run.json"
        self._raise_if_corrupt("run", run_id)
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            raise NotFoundError(f"unknown run {run_id}") from None
        except OSError as exc:
            raise CorruptDataError(f"run.json of run {run_id} cannot be read: {exc}") from exc
        try:
            run = self._load_model(Run, data, f"run {run_id}")[0]
            if run.id != run_id:
                raise CorruptDataError(f"run.json of {run_id} claims id {run.id}")
        except CorruptDataError as exc:
            self.mark_corrupt("run", run_id, exc)
            raise
        return run

    def save_run(self, run: Run) -> None:
        _atomic_write(self.run_dir(run.id) / "run.json", run.model_dump_json(indent=2).encode())

    def list_run_ids(self, project_id: str | None = None) -> tuple[str, ...]:
        if project_id is not None:
            return self.get_project(project_id).run_ids
        return tuple(sorted(self._run_project))

    # ------------------------------------------------------------------ events

    def _log_path(self, run_id: str) -> Path:
        return self.run_dir(run_id) / "events.jsonl"

    @staticmethod
    def _ends_with_newline(path: Path) -> bool:
        size = path.stat().st_size
        if size == 0:
            return True
        with path.open("rb") as f:
            f.seek(size - 1)
            return f.read(1) == b"\n"

    def append_events(self, run_id: str, events: Iterable[Event]) -> None:
        """Append events (strictly increasing seq) durably: written and fsync'd."""
        batch = list(events)
        if not batch:
            return
        with self._lock:
            last = self.last_event_seq(run_id)
            for e in batch:
                if e.run_id != run_id or e.seq <= last:
                    raise ValueError(f"event seq {e.seq} does not extend the log (last {last})")
                last = e.seq
            path = self._log_path(run_id)
            existed = path.exists()
            good_len, needs_nl = -1, False
            if existed and not self._ends_with_newline(path):
                scan = _scan_log(path)  # torn tail from a crash
                good_len, needs_nl = scan.good_len, scan.needs_newline
            payload = b"".join(e.model_dump_json().encode() + b"\n" for e in batch)
            with path.open("ab") as f:
                if good_len >= 0:
                    f.truncate(good_len)  # drop the torn tail; appends follow the valid prefix
                if needs_nl:
                    f.write(b"\n")
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            if not existed:
                _fsync_dir(path.parent)
            self._last_seq[run_id] = last

    def iter_events(
        self, run_id: str, after_seq: int = 0, up_to: int | None = None
    ) -> Iterator[Event]:
        """Stream the events with ``after_seq < seq <= up_to`` in constant memory.

        Lines before ``after_seq`` are skipped without parsing. A last line without newline is
        an append in flight (or a torn write) and is not served. A bad line raises
        ``CorruptDataError``.
        """
        path = self._log_path(run_id)
        try:
            f = path.open("rb")
        except FileNotFoundError:
            return
        with f:
            for raw in f:
                if not raw.endswith(b"\n"):
                    return
                body = raw[:-1]
                peeked = _peek_seq(body)
                if peeked is not None and peeked <= after_seq:
                    continue
                try:
                    event = Event.model_validate_json(body)
                except ValidationError as exc:
                    raise CorruptDataError(
                        f"event log {path} is corrupt near seq "
                        f"{peeked if peeked is not None else '?'}"
                    ) from exc
                if up_to is not None and event.seq > up_to:
                    return
                if event.seq > after_seq:
                    yield event

    def read_events(self, run_id: str, after_seq: int = 0) -> tuple[Event, ...]:
        return tuple(self.iter_events(run_id, after_seq))

    def last_event_seq(self, run_id: str) -> int:
        with self._lock:
            if run_id not in self._last_seq:
                self._last_seq[run_id] = _scan_log(self._log_path(run_id)).last_seq
            return self._last_seq[run_id]

    def recover_log(self, run_id: str, run: Run) -> int:
        """Open-time check of a run's log against its run.json; returns the last seq.

        Validates the whole log (corruption raises ``CorruptDataError``) and discards the
        events of an interrupted commit: a commit appends its events first and replaces
        run.json second, so events stamped with a revision newer than run.json's, past its
        ``last_event_seq``, never took effect. A log that ends before ``run.last_event_seq``
        lost events that run.json already counted: that is corruption too.
        """
        with self._lock:
            path = self._log_path(run_id)
            scan = _scan_log(path, run)
            last = scan.last_seq
            if scan.cut is not None:
                with path.open("r+b") as f:
                    f.truncate(scan.cut)
                    f.flush()
                    os.fsync(f.fileno())
                last = scan.cut_last_seq
                log.warning(
                    "run %s: dropped the events of an interrupted commit (after seq %d)",
                    run_id,
                    last,
                )
            if last < run.last_event_seq:
                raise CorruptDataError(
                    f"run.json of {run_id} counts {run.last_event_seq} events but "
                    f"events.jsonl ends at {last}"
                )
            self._last_seq[run_id] = last
            return last

    def truncate_events_after(self, run_id: str, keep_seq: int) -> None:
        """Remove every event with ``seq > keep_seq`` (rollback of a failed commit)."""
        with self._lock:
            path = self._log_path(run_id)
            keep_len, last = 0, 0
            try:
                f = path.open("rb")
            except FileNotFoundError:
                self._last_seq[run_id] = 0
                return
            with f:
                for raw in f:
                    peeked = _peek_seq(raw.rstrip(b"\n"))
                    if peeked is None:
                        try:
                            peeked = Event.model_validate_json(raw).seq
                        except ValidationError:
                            break  # torn tail
                    if peeked > keep_seq:
                        break
                    keep_len, last = keep_len + len(raw), peeked
                    if not raw.endswith(b"\n"):
                        break
            with path.open("r+b") as f:
                f.truncate(keep_len)
                if keep_len and not self._ends_with_newline(path):
                    f.seek(0, os.SEEK_END)
                    f.write(b"\n")
                f.flush()
                os.fsync(f.fileno())
            self._last_seq[run_id] = last

    # ------------------------------------------------------------------ answers

    def load_answers(self, run_id: str) -> dict[str, str]:
        try:
            raw = json.loads((self.run_dir(run_id) / "answers.json").read_bytes())
        except FileNotFoundError:
            return {}
        return {str(k): str(v) for k, v in raw.items()}

    def merge_answers(self, run_id: str, answers: Mapping[str, str]) -> dict[str, str]:
        if not all(isinstance(k, str) and isinstance(v, str) for k, v in answers.items()):
            raise ValueError("answers must map str to str")
        with self._lock:
            merged = {**self.load_answers(run_id), **answers}
            data = json.dumps(merged, indent=2, sort_keys=True).encode()
            _atomic_write(self.run_dir(run_id) / "answers.json", data)
            return merged

    # ------------------------------------------------------------------ artifacts

    def _locate(self, run_id: str, path: Path | str) -> tuple[str, Path]:
        """Resolve ``path`` (absolute or run-relative) to (relative POSIX path, absolute file)."""
        root = self.run_dir(run_id).resolve()
        try:
            p = Path(path)
            resolved = (p if p.is_absolute() else root / p).resolve()
        except (OSError, ValueError, RuntimeError) as exc:
            raise UnsafePathError(f"unusable path {path!r}") from exc
        if resolved == root or not resolved.is_relative_to(root):
            raise UnsafePathError(f"path {str(path)!r} is outside the run directory")
        if not resolved.is_file():
            if resolved.exists():
                raise UnsafePathError(f"path {str(path)!r} is not a regular file")
            raise NotFoundError(f"no such file {str(path)!r}")
        return resolved.relative_to(root).as_posix(), resolved

    def get_artifacts(self, run_id: str) -> dict[str, Artifact]:
        try:
            raw = json.loads((self.run_dir(run_id) / "artifacts.json").read_bytes())
        except FileNotFoundError:
            return {}
        return {k: Artifact.model_validate(v) for k, v in raw.items()}

    def _put_artifact(self, run_id: str, artifact: Artifact) -> None:
        with self._lock:
            manifest = self.get_artifacts(run_id)
            manifest[artifact.id] = artifact
            dumped = {k: a.model_dump(mode="json") for k, a in manifest.items()}
            data = json.dumps(dumped, indent=2).encode()
            _atomic_write(self.run_dir(run_id) / "artifacts.json", data)

    def register_artifact(
        self,
        run_id: str,
        path: Path | str,
        kind: ArtifactKind,
        station: StationId,
        attempt: int,
        meta: Mapping[str, Any] | None = None,
    ) -> Artifact:
        """Hash a file inside the run directory and record it in the manifest."""
        rel, absolute = self._locate(run_id, path)
        sha, size = _hash_file(absolute)
        try:
            artifact = Artifact(
                id=new_id("a"),
                kind=kind,
                path=rel,
                sha256=sha,
                size_bytes=size,
                station=station,
                attempt=attempt,
                meta=dict(meta or {}),
            )
        except ValidationError as exc:
            raise UnsafePathError(f"path {rel!r} cannot be an artifact path") from exc
        self._put_artifact(run_id, artifact)
        return artifact

    def adopt_artifact(self, run_id: str, artifact: Artifact) -> None:
        """Record an artifact built by a station, after checking it against the file."""
        rel, absolute = self._locate(run_id, artifact.path)
        sha, size = _hash_file(absolute)
        if rel != artifact.path or sha != artifact.sha256 or size != artifact.size_bytes:
            raise StoreError(f"artifact {artifact.id} does not match the file {artifact.path}")
        existing = self.get_artifacts(run_id).get(artifact.id)
        if existing is not None and existing != artifact:
            raise StoreError(f"artifact id {artifact.id} already registered with other content")
        if existing is None:
            self._put_artifact(run_id, artifact)

    def add_submission(
        self, run_id: str, station: StationId, work_id: str, content: str, attempt: int
    ) -> Artifact:
        """Store AI-supplied work as the next version of ``(station, work_id)`` (R12).

        Append-only: ``submissions/<NN>-<station>/<work_id>/v<k>.txt`` is never rewritten.
        """
        data = content.encode("utf-8")
        if len(data) > SUBMISSION_MAX_BYTES:
            raise ValueError(
                f"submission is {len(data)} bytes; the limit is {SUBMISSION_MAX_BYTES}"
            )
        nn = STATION_ORDER.index(station)
        with self._lock:
            version = 1 + max(
                (a.meta["version"] for a in self._submissions(run_id, station, work_id)),
                default=0,
            )
            folder = self.run_dir(run_id) / "submissions" / f"{nn:02d}-{station.value}" / work_id
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"v{version}.txt"
            _atomic_write(target, data)
            return self.register_artifact(
                run_id,
                target,
                ArtifactKind.SUBMISSION,
                station,
                attempt,
                {"submission": True, "work_id": work_id, "version": version},
            )

    def _submissions(self, run_id: str, station: StationId, work_id: str) -> list[Artifact]:
        return [
            a
            for a in self.get_artifacts(run_id).values()
            if a.kind is ArtifactKind.SUBMISSION
            and a.station is station
            and a.meta.get("work_id") == work_id
        ]

    def latest_submission(self, run_id: str, station: StationId, work_id: str) -> Artifact | None:
        """The current (highest version) submission of ``(station, work_id)``."""
        found = self._submissions(run_id, station, work_id)
        return max(found, key=lambda a: a.meta["version"], default=None)

    def artifact_path(self, run_id: str, artifact: Artifact) -> Path:
        return self._locate(run_id, artifact.path)[1]

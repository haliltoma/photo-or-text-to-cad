"""``python -m cadai_core.daemon``: start the daemon (flags and discovery: core/API.md)."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import importlib
import json
import logging
import os
import re
import secrets
import signal
import socket
import sys
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import uvicorn

from cadai_core.contracts import STATION_ORDER, StationId
from cadai_core.daemon import gate
from cadai_core.daemon._version import __version__
from cadai_core.daemon.activity import DEFAULT_CLIENT_TTL, IdleGuard
from cadai_core.daemon.app import DEFAULT_ORIGINS, create_app
from cadai_core.daemon.demo import build_demo_line
from cadai_core.daemon.ready import Readiness
from cadai_core.line.api import Station
from cadai_core.line.engine import Engine
from cadai_core.store import ProjectStore

log = logging.getLogger("cadai_core.daemon")

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_ALREADY_RUNNING = 3


def _station(value: str) -> StationId:
    try:
        return StationId(value)
    except ValueError:
        names = ", ".join(s.value for s in STATION_ORDER)
        raise argparse.ArgumentTypeError(f"unknown station {value!r} (one of: {names})") from None


def _dev_origin(value: str) -> str:
    if not re.fullmatch(r"http://(localhost|127\.0\.0\.1):\d{2,5}", value):
        raise argparse.ArgumentTypeError("expected http://localhost:<port>")
    return value


def _positive(value: str) -> float:
    try:
        number = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a number of seconds, got {value!r}") from None
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return number


def build_parser() -> argparse.ArgumentParser:
    env = os.environ.get
    p = argparse.ArgumentParser(prog="cadai-daemon", description="cadai-maker daemon")
    p.add_argument(
        "--data-dir",
        type=Path,
        default=env("CADAI_DATA_DIR"),
        help="data directory (default: CADAI_DATA_DIR or the platform user-data dir)",
    )
    p.add_argument("--port", type=int, default=0, help="TCP port on 127.0.0.1 (0 = a free one)")
    p.add_argument(
        "--parent-watch",
        action="store_true",
        help="exit when stdin reaches EOF (the UI owns the daemon)",
    )
    p.add_argument(
        "--idle-exit",
        type=_positive,
        default=None,
        metavar="SECONDS",
        help="exit after this long without a running job, an open event stream or "
        "any request; with --parent-watch the parent closing no longer stops the "
        "daemon at once, it only starts this clock",
    )
    p.add_argument(
        "--client-ttl",
        type=_positive,
        default=DEFAULT_CLIENT_TTL,
        metavar="SECONDS",
        help="an MCP client counts as connected this long after its last request",
    )
    p.add_argument(
        "--dev-origin",
        action="append",
        default=[],
        type=_dev_origin,
        metavar="http://localhost:PORT",
        help="also allow this dev-server Origin",
    )
    p.add_argument(
        "--demo-stations",
        action="store_true",
        help="register scripted fake stations (phase 1 only)",
    )
    p.add_argument(
        "--stations-factory",
        default=env("CADAI_STATIONS_FACTORY") or None,
        metavar="MODULE:FUNCTION",
        help="advanced (tests, tools): build the stations by calling MODULE:FUNCTION() "
        "instead of the real line",
    )
    p.add_argument(
        "--demo-fail-at",
        type=_station,
        default=env("CADAI_DEMO_FAIL_AT") or None,
        metavar="STATION",
        help="demo: this station fails its first attempt",
    )
    p.add_argument(
        "--demo-ask-at",
        type=_station,
        default=env("CADAI_DEMO_ASK_AT") or None,
        metavar="STATION",
        help="demo: this station asks a question",
    )
    p.add_argument(
        "--demo-waive-at",
        type=_station,
        default=env("CADAI_DEMO_WAIVE_AT") or None,
        metavar="STATION",
        help="demo: this station fails its first attempt with a waivable check",
    )
    p.add_argument(
        "--demo-work-at",
        type=_station,
        default=env("CADAI_DEMO_WORK_AT") or None,
        metavar="STATION",
        help="demo: this station waits for AI work (a submission); 'bad' fails it",
    )
    p.add_argument(
        "--slicer-home",
        type=Path,
        default=env("CADAI_SLICER_HOME") or None,
        metavar="DIR",
        help="where the managed slicer and its profiles live (default: the data directory)",
    )
    p.add_argument(
        "--human-decisions",
        choices=("app_only", "relay"),
        default=env("CADAI_HUMAN_DECISIONS") or "app_only",
        help="who may answer the user's decision questions (summary approval, print setup, "
        "feedback...): app_only (default) = only the app; relay = the AI may pass the user's "
        "answer on (terminal-only use)",
    )
    p.add_argument(
        "--decision-key",
        choices=("optional", "required"),
        default=env("CADAI_DECISION_KEY") or "optional",
        help="the user's decisions (summary approval, accepting a failed check, print setup, "
        "settings...) also need the decision key, which only the stdout handshake of the "
        "process that STARTED this daemon carries (never the gate file, never the MCP "
        "server): 'required' = no key, no decision; 'optional' (default) = the key is "
        "checked only when sent",
    )
    p.add_argument(
        "--allowed-input-dir",
        action="append",
        default=[],
        type=Path,
        metavar="DIR",
        help="advanced (tests, headless setups): a folder the AI may read inputs from, "
        "besides the user's document folders and the folders allowed in the app",
    )
    p.add_argument(
        "--no-update-check",
        action="store_true",
        help="do not look for a newer slicer in the background at start",
    )
    p.add_argument(
        "--printability-analyzer",
        default=env("CADAI_PRINTABILITY_ANALYZER") or None,
        metavar="MODULE:FUNCTION",
        help="advanced (tests, tools): use this analyze function instead of "
        "cadai_core.printability.analyze",
    )
    p.add_argument(
        "--demo-delay",
        type=float,
        default=float(env("CADAI_DEMO_DELAY") or 0.3),
        metavar="SECONDS",
        help="demo: seconds each station takes",
    )
    return p


class _Server(uvicorn.Server):
    """Signals are handled by ``serve`` so cleanup runs and the exit code stays 0."""

    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        yield


def _emit(info: dict[str, Any]) -> None:
    print(json.dumps(info), flush=True)


def _bind(port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", port))
        sock.listen(128)
    except OSError:
        sock.close()
        raise
    return sock


#: Libraries the real line needs in this process; loaded in the background (``ready`` flag).
#: The geometry kernel is not here: the parent never imports it (the sandboxed worker does).
REAL_LINE_PRELOAD = ("numpy", "trimesh", "cadai_core.verify")


def _factory(spec: str) -> Callable[[], Mapping[StationId, Station]]:
    module, _, name = spec.partition(":")
    if not module or not name:
        raise SystemExit(f"--stations-factory expects MODULE:FUNCTION, got {spec!r}")
    return getattr(importlib.import_module(module), name)


def _print_env(args: argparse.Namespace, data_dir: Path) -> Any:
    from cadai_core.stations import print_env

    analyzer = _factory(args.printability_analyzer) if args.printability_analyzer else None
    return print_env(data_dir, slicer_home=args.slicer_home, analyzer=analyzer)


def _stations(args: argparse.Namespace, env: Any = None) -> Mapping[StationId, Station]:
    if args.demo_stations:
        return build_demo_line(
            delay=args.demo_delay,
            fail_at=args.demo_fail_at,
            ask_at=args.demo_ask_at,
            waive_at=args.demo_waive_at,
            work_at=args.demo_work_at,
        )
    if args.stations_factory:
        return _factory(args.stations_factory)()
    from cadai_core.stations import StationsUnavailable, build_real_line

    try:
        return build_real_line(print_env=env)
    except StationsUnavailable as exc:
        # keep the daemon (and the UI) up: the engine reports the missing stations per run
        log.error("the real line is incomplete: %s", exc)
        return {}


async def _serve(
    args: argparse.Namespace, data_dir: Path, sock: socket.socket, preload: Sequence[str]
) -> int:
    token = secrets.token_urlsafe(32)
    decision_key = secrets.token_urlsafe(32)  # handed over in the stdout handshake only
    port = sock.getsockname()[1]
    env = _print_env(args, data_dir)
    stations = _stations(args, env)
    if not args.demo_stations and not preload:
        preload = REAL_LINE_PRELOAD
    store = ProjectStore(data_dir)
    engine = Engine(store, stations)
    app = create_app(
        store,
        engine,
        token,
        port,
        (*DEFAULT_ORIGINS, *args.dev_origin),
        readiness=Readiness(preload),
        client_ttl=args.client_ttl,
        print_env=env,
        check_updates=not args.no_update_check and not args.demo_stations,
        human_decisions=args.human_decisions,
        decision_key_mode=args.decision_key,
        decision_key=decision_key,
        allowed_input_dirs=[p.expanduser().resolve() for p in args.allowed_input_dir],
    )
    server = _Server(
        uvicorn.Config(app, log_level="warning", access_log=False, timeout_graceful_shutdown=2)
    )
    daemon = app.state.daemon
    loop = asyncio.get_running_loop()

    def stop() -> None:
        if server.should_exit:
            server.force_exit = True
        daemon.hub.close()  # end SSE streams so shutdown does not wait for them
        server.should_exit = True

    daemon.on_shutdown = stop  # POST /v1/shutdown
    restore_signals = install_shutdown_signals(loop, stop)

    pid = os.getpid()
    task = asyncio.create_task(server.serve(sockets=[sock]))
    while not server.started and not task.done():
        await asyncio.sleep(0.01)
    if task.done():
        await task
        return EXIT_ERROR
    try:
        info = {"port": port, "token": token, "pid": pid, "version": __version__}
        gate.write_gate(data_dir, info)  # the token, but not the decision key
        _emit({**info, "decision_key": decision_key})
        guard: IdleGuard | None = None
        idle_task: asyncio.Task[None] | None = None
        if args.idle_exit is not None:
            guard = IdleGuard(
                args.idle_exit,
                daemon.activity,
                lambda: bool(daemon.worker.busy_runs()) or daemon.hub.subscriber_count > 0,
                has_parent=args.parent_watch,
            )
            idle_task = asyncio.create_task(_idle_loop(guard, stop))
        if args.parent_watch:
            # With --idle-exit the parent closing only starts the idle clock.
            on_gone = guard.parent_gone if guard is not None else stop
            threading.Thread(target=_watch_parent, args=(loop, on_gone), daemon=True).start()
        await task
        if idle_task is not None:
            idle_task.cancel()
    finally:
        restore_signals()
        gate.remove_gate(data_dir, pid)
    return EXIT_OK


def install_shutdown_signals(
    loop: asyncio.AbstractEventLoop, stop: Callable[[], None]
) -> Callable[[], None]:
    """Run ``stop`` on SIGINT/SIGTERM (and Ctrl+Break on Windows); returns an undo function.

    The event loop's own ``add_signal_handler`` is used where it exists. The Windows loops
    raise ``NotImplementedError`` for it, so there the classic ``signal.signal`` handler is
    installed, which Python runs on the main thread and which hands ``stop`` to the loop.
    """
    names = ("SIGTERM", "SIGINT", "SIGBREAK")  # SIGBREAK exists on Windows only
    signals = [getattr(signal, n) for n in names if hasattr(signal, n)]
    try:
        for sig in signals:
            loop.add_signal_handler(sig, stop)
    except NotImplementedError:
        previous: dict[int, Any] = {}

        def handler(signum: int, frame: Any) -> None:
            with contextlib.suppress(RuntimeError):  # loop already closed
                loop.call_soon_threadsafe(stop)

        for sig in signals:
            with contextlib.suppress(ValueError, OSError):  # not the main thread / unsupported
                previous[sig] = signal.signal(sig, handler)

        def restore() -> None:
            for sig, old in previous.items():
                with contextlib.suppress(ValueError, OSError):
                    signal.signal(sig, old)

        return restore

    def remove() -> None:
        for sig in signals:
            with contextlib.suppress(NotImplementedError, ValueError, RuntimeError):
                loop.remove_signal_handler(sig)

    return remove


async def _idle_loop(guard: IdleGuard, stop: Callable[[], None]) -> None:
    while True:
        await asyncio.sleep(min(1.0, guard.idle_exit / 4))
        if guard.tick():
            log.info("idle for %.0f s: shutting down", guard.idle_exit)
            stop()
            return


def _watch_parent(loop: asyncio.AbstractEventLoop, stop: Callable[[], None]) -> None:
    """The parent owns our lifetime: stdin EOF (it exited, even by SIGKILL) means shut down."""
    with contextlib.suppress(OSError, ValueError):
        sys.stdin.buffer.read()
    with contextlib.suppress(RuntimeError):  # loop already closed
        loop.call_soon_threadsafe(stop)


def main(argv: Sequence[str] | None = None, *, preload: Sequence[str] = ()) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    data_dir = (args.data_dir or gate.default_data_dir()).expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)

    lock = gate.DaemonLock(data_dir)
    try:
        if not lock.acquire():
            existing = gate.wait_for_daemon(data_dir, timeout=5.0)
            if existing is None:
                print(
                    "another daemon holds this data directory but does not answer", file=sys.stderr
                )
                return EXIT_ERROR
            _emit(existing)
            return EXIT_ALREADY_RUNNING
        existing = gate.discover(data_dir)
        if existing is not None:  # a healthy daemon that predates the lock
            _emit(existing)
            return EXIT_ALREADY_RUNNING
        try:
            sock = _bind(args.port)
        except OSError as exc:
            print(f"cannot listen on 127.0.0.1:{args.port}: {exc}", file=sys.stderr)
            return EXIT_ERROR
        try:
            return asyncio.run(_serve(args, data_dir, sock, preload))
        finally:
            sock.close()
    finally:
        lock.release()


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    # Worker threads may still be inside a station; recovery handles that on the next start.
    os._exit(code)

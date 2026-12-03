"""How a sandboxed worker process is started: one place, configurable.

Default: ``[sys.executable, "-I", <_worker.py>]``. A packaged app has no Python interpreter
(``sys.executable`` is the app binary), so it names the command that runs one worker job:

* environment variable ``CADAI_WORKER_COMMAND`` = a JSON list of strings, e.g.
  ``["/Applications/CadAI.app/Contents/MacOS/cadai-core", "--worker"]``, or
* the ``worker_command=[...]`` argument of ``Build123dBackend`` (wins over the variable).

The command is run with the scratch directory as working directory and must do what
``python -I _worker.py`` does: read ``job.json`` there, write ``result.json``, exit 0. In the
packaged binary the ``--worker`` sub-command is simply::

    from cadai_core.backends._worker import main
    raise SystemExit(main())

``argv[0]`` must be an absolute path to an executable; its directory is made readable inside
the sandbox. On Linux the sandbox asks the worker to install its own seccomp filter (it sets
a one-time ``CADAI_SECCOMP_TOKEN``; ``_worker.main`` installs the filter, checks that the kernel
reports it and leaves a marker the parent requires, otherwise the run is refused), because the in-sandbox Python shim only
exists for the default command.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

WORKER_COMMAND_ENV = "CADAI_WORKER_COMMAND"
WORKER_SCRIPT = Path(__file__).resolve().parent / "_worker.py"


def parse_worker_command(raw: str | Sequence[str]) -> list[str]:
    try:
        argv = json.loads(raw) if isinstance(raw, str) else list(raw)
    except ValueError as exc:
        raise ValueError(f"{WORKER_COMMAND_ENV} is not valid JSON: {exc}") from exc
    if (
        not isinstance(argv, list)
        or not argv
        or not all(isinstance(a, str) and a and "\0" not in a for a in argv)
    ):
        raise ValueError(f"{WORKER_COMMAND_ENV} must be a non-empty JSON list of strings")
    if not os.path.isabs(argv[0]):
        raise ValueError(
            f"{WORKER_COMMAND_ENV}: the first element must be an absolute path, got {argv[0]!r}"
        )
    return argv


def worker_command(override: Sequence[str] | None = None) -> list[str]:
    """The argv that runs one worker job (without any sandbox wrapper)."""
    if override is not None:
        return parse_worker_command(override)
    raw = os.environ.get(WORKER_COMMAND_ENV)
    if raw:
        return parse_worker_command(raw)
    return [sys.executable, "-I", str(WORKER_SCRIPT)]


def is_default(argv: Sequence[str]) -> bool:
    return list(argv) == [sys.executable, "-I", str(WORKER_SCRIPT)]

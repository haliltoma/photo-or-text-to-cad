"""Owner-only files: ``0600`` on POSIX, an ACL with the current user alone on Windows.

On Windows ``os.chmod`` cannot express this (the mode is only the read-only bit), so the file's
ACL is rewritten with ``icacls``: inheritance removed, full control for the current user only.
Files live under the user's profile (``%APPDATA%``) anyway; the ACL makes the token file
unreadable to other local accounts even if the profile were shared. Limits: administrators and
SYSTEM can still take ownership; the ACL is set on the temp file before the atomic replace,
so there is no window with the default ACL.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
from pathlib import Path

log = logging.getLogger("cadai_core.daemon")


def _user() -> str:
    name = os.environ.get("USERNAME", "")
    domain = os.environ.get("USERDOMAIN", "")
    return f"{domain}\\{name}" if domain and name else name


def _icacls_exe() -> str:
    """The system's own icacls, by full path (not whatever ``PATH`` finds first)."""
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "icacls.exe")


def _icacls(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [_icacls_exe(), *args],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


_warnings: list[str] = []


def warnings() -> list[str]:
    """What could not be secured, for ``/v1/health`` and the settings document."""
    return list(_warnings)


def make_owner_only(path: str | Path) -> bool:
    """True when the file is owner-only. On Windows a failure is logged, remembered in
    :func:`warnings` and returned (the user-profile location is then the only guard)."""
    if os.name != "nt":
        os.chmod(path, 0o600)
        return True
    user = _user()
    problem = ""
    if not user:
        problem = "the user name is unknown"
    else:
        try:
            r = _icacls(str(path), "/inheritance:r", "/grant:r", f"{user}:(F)")
            if r.returncode != 0:
                problem = f"icacls exited with {r.returncode}: {(r.stderr or r.stdout).strip()[:200]}"
        except (OSError, subprocess.SubprocessError) as exc:
            problem = f"icacls could not run: {exc}"
    if problem:
        msg = f"could not restrict {os.path.basename(str(path))} to the current user ({problem})"
        log.warning(msg)
        if msg not in _warnings:
            _warnings.append(msg)
        return False
    return True


def is_owner_only(path: str | Path) -> bool:
    """POSIX: mode is exactly 0600. Windows: only the user (plus SYSTEM and Administrators, which
    cannot be excluded) has an ACE; Users, Everyone and the like do not."""
    if os.name != "nt":
        return (os.stat(path).st_mode & 0o777) == 0o600
    out = _icacls(str(path)).stdout.replace(str(path), "")
    principals = [p.lower() for p in re.findall(r"^\s*(.+?):\(", out, re.MULTILINE)]
    me = os.environ.get("USERNAME", "").lower()
    # SYSTEM and Administrators can always take over a file; no one else may have an entry
    allowed = ("nt authority\\system", "builtin\\administrators")
    others = [p for p in principals if p not in allowed and not (me and p.endswith(me))]
    return bool(principals) and not others and any(me and p.endswith(me) for p in principals)


def describe_acl(path: str | Path) -> str:
    """Raw ACL text, for test failure messages."""
    if os.name != "nt":
        return oct(os.stat(path).st_mode & 0o777)
    return f"{_icacls(str(path)).stdout!r} USERNAME={os.environ.get('USERNAME')!r}"
